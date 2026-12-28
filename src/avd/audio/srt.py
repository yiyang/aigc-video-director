"""SRT subtitle rendering and parsing with millisecond precision."""

from __future__ import annotations

import re

from avd.domain.scene import NarrationLine

_TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def timestamp_srt(ms: int) -> str:
    if ms < 0:
        raise ValueError("SRT 时间码不能为负")
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def parse_srt_timestamp(value: str) -> int:
    match = _TS_RE.fullmatch(value.strip())
    if not match:
        raise ValueError(f"非法 SRT 时间码: {value!r}")
    h, m, s, ms = (int(x) for x in match.groups())
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def render_srt(lines: list[NarrationLine]) -> str:
    """Render narration lines as an SRT document."""
    ordered = sorted(lines, key=lambda x: (x.start_ms, x.id))
    blocks = []
    for idx, line in enumerate(ordered, start=1):
        blocks.append(
            f"{idx}\n{timestamp_srt(line.start_ms)} --> {timestamp_srt(line.end_ms)}\n{line.text}\n"
        )
    return "\n".join(blocks)


def parse_srt(raw: str) -> list[tuple[int, int, str]]:
    """Parse an SRT document into (start_ms, end_ms, text) triples."""
    out: list[tuple[int, int, str]] = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        if not block.strip():
            continue
        parts = block.strip().splitlines()
        if len(parts) < 3 or "-->" not in parts[1]:
            raise ValueError(f"非法 SRT 块: {block[:80]!r}")
        start_raw, end_raw = parts[1].split("-->", 1)
        out.append((parse_srt_timestamp(start_raw), parse_srt_timestamp(end_raw), "\n".join(parts[2:])))
    return out
