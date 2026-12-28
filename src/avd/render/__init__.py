"""Deterministic vector rendering engine (SVG backend first)."""

from avd.render.interpolate import EASINGS, evaluate_element_at
from avd.render.layout import LayoutResult, layout_text, resolve_box
from avd.render.svg import SvgRenderer, render_clip_svg, render_frame_svg

__all__ = [
    "EASINGS",
    "LayoutResult",
    "SvgRenderer",
    "evaluate_element_at",
    "layout_text",
    "render_clip_svg",
    "render_frame_svg",
    "resolve_box",
]
