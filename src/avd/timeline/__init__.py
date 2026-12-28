"""Voice-first timeline derivation and vector shot templates."""

from avd.timeline.builder import build_timeline, derive_shot_bounds
from avd.timeline.script import parse_script
from avd.timeline.templates import render_shot_elements

__all__ = ["build_timeline", "derive_shot_bounds", "parse_script", "render_shot_elements"]
