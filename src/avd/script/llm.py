"""Optional LLM script backend: turn a topic into an editable narration draft.

Ported from the v5 branch (``aigc_director.script.llm``) and reworked for the
current architecture. The v5 version produced a finished story; here the
model only produces a **draft** — narration lines plus a rough shot split —
which the creator then edits in the workbench. The model never decides
timings; those come from the measured voice.

Secrets are never written into artifacts: the API key is read from the
environment or the secret store and stays in memory.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from avd.config.models import BackendConfig


class ScriptGenerationError(RuntimeError):
    """Raised when the script backend cannot produce a usable draft."""


@dataclass
class ScriptDraft:
    """An LLM-proposed script: narration lines with optional shot hints."""

    title: str = ""
    lines: list[str] = field(default_factory=list)
    shot_titles: list[str] = field(default_factory=list)
    notes: str = ""

    def to_script(self) -> str:
        """Render the draft as a plain-text script for ``avd script``."""
        return "\n".join(self.lines)


class ScriptLLM(Protocol):
    def complete_json(self, system: str, user: str) -> dict[str, object]: ...


class ArkScriptLLM:
    """Minimal Volcengine Ark / OpenAI-compatible chat client (stdlib only)."""

    def __init__(self, api_key: str, api_base: str, model: str, timeout: float = 60.0) -> None:
        if not api_key:
            raise ScriptGenerationError("ArkScriptLLM 需要 api_key")
        self.api_key = api_key
        self.api_base = api_base
        self.model = model
        self.timeout = timeout

    def complete_json(self, system: str, user: str) -> dict[str, object]:
        body = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0.7,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.api_base,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ScriptGenerationError(f"LLM 调用失败: {type(exc).__name__}") from exc
        except TimeoutError as exc:
            raise ScriptGenerationError("LLM 调用超时") from exc
        except json.JSONDecodeError as exc:
            raise ScriptGenerationError("LLM 响应不是合法 JSON") from exc

        try:
            content = str(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise ScriptGenerationError("LLM 响应缺少 choices[0].message.content") from exc

        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ScriptGenerationError("LLM 输出不是合法 JSON") from exc
        if not isinstance(parsed, dict):
            raise ScriptGenerationError("LLM 输出必须是 JSON 对象")
        return parsed


SYSTEM_PROMPT = """你是一位中文知识短视频的编剧。
你的任务是为一期视频写出**口播稿**，供后期配图使用。

要求：
- 每行是一句完整的话，句子短、适合朗读，一行不超过 40 个字
- 内容要具体、有信息量，不要空话套话
- 可以使用必要的术语，但第一次出现时用一句话解释清楚
- 不要写镜头描述、字幕、标题以外的任何标记
- 严格输出 JSON，格式为：
  {"title": "视频标题", "lines": ["第一句", "第二句"], "notes": "可选备注"}"""


def build_user_prompt(topic: str, *, extra: str = "", line_target: int = 9) -> str:
    """Compose the user-side prompt for a topic."""
    parts = [f"选题：{topic}", f"期望口播句数：约 {line_target} 句"]
    if extra:
        parts.append(f"补充要求：{extra}")
    return "\n".join(parts)


def parse_draft(payload: dict[str, object]) -> ScriptDraft:
    """Turn a raw LLM JSON payload into a :class:`ScriptDraft`."""
    lines_raw = payload.get("lines")
    if isinstance(lines_raw, str):
        lines_raw = [part for part in lines_raw.split("\n") if part.strip()]
    if not isinstance(lines_raw, list) or not lines_raw:
        raise ScriptGenerationError("LLM 输出缺少非空的 lines 数组")

    lines: list[str] = []
    for item in lines_raw:
        text = str(item).strip()
        if text:
            lines.append(text)

    titles_raw = payload.get("shot_titles")
    shot_titles = [str(t).strip() for t in titles_raw] if isinstance(titles_raw, list) else []

    return ScriptDraft(
        title=str(payload.get("title", "")).strip(),
        lines=lines,
        shot_titles=shot_titles,
        notes=str(payload.get("notes", "")).strip(),
    )


def get_script_llm(cfg: BackendConfig) -> ScriptLLM | None:
    """Build the configured script LLM, or ``None`` when no provider is set up.

    The API key comes from the environment (``AVD_BACKENDS_API_KEY`` or a
    provider-specific variable); it is never stored in the project file.
    """
    if cfg.provider == "none":
        return None
    api_key = os.environ.get("AVD_BACKENDS_API_KEY") or os.environ.get("ARK_API_KEY")
    if not api_key:
        return None
    api_base = cfg.api_base or "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
    model = cfg.chat_model or "doubao-pro"
    return ArkScriptLLM(api_key, api_base, model, timeout=cfg.timeout_sec)


def generate_script(
    topic: str,
    cfg: BackendConfig,
    *,
    extra: str = "",
    line_target: int = 9,
) -> ScriptDraft:
    """Generate a narration draft for a topic."""
    llm = get_script_llm(cfg)
    if llm is None:
        raise ScriptGenerationError(
            "未配置脚本生成后端：请设置 AVD_BACKENDS_API_KEY 并把 backends.provider 设为 ark"
        )
    payload = llm.complete_json(SYSTEM_PROMPT, build_user_prompt(topic, extra=extra, line_target=line_target))
    return parse_draft(payload)
