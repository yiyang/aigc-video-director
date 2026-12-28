"""Turn a plain-text script into editable narration lines and storyboard shots.

No model call required: this is a deterministic, human-editable starting point.
"""

from __future__ import annotations

import re
import uuid

from avd.domain.scene import NarrationLine, Shot

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|\n+")


def _stable_id(prefix: str, index: int, salt: str = "") -> str:
    import hashlib

    raw = f"{prefix}:{index}:{salt}".encode("utf-8")
    return f"{prefix}_{hashlib.sha1(raw).hexdigest()[:10]}"


def parse_script(
    text: str,
    *,
    default_source: str = "vector",
    group_lines_per_shot: int = 1,
    estimated_ms_per_char: float = 180.0,
    salt: str = "",
) -> tuple[list[NarrationLine], list[Shot]]:
    """Split script into lines and group them into shots.

    Initial timings are estimates; the voice-first alignment stage replaces them
    with exact word-boundary timings before clips are built.
    """
    paragraphs = [p.strip() for p in text.strip().split("\n") if p.strip()]
    sentences: list[str] = []
    for para in paragraphs:
        for piece in _SENTENCE_SPLIT.split(para):
            cleaned = piece.strip()
            if cleaned:
                sentences.append(cleaned)
    if not sentences:
        raise ValueError("脚本为空")

    lines: list[NarrationLine] = []
    cursor = 0
    for idx, sentence in enumerate(sentences):
        duration = max(700, round(len(sentence) * estimated_ms_per_char))
        lines.append(
            NarrationLine(
                id=_stable_id("n", idx, salt),
                text=sentence,
                start_ms=cursor,
                end_ms=cursor + duration,
            )
        )
        cursor += duration + 120

    shots: list[Shot] = []
    step = max(1, group_lines_per_shot)
    for shot_idx, start in enumerate(range(0, len(lines), step)):
        group = lines[start : start + step]
        title = group[0].text[:24]
        shots.append(
            Shot(
                id=_stable_id("s", shot_idx, salt),
                title=title,
                narration_ids=[ln.id for ln in group],
                source=default_source,  # type: ignore[arg-type]
                intent=group[0].text[:80],
                template="narration_card" if shot_idx else "title_card",
                order=shot_idx,
            )
        )
    return lines, shots


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"
