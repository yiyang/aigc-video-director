"""SVG rendering backend: project + timestamp → deterministic SVG frame."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from avd.domain.scene import Clip, Element, Project
from avd.render.interpolate import evaluate_element_at
from avd.render.layout import layout_text, measure_text


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _transform(x: float, y: float, scale: float, rotation: float) -> str:
    parts = [f"translate({_num(x)} {_num(y)})"]
    if rotation:
        parts.append(f"rotate({_num(rotation)})")
    if scale != 1.0:
        parts.append(f"scale({_num(scale)})")
    return " ".join(parts)


def _chart_svg(element: Element, width: float, height: float, color: str, muted: str) -> list[str]:
    """Render a deterministic bar or line chart from structured data."""
    data = element.data or {}
    values = data.get("values", [])
    if not isinstance(values, list) or not values:
        return []
    nums = [float(v) for v in values]
    lo = float(data.get("min", min(0.0, min(nums))))
    hi = float(data.get("max", max(nums) * 1.15 or 1.0))
    span = hi - lo or 1.0
    chart_type = data.get("chart_type", "bar")
    parts: list[str] = []
    pad = 12.0

    if chart_type == "line":
        points = []
        for i, v in enumerate(nums):
            px = pad + i * (width - 2 * pad) / max(1, len(nums) - 1)
            py = height - pad - (v - lo) / span * (height - 2 * pad)
            points.append(f"{_num(px)},{_num(py)}")
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" '
            f'stroke-width="{_num(element.stroke_width or 4)}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
        )
        for i, v in enumerate(nums):
            px = pad + i * (width - 2 * pad) / max(1, len(nums) - 1)
            py = height - pad - (v - lo) / span * (height - 2 * pad)
            parts.append(f'<circle cx="{_num(px)}" cy="{_num(py)}" r="5" fill="{color}"/>')
    else:
        slot = (width - 2 * pad) / len(nums)
        bar_w = slot * 0.62
        for i, v in enumerate(nums):
            bar_h = max(1.0, (v - lo) / span * (height - 2 * pad))
            bx = pad + i * slot + (slot - bar_w) / 2
            by = height - pad - bar_h
            parts.append(
                f'<rect x="{_num(bx)}" y="{_num(by)}" width="{_num(bar_w)}" height="{_num(bar_h)}" '
                f'rx="4" fill="{color}"/>'
            )
        parts.append(f'<line x1="{_num(pad)}" y1="{_num(height - pad)}" x2="{_num(width - pad)}" '
                     f'y2="{_num(height - pad)}" stroke="{muted}" stroke-width="1"/>')

    labels = data.get("labels")
    if isinstance(labels, list) and labels and chart_type == "bar":
        slot = (width - 2 * pad) / max(1, len(nums))
        for i, label in enumerate(labels[: len(nums)]):
            cx = pad + i * slot + slot / 2
            parts.append(
                f'<text x="{_num(cx)}" y="{_num(height - 2)}" text-anchor="middle" '
                f'font-size="18" fill="{muted}">{escape(str(label))}</text>'
            )
    return parts


_IMAGE_HREF_CACHE: dict[str, str] = {}


def _image_href(project: Project, element: Element) -> str:
    """Return a self-contained href for an image element.

    cairosvg does not resolve local file paths inside ``<image href>`` unless
    a base URL is supplied, and a rasterizer with a base URL would make the
    output depend on the filesystem layout. Inlining the asset as a data URI
    keeps every frame self-contained and reproducible.

    The encoded URI is cached per asset path: the same background appears in
    many frames, and re-encoding it each time would dominate render cost.
    """
    asset = project.assets.get(element.asset_id) if element.asset_id else None
    path = asset.path if asset else str(element.data.get("src", ""))
    if not path:
        return ""
    cached = _IMAGE_HREF_CACHE.get(path)
    if cached is not None:
        return cached
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return ""
    mime = mimetypes.guess_type(path)[0] or "image/png"
    href = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    _IMAGE_HREF_CACHE[path] = href
    return href


def _render_element(project: Project, element: Element, local_ms: int) -> list[str]:
    state = evaluate_element_at(element, local_ms)
    if not state.visible or state.opacity <= 0.001:
        return []

    tokens = project.style
    color = tokens.color(element.color or "fg")
    muted = tokens.color("muted")
    accent = tokens.color("accent")
    body: list[str] = []

    if element.kind == "text":
        text = element.text or ""
        font = tokens.font(element.font_token)
        size = int(element.font_size or font.size_px)
        layout = layout_text(text, element.width, element.height, tokens, element.font_token, size)
        anchor = {"left": "start", "center": "middle", "right": "end"}[element.align]
        if element.align == "left":
            tx = 0.0
        elif element.align == "center":
            tx = element.width / 2
        else:
            tx = element.width
        start_y = font.size_px * 0.85
        for idx, line in enumerate(layout.lines):
            y = start_y + idx * layout.line_height_px
            body.append(
                f'<text x="{_num(tx)}" y="{_num(y)}" text-anchor="{anchor}" '
                f'font-size="{layout.font_size}" font-weight="{font.weight}" '
                f'font-family={quoteattr(font.family)} fill="{color}">{escape(line)}</text>'
            )
    elif element.kind == "rect":
        fill = color if not element.stroke else "none"
        stroke = tokens.color(element.stroke) if element.stroke else "none"
        body.append(
            f'<rect x="0" y="0" width="{_num(element.width)}" height="{_num(element.height)}" '
            f'rx="{_num(element.radius)}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{_num(element.stroke_width)}"/>'
        )
    elif element.kind == "circle":
        cx, cy = element.width / 2, element.height / 2
        r = min(cx, cy)
        fill = color if not element.stroke else "none"
        stroke = tokens.color(element.stroke) if element.stroke else "none"
        body.append(
            f'<circle cx="{_num(cx)}" cy="{_num(cy)}" r="{_num(r)}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{_num(element.stroke_width)}"/>'
        )
    elif element.kind == "line":
        x2 = float(element.data.get("x2", element.width))
        y2 = float(element.data.get("y2", element.height))
        body.append(
            f'<line x1="0" y1="0" x2="{_num(x2)}" y2="{_num(y2)}" '
            f'stroke="{color}" stroke-width="{_num(element.stroke_width or 3)}" stroke-linecap="round"/>'
        )
    elif element.kind == "polyline":
        pts = element.data.get("points", [])
        encoded = " ".join(f"{_num(float(p[0]))},{_num(float(p[1]))}" for p in pts)
        body.append(
            f'<polyline points="{encoded}" fill="none" stroke="{color}" '
            f'stroke-width="{_num(element.stroke_width or 3)}" stroke-linejoin="round"/>'
        )
    elif element.kind == "image":
        href = _image_href(project, element)
        if href:
            # ``cover`` fills the box and crops the overflow; ``contain`` fits
            # the whole image inside the box.
            fit = str(element.data.get("fit", "cover"))
            ratio = {"cover": "xMidYMid slice", "contain": "xMidYMid meet"}.get(fit, "xMidYMid slice")
            radius = element.radius or 0.0
            if radius > 0:
                clip_id = f"clip-{element.id}"
                body.append(
                    f'<clipPath id="{clip_id}"><rect x="0" y="0" width="{_num(element.width)}" '
                    f'height="{_num(element.height)}" rx="{_num(radius)}"/></clipPath>'
                )
                body.append(
                    f'<image href={quoteattr(href)} x="0" y="0" '
                    f'width="{_num(element.width)}" height="{_num(element.height)}" '
                    f'preserveAspectRatio="{ratio}" clip-path="url(#{clip_id})"/>'
                )
            else:
                body.append(
                    f'<image href={quoteattr(href)} x="0" y="0" '
                    f'width="{_num(element.width)}" height="{_num(element.height)}" '
                    f'preserveAspectRatio="{ratio}"/>'
                )
        else:
            body.append(
                f'<rect x="0" y="0" width="{_num(element.width)}" height="{_num(element.height)}" '
                f'rx="8" fill="{muted}" opacity="0.25"/>'
            )
    elif element.kind == "chart":
        body.extend(_chart_svg(element, element.width, element.height, accent, muted))
    elif element.kind == "badge":
        text = element.text or ""
        font = tokens.font(element.font_token)
        w = max(element.width, measure_text(text, font.size_px) + 36)
        h = element.height or (font.size_px + 24)
        body.append(
            f'<rect x="0" y="0" width="{_num(w)}" height="{_num(h)}" '
            f'rx="{_num(h / 2)}" fill="{accent}"/>'
        )
        body.append(
            f'<text x="{_num(w / 2)}" y="{_num(h / 2 + font.size_px * 0.35)}" text-anchor="middle" '
            f'font-size="{font.size_px}" font-weight="600" fill="#0b1020">{escape(text)}</text>'
        )

    if not body:
        return []
    return [
        f'<g id={quoteattr(element.id)} '
        f'transform={quoteattr(_transform(state.x, state.y, state.scale, state.rotation_deg))} '
        f'opacity="{_num(state.opacity)}">',
        *body,
        "</g>",
    ]


def _active_clip(project: Project, t_ms: int) -> tuple[Clip, int] | None:
    for track in project.tracks:
        if track.kind not in ("visual", "overlay") or track.muted:
            continue
        for clip in track.clips:
            if clip.start_ms <= t_ms < clip.end_ms:
                return clip, t_ms - clip.start_ms
    return None


def render_clip_svg(project: Project, clip: Clip, local_ms: int) -> str:
    """Render one clip at a local offset as a complete standalone SVG document."""
    tokens = project.style
    content: list[str] = []
    trans = clip.transition
    clip_opacity = 1.0
    shift_x = 0.0
    if trans and trans.kind in ("fade", "wipe") and trans.duration_ms > 0:
        p = min(1.0, max(0.0, local_ms / trans.duration_ms))
        clip_opacity = p if trans.kind == "fade" else 1.0
    elif trans and trans.kind == "slide_left" and trans.duration_ms > 0:
        p = min(1.0, max(0.0, local_ms / trans.duration_ms))
        shift_x = (1 - p) * project.width * 0.25

    for element in sorted(clip.elements, key=lambda e: (e.z, e.id)):
        content.extend(_render_element(project, element, local_ms))

    defs = ""
    open_wrap = ""
    close_wrap = ""
    if trans and trans.kind == "wipe" and trans.duration_ms > 0:
        p = min(1.0, max(0.0, local_ms / trans.duration_ms))
        clip_id = f"wipe-{clip.id}"
        defs = (
            f'<defs><clipPath id="{clip_id}"><rect x="0" y="0" '
            f'width="{_num(project.width * p)}" height="{project.height}"/></clipPath></defs>'
        )
        open_wrap = f'<g clip-path="url(#{clip_id})">'
        close_wrap = "</g>"

    bg = tokens.color("bg")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{project.width}" height="{project.height}" '
        f'viewBox="0 0 {project.width} {project.height}">'
        f"{defs}"
        f'<rect width="100%" height="100%" fill="{bg}"/>'
        f'<g opacity="{_num(clip_opacity)}" transform="translate({_num(shift_x)} 0)">'
        f"{open_wrap}"
        + "".join(content)
        + f"{close_wrap}</g></svg>"
    )


def render_frame_svg(project: Project, t_ms: int) -> str:
    """Render the full project at absolute time ``t_ms``."""
    active = _active_clip(project, t_ms)
    if active is None:
        bg = project.style.color("bg")
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{project.width}" height="{project.height}">'
            f'<rect width="100%" height="100%" fill="{bg}"/></svg>'
        )
    clip, local_ms = active
    return render_clip_svg(project, clip, local_ms)


class SvgRenderer:
    """Renders deterministic SVG frames to disk for ffmpeg consumption."""

    def __init__(self, project: Project, out_dir: str | Path) -> None:
        self.project = project
        self.out_dir = Path(out_dir)

    def render_frame(self, frame_index: int) -> Path:
        t_ms = round(frame_index * 1000 / self.project.fps)
        svg = render_frame_svg(self.project, t_ms)
        path = self.out_dir / f"frame_{frame_index:06d}.svg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(svg, encoding="utf-8")
        return path

    def render_all(self) -> list[Path]:
        total_frames = max(1, round(self.project.duration_ms * self.project.fps / 1000))
        return [self.render_frame(i) for i in range(total_frames)]
