"""Keyframe interpolation and easing functions — pure and deterministic."""

from __future__ import annotations

from dataclasses import dataclass

from avd.domain.scene import Element, Keyframe

EASINGS = {
    "linear": lambda t: t,
    "ease_in": lambda t: t * t,
    "ease_out": lambda t: 1 - (1 - t) ** 2,
    "ease_in_out": lambda t: t * t * (3 - 2 * t),
    "step": lambda t: 0.0 if t < 1.0 else 1.0,
}


@dataclass(frozen=True)
class ElementState:
    x: float
    y: float
    opacity: float = 1.0
    scale: float = 1.0
    rotation_deg: float = 0.0
    visible: bool = True


def _lerp(a: float | None, b: float | None, t: float) -> float | None:
    if a is None and b is None:
        return None
    start = 0.0 if a is None else a
    end = 0.0 if b is None else b
    return start + (end - start) * t


def evaluate_element_at(element: Element, local_ms: int) -> ElementState:
    """Evaluate an element's animated state at ``local_ms`` within its clip."""
    if local_ms < element.appear_ms:
        return ElementState(element.x, element.y, visible=False)
    if element.disappear_ms is not None and local_ms > element.disappear_ms:
        return ElementState(element.x, element.y, visible=False)

    frames = sorted(element.keyframes, key=lambda k: k.at_ms)
    if not frames:
        return ElementState(element.x, element.y, opacity=element.opacity)

    if local_ms <= frames[0].at_ms:
        return _state_from_keyframe(element, frames[0])
    if local_ms >= frames[-1].at_ms:
        return _state_from_keyframe(element, frames[-1])

    for prev, nxt in zip(frames, frames[1:]):
        if prev.at_ms <= local_ms <= nxt.at_ms:
            span = nxt.at_ms - prev.at_ms
            raw = (local_ms - prev.at_ms) / span if span > 0 else 1.0
            t = EASINGS[nxt.easing](max(0.0, min(1.0, raw)))
            return ElementState(
                x=element.x + (_lerp(prev.x, nxt.x, t) or 0.0),
                y=element.y + (_lerp(prev.y, nxt.y, t) or 0.0),
                opacity=max(0.0, min(1.0, _lerp(prev.opacity, nxt.opacity, t) or 0.0))
                if (prev.opacity is not None or nxt.opacity is not None)
                else 1.0,
                scale=(_lerp(prev.scale, nxt.scale, t) if (prev.scale is not None or nxt.scale is not None) else 1.0)
                or 1.0,
                rotation_deg=_lerp(prev.rotation_deg, nxt.rotation_deg, t) or 0.0,
                visible=True,
            )
    return ElementState(element.x, element.y)


def _state_from_keyframe(element: Element, kf: Keyframe) -> ElementState:
    return ElementState(
        x=element.x + (kf.x or 0.0),
        y=element.y + (kf.y or 0.0),
        opacity=kf.opacity if kf.opacity is not None else element.opacity,
        scale=kf.scale if kf.scale is not None else 1.0,
        rotation_deg=kf.rotation_deg or 0.0,
        visible=True,
    )
