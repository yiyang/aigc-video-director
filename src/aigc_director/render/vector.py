"""纯代码矢量分镜帧渲染器（PIL，无图像生成 API、无画内文字）。

每个分镜的构图由镜头类型、风格色板与确定性种子推导，保证同一输入永远得到同一画面；
字幕与说明通过独立 SRT 轨道提供，画面内严格不含文字。
"""

from __future__ import annotations

import hashlib
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from aigc_director.domain.enums import AspectRatio, AssetKind, ShotKind
from aigc_director.domain.errors import RenderError
from aigc_director.domain.models import Asset, Shot, VisualStyle

DIMENSIONS: dict[AspectRatio, tuple[int, int]] = {
    AspectRatio.VERTICAL: (720, 1280),
    AspectRatio.SQUARE: (1080, 1080),
    AspectRatio.LANDSCAPE: (1280, 720),
}


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise RenderError(f"非法色值: {hex_color}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b, strict=True))  # type: ignore[return-value]


def _seed_for(project_id: str, shot: Shot, frame_index: int) -> int:
    digest = hashlib.sha256(f"{project_id}:{shot.number}:{frame_index}:{shot.style_key}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


class VectorFrameRenderer:
    def __init__(self, width: int | None = None, height: int | None = None) -> None:
        if (width is None) != (height is None):
            raise RenderError("width 与 height 必须同时指定")
        self.width = width
        self.height = height

    def dimensions(self, aspect: AspectRatio) -> tuple[int, int]:
        if self.width and self.height:
            return self.width, self.height
        return DIMENSIONS[aspect]

    def render(
        self,
        shot: Shot,
        style: VisualStyle,
        output_path: str | Path,
        aspect: AspectRatio = AspectRatio.VERTICAL,
        project_id: str = "project",
        frame_index: int = 0,
    ) -> Asset:
        width, height = self.dimensions(aspect)
        rng = random.Random(_seed_for(project_id, shot, frame_index))
        palette = [_rgb(c) for c in style.palette]
        accent = _rgb(style.accent)

        image = self._gradient(width, height, palette[0], palette[1], rng)
        glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        self._draw_glow(gd, width, height, palette, accent, rng)
        glow = glow.filter(ImageFilter.GaussianBlur(radius=max(8, min(width, height) // 28)))
        image = Image.alpha_composite(image.convert("RGBA"), glow)

        layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        self._draw_composition(draw, width, height, shot, palette, accent, rng)
        image = Image.alpha_composite(image, layer)

        self._draw_grain(image, style.grain, rng)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        image.convert("RGB").save(path, format="PNG", optimize=True)

        return Asset(
            digest=hashlib.sha256(path.read_bytes()).hexdigest(),
            kind=AssetKind.FRAME,
            path=str(path),
            size_bytes=path.stat().st_size,
            mime="image/png",
            width=width,
            height=height,
            metadata={
                "shot_number": shot.number,
                "style": style.key,
                "kind": shot.kind.value,
                "layout": shot.layout,
                "frame_index": frame_index,
                "no_text": True,
            },
        )

    @staticmethod
    def _gradient(
        width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int], rng: random.Random
    ) -> Image.Image:
        angle = rng.uniform(-0.35, 0.35)
        img = Image.new("RGBA", (width, height))
        draw = ImageDraw.Draw(img)
        for y in range(height):
            t = y / max(1, height - 1)
            t = min(1.0, max(0.0, t + angle * (t - 0.5)))
            draw.line([(0, y), (width, y)], fill=(*_mix(top, bottom, t), 255))
        return img

    @staticmethod
    def _draw_glow(
        draw: ImageDraw.ImageDraw,
        width: int,
        height: int,
        palette: list[tuple[int, int, int]],
        accent: tuple[int, int, int],
        rng: random.Random,
    ) -> None:
        for i in range(3):
            color = accent if i == 0 else palette[rng.randrange(2, len(palette))]
            cx = int(width * rng.uniform(0.15, 0.85))
            cy = int(height * rng.uniform(0.15, 0.75))
            r = int(min(width, height) * rng.uniform(0.18, 0.42))
            alpha = rng.randrange(50, 130)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*color, alpha))

    @staticmethod
    def _draw_composition(
        draw: ImageDraw.ImageDraw,
        width: int,
        height: int,
        shot: Shot,
        palette: list[tuple[int, int, int]],
        accent: tuple[int, int, int],
        rng: random.Random,
    ) -> None:
        unit = min(width, height)
        kind = shot.kind
        main = palette[2]
        light = palette[3]

        if kind is ShotKind.ESTABLISHING:
            # 远山/建筑剪影 + 地平线光带
            horizon = int(height * 0.62)
            draw.rectangle([0, horizon, width, height], fill=(*palette[1], 210))
            for layer in range(3):
                y_base = horizon + layer * int(height * 0.07)
                pts = [(0, height)]
                x = 0
                while x <= width:
                    pts.append((x, y_base - int(unit * rng.uniform(0.02, 0.13))))
                    x += max(20, width // 14)
                pts.append((width, height))
                color = _mix(palette[1], palette[0], layer / 3)
                draw.polygon(pts, fill=(*color, 230 - layer * 20))
            draw.line([(0, horizon), (width, horizon)], fill=(*accent, 180), width=max(2, unit // 180))

        elif kind is ShotKind.DETAIL:
            # 同心聚焦圆 + 细节射线
            cx, cy = int(width * 0.5), int(height * 0.48)
            for i in range(4):
                r = int(unit * (0.10 + i * 0.075))
                a = 220 - i * 45
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*light, a), width=max(2, unit // 160))
            r0 = int(unit * 0.09)
            draw.ellipse([cx - r0, cy - r0, cx + r0, cy + r0], fill=(*accent, 235))
            for _ in range(14):
                ang = rng.uniform(0, math.tau)
                r1 = int(unit * rng.uniform(0.24, 0.44))
                x1, y1 = cx + int(math.cos(ang) * r0 * 1.4), cy + int(math.sin(ang) * r0 * 1.4)
                x2, y2 = cx + int(math.cos(ang) * r1), cy + int(math.sin(ang) * r1)
                draw.line([(x1, y1), (x2, y2)], fill=(*light, 90), width=max(1, unit // 400))

        elif kind is ShotKind.CONFLICT:
            # 斜向动势色块 + 速度线
            for i in range(5):
                offset = int(width * (i - 2) * 0.16)
                pts = [
                    (offset - width // 3, 0),
                    (offset + width // 5, 0),
                    (offset + width // 2, height),
                    (offset - width // 10, height),
                ]
                color = main if i % 2 else accent
                draw.polygon(pts, fill=(*color, 70 + i * 18))
            for _ in range(22):
                y = rng.randrange(0, height)
                x0 = rng.randrange(-width // 4, width)
                length = int(unit * rng.uniform(0.12, 0.42))
                draw.line(
                    [(x0, y), (x0 + length, y - int(length * 0.28))],
                    fill=(*light, rng.randrange(60, 170)),
                    width=max(1, unit // 320),
                )

        elif kind is ShotKind.REVEAL:
            # 中心放射 + 对称门框构图
            cx, cy = width // 2, int(height * 0.45)
            for i in range(16):
                ang = math.tau * i / 16
                r = int(unit * 0.65)
                draw.line(
                    [(cx, cy), (cx + int(math.cos(ang) * r), cy + int(math.sin(ang) * r))],
                    fill=(*accent, 45),
                    width=max(1, unit // 220),
                )
            fw, fh = int(width * 0.34), int(height * 0.52)
            draw.rectangle([cx - fw, cy - fh, cx + fw, cy + fh], outline=(*light, 220), width=max(3, unit // 110))
            draw.ellipse([cx - fw // 3, cy - fh // 4, cx + fw // 3, cy + fh // 4], fill=(*accent, 190))

        else:  # CLOSING
            # 层叠留白与远景光晕
            for i in range(4):
                r = int(unit * (0.42 - i * 0.08))
                cx, cy = width // 2, int(height * 0.40)
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*light, 110 - i * 20), width=2)
            draw.rectangle([0, int(height * 0.78), width, height], fill=(*palette[0], 200))
            draw.line(
                [(int(width * 0.18), int(height * 0.78)), (int(width * 0.82), int(height * 0.78))],
                fill=(*accent, 160),
                width=max(2, unit // 200),
            )

        # 景深粒子（确定性）
        for _ in range(55):
            x, y = rng.randrange(0, width), rng.randrange(0, height)
            r = rng.randrange(1, max(2, unit // 160))
            draw.ellipse([x - r, y - r, x + r, y + r], fill=(*light, rng.randrange(30, 140)))

    @staticmethod
    def _draw_grain(image: Image.Image, strength: float, rng: random.Random) -> None:
        if strength <= 0:
            return
        width, height = image.size
        step = max(2, int(4 / max(0.01, strength)))
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for y in range(0, height, step):
            for x in range(0, width, step):
                v = rng.choice((255, 0))
                a = int(24 * strength)
                draw.point((x, y), fill=(v, v, v, a))
        image.alpha_composite(overlay)
