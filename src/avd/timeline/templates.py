"""Deterministic vector shot templates for knowledge narration."""

from __future__ import annotations

from avd.domain.scene import Element, NarrationLine, Shot
from avd.domain.tokens import StyleTokens


def _safe_text(text: str, max_chars: int = 160) -> str:
    return text if len(text) <= max_chars else text[: max_chars - 1] + "…"


def render_shot_elements(
    shot: Shot,
    lines: list[NarrationLine],
    width: int,
    height: int,
    tokens: StyleTokens,
) -> list[Element]:
    """Generate a shot's drawable elements from its template and parameters."""
    params = shot.params or {}
    pad = round(width * 0.09)
    content_w = width - 2 * pad
    text = _safe_text("\n".join(ln.text for ln in lines) or shot.intent or shot.title)
    template = shot.template or "narration_card"
    elements: list[Element] = []

    if template == "title_card":
        elements.extend(
            [
                Element(
                    id=f"{shot.id}-rule",
                    kind="rect",
                    x=pad,
                    y=round(height * 0.30),
                    width=round(content_w * 0.18),
                    height=8,
                    radius=4,
                    color="accent",
                ),
                Element(
                    id=f"{shot.id}-title",
                    kind="text",
                    x=pad,
                    y=round(height * 0.33),
                    width=content_w,
                    height=round(height * 0.22),
                    text=_safe_text(params.get("title") or shot.title, 60),
                    font_token="title",
                    font_size=int(params.get("title_size", 76)),
                    color="fg",
                ),
                Element(
                    id=f"{shot.id}-subtitle",
                    kind="text",
                    x=pad,
                    y=round(height * 0.56),
                    width=content_w,
                    height=round(height * 0.10),
                    text=_safe_text(params.get("subtitle") or "", 90),
                    font_token="caption",
                    color="muted",
                ),
            ]
        )
    elif template == "quote_card":
        elements.extend(
            [
                Element(
                    id=f"{shot.id}-mark",
                    kind="text",
                    x=pad,
                    y=round(height * 0.28),
                    width=round(content_w * 0.2),
                    height=120,
                    text="「",
                    font_size=120,
                    color="accent",
                ),
                Element(
                    id=f"{shot.id}-quote",
                    kind="text",
                    x=pad,
                    y=round(height * 0.36),
                    width=content_w,
                    height=round(height * 0.30),
                    text=text,
                    font_token="body",
                    font_size=int(params.get("font_size", 52)),
                    color="fg",
                ),
                Element(
                    id=f"{shot.id}-source",
                    kind="text",
                    x=pad,
                    y=round(height * 0.70),
                    width=content_w,
                    height=80,
                    text=_safe_text(params.get("attribution") or "", 80),
                    font_token="caption",
                    color="muted",
                ),
            ]
        )
    elif template == "chart_card":
        values = params.get("values", [1, 2, 3])
        labels = params.get("labels", [])
        elements.extend(
            [
                Element(
                    id=f"{shot.id}-badge",
                    kind="badge",
                    x=pad,
                    y=round(height * 0.14),
                    width=220,
                    height=64,
                    text=_safe_text(params.get("badge") or shot.title, 18),
                    font_token="caption",
                    font_size=26,
                ),
                Element(
                    id=f"{shot.id}-caption",
                    kind="text",
                    x=pad,
                    y=round(height * 0.23),
                    width=content_w,
                    height=round(height * 0.12),
                    text=text,
                    font_token="body",
                    font_size=int(params.get("font_size", 42)),
                    color="fg",
                ),
                Element(
                    id=f"{shot.id}-chart",
                    kind="chart",
                    x=pad,
                    y=round(height * 0.38),
                    width=content_w,
                    height=round(height * 0.34),
                    data={"values": values, "labels": labels, "chart_type": params.get("chart_type", "bar")},
                ),
            ]
        )
    elif template == "section_card":
        elements.extend(
            [
                Element(
                    id=f"{shot.id}-label",
                    kind="badge",
                    x=pad,
                    y=round(height * 0.40),
                    width=240,
                    height=64,
                    text=_safe_text(params.get("section_label") or "章节", 14),
                    font_token="caption",
                    font_size=26,
                ),
                Element(
                    id=f"{shot.id}-heading",
                    kind="text",
                    x=pad,
                    y=round(height * 0.48),
                    width=content_w,
                    height=round(height * 0.16),
                    text=_safe_text(params.get("title") or shot.title, 48),
                    font_token="title",
                    font_size=int(params.get("title_size", 64)),
                    color="fg",
                ),
            ]
        )
    else:  # narration_card
        elements.extend(
            [
                Element(
                    id=f"{shot.id}-accent",
                    kind="rect",
                    x=pad,
                    y=round(height * 0.16),
                    width=12,
                    height=round(height * 0.06),
                    radius=6,
                    color="accent",
                ),
                Element(
                    id=f"{shot.id}-body",
                    kind="text",
                    x=pad,
                    y=round(height * 0.27),
                    width=content_w,
                    height=round(height * 0.42),
                    text=text,
                    font_token="body",
                    font_size=int(params.get("font_size", 56)),
                    color="fg",
                ),
            ]
        )
        # Only show an explicit kicker; auto-derived shot.title duplicates the body.
        if params.get("kicker"):
            elements.append(
                Element(
                    id=f"{shot.id}-kicker",
                    kind="text",
                    x=pad + 28,
                    y=round(height * 0.16),
                    width=content_w - 28,
                    height=round(height * 0.06),
                    text=_safe_text(str(params["kicker"]), 30),
                    font_token="caption",
                    color="muted",
                )
            )

    if params.get("show_progress", True):
        elements.append(
            Element(
                id=f"{shot.id}-progress-track",
                kind="rect",
                x=pad,
                y=round(height * 0.92),
                width=content_w,
                height=6,
                radius=3,
                color="surface",
            )
        )
        elements.append(
            Element(
                id=f"{shot.id}-progress",
                kind="rect",
                x=pad,
                y=round(height * 0.92),
                width=max(1, int(content_w * float(params.get("progress", 0.0)))),
                height=6,
                radius=3,
                color="accent",
            )
        )
    return elements
