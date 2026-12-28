"""可选 LLM 剧本后端：仅当显式配置 ARK_API_KEY 时启用，密钥绝不写进产物。"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Protocol

from aigc_director.domain.errors import ScriptError


class ScriptLLM(Protocol):
    def complete_json(self, system: str, user: str) -> dict[str, object]: ...


class ArkScriptLLM:
    """火山方舟 / OpenAI-compatible chat completions 最小实现（标准库，无额外依赖）。"""

    def __init__(self, api_key: str, api_base: str, model: str, timeout: float = 30.0) -> None:
        if not api_key:
            raise ScriptError("ArkScriptLLM 需要 api_key")
        self.api_key = api_key
        self.api_base = api_base
        self.model = model
        self.timeout = timeout

    def complete_json(self, system: str, user: str) -> dict[str, object]:
        body = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
        }).encode("utf-8")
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
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ScriptError(f"LLM 调用失败: {type(exc).__name__}") from exc

        try:
            content = str(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise ScriptError("LLM 响应缺少 choices[0].message.content") from exc

        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ScriptError("LLM 输出不是合法 JSON") from exc
        if not isinstance(parsed, dict):
            raise ScriptError("LLM 输出必须是 JSON 对象")
        return parsed
