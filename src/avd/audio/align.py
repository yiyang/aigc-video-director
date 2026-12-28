"""Forced-alignment checks for word-level TTS cues (PVK-compatible timeline format)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from avd.domain.scene import NarrationLine


@dataclass(frozen=True)
class WordCue:
    text: str
    start_ms: int
    end_ms: int
    line_id: str | None = None

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass
class AlignmentReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cue_count: int = 0

    def summary(self) -> str:
        status = "PASS" if self.ok else "FAIL"
        return f"[{status}] cues={self.cue_count}, errors={len(self.errors)}, warnings={len(self.warnings)}"


def parse_word_cues(data: dict[str, Any] | list[dict[str, Any]]) -> list[WordCue]:
    """Parse word cues from a PVK-style timeline payload."""
    raw_items: list[dict[str, Any]]
    if isinstance(data, list):
        raw_items = data
    elif isinstance(data, dict):
        raw_items = data.get("words") or data.get("cues") or data.get("word_cues") or []
    else:
        raise TypeError("timeline 数据必须是 dict 或 list")

    cues: list[WordCue] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or item.get("word") or "")
        if not text:
            continue
        if "start_ms" in item:
            start = round(float(item["start_ms"]))
        else:
            start = round(float(item.get("start", 0)) * 1000)
        if "end_ms" in item:
            end = round(float(item["end_ms"]))
        else:
            end = round(float(item.get("end", 0)) * 1000)
        cues.append(WordCue(text=text, start_ms=start, end_ms=end, line_id=item.get("line_id")))
    return cues


def check_alignment(
    lines: list[NarrationLine],
    cues: list[WordCue],
    *,
    tolerance_ms: float = 80.0,
    min_cue_ms: int = 20,
) -> AlignmentReport:
    """Validate word cues against source narration lines."""
    errors: list[str] = []
    warnings: list[str] = []
    if not cues:
        return AlignmentReport(ok=False, errors=["没有可用的字级对齐 cue"], cue_count=0)

    for cue in cues:
        if cue.end_ms <= cue.start_ms:
            errors.append(f"cue 时间倒挂: {cue.text!r} ({cue.start_ms}..{cue.end_ms})")
        elif cue.duration_ms < min_cue_ms:
            warnings.append(f"cue 过短 ({cue.duration_ms}ms): {cue.text!r}")

    reconstructed = "".join(c.text for c in cues)
    expected = "".join(line.text for line in lines)
    compact_expected = "".join(expected.split())
    compact_reconstructed = "".join(reconstructed.split())
    if compact_reconstructed != compact_expected:
        errors.append("字级 cue 拼回文本与旁白稿不一致")

    for line in sorted(lines, key=lambda l: l.start_ms):
        line_cues = [c for c in cues if c.line_id == line.id] if any(c.line_id for c in cues) else [
            c for c in cues if line.start_ms - tolerance_ms <= c.start_ms <= line.end_ms + tolerance_ms
        ]
        if not line_cues:
            errors.append(f"旁白 {line.id} 无对应字级 cue")
            continue
        first = min(line_cues, key=lambda c: c.start_ms)
        last = max(line_cues, key=lambda c: c.end_ms)
        if abs(first.start_ms - line.start_ms) > tolerance_ms:
            warnings.append(f"旁白 {line.id} 起点偏差 {first.start_ms - line.start_ms}ms")
        if last.end_ms > line.end_ms + tolerance_ms:
            warnings.append(f"旁白 {line.id} 尾字超出 {last.end_ms - line.end_ms}ms")

    return AlignmentReport(ok=not errors, errors=errors, warnings=warnings, cue_count=len(cues))
