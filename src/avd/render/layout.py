"""Deterministic layout engine with CJK-aware text metrics and overflow control."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from avd.domain.tokens import StyleTokens


@dataclass(frozen=True)
class LayoutResult:
    lines: tuple[str, ...]
    font_size: int
    line_height_px: float
    max_line_width: float
    overflow: bool = False


def char_width_units(ch: str) -> float:
    """Approximate width in em: full-width CJK = 1.0, Latin digits/letters ≈ 0.55."""
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.0
    if ch in " ilI.,:;'|!":
        return 0.32
    if ch in "MW@#%&":
        return 0.82
    return 0.56


def measure_text(text: str, font_size: float, letter_spacing: float = 0.0) -> float:
    if not text:
        return 0.0
    return sum(char_width_units(ch) * font_size + letter_spacing for ch in text)


def wrap_text(text: str, max_width: float, font_size: float, letter_spacing: float = 0.0) -> tuple[str, ...]:
    """Greedy line breaking that never splits a "no-break" ASCII word mid-token."""
    lines: list[str] = []
    current = ""
    current_width = 0.0
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        tokens: list[str] = []
        buf = ""
        for ch in para:
            if ch.isascii() and (ch.isalnum() or ch in "._-/%"):
                buf += ch
            else:
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
        if buf:
            tokens.append(buf)

        for tok in tokens:
            tok_w = measure_text(tok, font_size, letter_spacing)
            if current and current_width + tok_w > max_width:
                lines.append(current.rstrip())
                current = tok.lstrip()
                current_width = measure_text(current, font_size, letter_spacing)
            else:
                current += tok
                current_width += tok_w
        if current:
            lines.append(current.rstrip())
    return tuple(lines) or ("",)


def layout_text(
    text: str,
    box_width: float,
    box_height: float,
    tokens: StyleTokens,
    font_token: str = "body",
    font_size: int | None = None,
    max_lines: int | None = None,
    min_font_size: int = 14,
) -> LayoutResult:
    """Fit text into a box by shrinking font size deterministically, then wrapping."""
    font = tokens.font(font_token)
    size = int(font_size or font.size_px)
    line_height = font.line_height
    spacing = font.letter_spacing_px
    while size >= min_font_size:
        lines = wrap_text(text, max(1.0, box_width), size, spacing)
        if max_lines is not None and len(lines) > max_lines:
            size -= 2
            continue
        total_h = len(lines) * size * line_height
        if total_h <= box_height + 0.001:
            return LayoutResult(
                lines=lines,
                font_size=size,
                line_height_px=size * line_height,
                max_line_width=max((measure_text(ln, size, spacing) for ln in lines), default=0.0),
                overflow=False,
            )
        size -= 2

    lines = wrap_text(text, max(1.0, box_width), min_font_size, spacing)
    if max_lines is not None:
        lines = lines[:max_lines]
    return LayoutResult(
        lines=lines,
        font_size=min_font_size,
        line_height_px=min_font_size * line_height,
        max_line_width=max((measure_text(ln, min_font_size, spacing) for ln in lines), default=0.0),
        overflow=True,
    )


def resolve_box(
    x: float, y: float, width: float, height: float, canvas_width: int, canvas_height: int
) -> tuple[float, float, float, float]:
    """Clamp an element box to the canvas while preserving coordinates."""
    cx0, cy0 = max(0.0, x), max(0.0, y)
    cx1, cy1 = min(float(canvas_width), x + width), min(float(canvas_height), y + height)
    return cx0, cy0, max(0.0, cx1 - cx0), max(0.0, cy1 - cy0)
