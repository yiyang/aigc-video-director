"""Visual direction presets: palette, typography and image-generation prompt.

Ported from the v5 branch (``aigc_director.script.styles``) and adapted to
the current architecture:

- The v5 prompts all demanded "no text, pure image". That constraint belonged
  to the retired product assumption (visuals carried no information). Under the
  new definition a shot may legitimately be a typographic card, so the prompt
  no longer forbids text — instead it declares whether the frame is
  text-bearing.
- Palettes feed the project's :class:`StyleTokens`, so a preset changes the
  whole video's look, not just one asset's.
- Chinese knowledge-video directions are added; the v5 set leaned heavily on
  anime and film genres that do not fit a science-explainer column.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class VisualStyle:
    """One visual direction: a palette plus an image-generation prompt."""

    key: str
    name: str
    prompt: str
    palette: tuple[str, ...]
    accent: str
    grain: float = 0.0
    keywords: tuple[str, ...] = ()
    #: Whether frames rendered under this style are expected to carry text.
    text_bearing: bool = False
    tags: tuple[str, ...] = field(default_factory=tuple)


_STYLE_SPEC: dict[str, dict] = {
    # ---- 中文知识类（新增）----
    "knowledge_clean": {
        "name": "知识清爽",
        "prompt": (
            "现代信息图风格，干净的浅色背景，柔和渐变，几何图形元素，"
            "专业的科普视觉，理性克制，清晰的层次"
        ),
        "keywords": ("科普", "信息图", "干净", "现代"),
        "palette": ("#f7f9fc", "#e8eef7", "#c3d3ea", "#2b3a55", "#0f172a"),
        "accent": "#2563eb",
        "grain": 0.0,
        "text_bearing": True,
        "tags": ("知识", "科普"),
    },
    "knowledge_dark": {
        "name": "知识深空",
        "prompt": (
            "深色科技背景，星点与细微网格，冷色光晕，纵深层次，"
            "未来感但不浮夸，专业的信息可视化风格"
        ),
        "keywords": ("深色", "科技", "网格", "冷色"),
        "palette": ("#0b1020", "#17213a", "#25324f", "#94a3b8", "#f5f7fa"),
        "accent": "#38bdf8",
        "grain": 0.03,
        "text_bearing": True,
        "tags": ("知识", "科普"),
    },
    "paper_warm": {
        "name": "暖纸手绘",
        "prompt": (
            "温暖的纸张质感背景，手绘风格的线条与色块，柔和的笔触，"
            "像一本手账，朴素而有温度"
        ),
        "keywords": ("手绘", "纸张", "温暖", "朴素"),
        "palette": ("#fbf6ec", "#f0e4d0", "#d9c3a0", "#6b5844", "#2e2620"),
        "accent": "#c2703d",
        "grain": 0.08,
        "text_bearing": True,
        "tags": ("知识", "手绘"),
    },
    "blueprint": {
        "name": "蓝图工程",
        "prompt": (
            "工程蓝图风格，深蓝底色与白色细线网格，制图标注，"
            "结构示意，理性而精确的技术图纸气质"
        ),
        "keywords": ("蓝图", "工程", "图纸", "网格"),
        "palette": ("#0d2137", "#153352", "#2a5a8c", "#9fc3e0", "#eaf3fb"),
        "accent": "#5cc0f0",
        "grain": 0.05,
        "text_bearing": True,
        "tags": ("知识", "工程"),
    },
    # ---- v5 移植（保留视觉方向，去掉强制无字）----
    "cinematic": {
        "name": "电影感",
        "prompt": (
            "电影画面，宽银幕构图，戏剧性光影，电影级调色，氛围感，故事性，"
            "摄影机运动感，专业电影镜头"
        ),
        "keywords": ("电影", "戏剧光", "宽屏", "氛围", "故事性", "镜头感"),
        "palette": ("#101828", "#29374F", "#C98A4B", "#F2E4CE", "#8EA9C1"),
        "accent": "#E3A857",
        "grain": 0.12,
        "tags": ("影视",),
    },
    "realistic_photo": {
        "name": "写实摄影",
        "prompt": "专业摄影，写实风格，超高清画质，真实细节，自然光影，照片级真实感",
        "keywords": ("摄影", "写实", "高清", "自然光", "细节"),
        "palette": ("#20211F", "#4F524C", "#9A9E92", "#D9D6CB", "#6C7A6B"),
        "accent": "#C7C1A9",
        "grain": 0.15,
        "tags": ("影视",),
    },
    "shonen": {
        "name": "少年漫画",
        "prompt": "日本少年漫画风格，动感十足，热血氛围，强烈对比，速度线效果",
        "keywords": ("热血", "战斗", "冒险", "友情", "成长", "漫画"),
        "palette": ("#141B34", "#2546A8", "#F25C2A", "#FFD65A", "#F7F2E7"),
        "accent": "#FF7A29",
        "grain": 0.05,
        "tags": ("漫画",),
    },
    "shoujo": {
        "name": "少女漫画",
        "prompt": "日本少女漫画风格，大眼睛，华丽细节，浪漫氛围，柔和色彩，花卉元素",
        "keywords": ("浪漫", "爱情", "校园", "少女", "情感", "漫画"),
        "palette": ("#3A2440", "#8C5B8F", "#E8A6C0", "#FCE3EC", "#FFF7F2"),
        "accent": "#F29BBE",
        "grain": 0.04,
        "tags": ("漫画",),
    },
    "seinen": {
        "name": "青年漫画",
        "prompt": "日本青年漫画风格，写实画风，成熟主题，细腻心理描写，复杂构图，深沉色调",
        "keywords": ("现实", "心理", "社会", "人性", "悬疑", "漫画"),
        "palette": ("#17191E", "#353B45", "#636B78", "#A7AFB8", "#B95D4A"),
        "accent": "#C46B54",
        "grain": 0.14,
        "tags": ("漫画",),
    },
    "dark": {
        "name": "暗黑幻想",
        "prompt": "暗黑幻想风格，哥特元素，黑暗氛围，神秘诡异，强烈对比，华丽颓废",
        "keywords": ("黑暗", "恐怖", "哥特", "奇幻", "神秘"),
        "palette": ("#0B0A10", "#25182E", "#5A2745", "#9F4F5A", "#D9C5B2"),
        "accent": "#C03B5A",
        "grain": 0.18,
        "tags": ("影视",),
    },
    "scifi": {
        "name": "赛博朋克",
        "prompt": "赛博朋克风格，未来都市，霓虹灯光，机械义体，雨夜街道，反乌托邦",
        "keywords": ("科幻", "未来", "机械", "霓虹", "反乌托邦"),
        "palette": ("#08121F", "#14304A", "#18B6C9", "#F0388B", "#F5E27A"),
        "accent": "#27E0D2",
        "grain": 0.08,
        "tags": ("影视",),
    },
    "oil_painting": {
        "name": "古典油画",
        "prompt": "古典油画风格，笔触感丰富，厚重质感，古典大师用光，深沉色调，艺术感",
        "keywords": ("油画", "古典", "艺术", "笔触", "质感"),
        "palette": ("#1C150F", "#4A3421", "#8C6239", "#C5A46B", "#E7D8B6"),
        "accent": "#D9AE60",
        "grain": 0.22,
        "tags": ("影视",),
    },
    "watercolor": {
        "name": "水彩手绘",
        "prompt": "水彩画风格，透明感，色彩晕染，纸纹质感，柔和过渡，艺术手绘感",
        "keywords": ("水彩", "手绘", "柔和", "晕染", "艺术"),
        "palette": ("#F7F3E8", "#D7E5D7", "#9FC4CE", "#E6B9A8", "#6F8C82"),
        "accent": "#E49F8A",
        "grain": 0.10,
        "tags": ("手绘",),
    },
    "cyberpunk_city": {
        "name": "赛博朋克都市",
        "prompt": "赛博朋克城市景观，霓虹灯光，雨夜街道，未来建筑，高科技与低生活，氛围感",
        "keywords": ("赛博朋克", "都市", "霓虹", "雨夜", "未来"),
        "palette": ("#070D1B", "#1C233D", "#3B2F6B", "#FF4D8D", "#35E5E1"),
        "accent": "#FF4D8D",
        "grain": 0.09,
        "tags": ("影视",),
    },
    "street_photography": {
        "name": "街头摄影",
        "prompt": "街头摄影风格，纪实感，捕捉瞬间，城市生活，人文气息",
        "keywords": ("街头", "纪实", "人文", "瞬间", "城市"),
        "palette": ("#1E1E1E", "#4A4A4A", "#8A8A8A", "#D4D4D4", "#A67C52"),
        "accent": "#C08A5A",
        "grain": 0.20,
        "tags": ("影视",),
    },
    "studio_portrait": {
        "name": "影棚人像",
        "prompt": "专业影棚人像摄影，studio lighting，纯净背景，突出人物，专业布光，肖像",
        "keywords": ("人像", "影棚", "肖像", "专业"),
        "palette": ("#181A20", "#3D414D", "#7B8090", "#D3D5DC", "#E5B995"),
        "accent": "#E8C19A",
        "grain": 0.06,
        "tags": ("影视",),
    },
}

STYLES: dict[str, VisualStyle] = {
    key: VisualStyle(key=key, **spec) for key, spec in _STYLE_SPEC.items()
}


class UnknownStyleError(KeyError):
    """Raised when a style key is not registered."""


def get_style(key: str) -> VisualStyle:
    if key not in STYLES:
        raise UnknownStyleError(f"未知视觉风格: {key}，可选: {', '.join(STYLES)}")
    return STYLES[key]


def list_styles() -> list[VisualStyle]:
    return list(STYLES.values())


def style_palette(style: VisualStyle) -> dict[str, str]:
    """Map a style's palette onto the project's semantic color tokens."""
    palette = list(style.palette)
    while len(palette) < 5:
        palette.append(style.accent)
    bg, surface, mid, fg, muted = palette[:5]
    return {
        "bg": bg,
        "surface": surface,
        "fg": fg,
        "muted": mid,
        "accent": style.accent,
        "danger": "#f43f5e",
        "success": "#22c55e",
        "warn": "#f59e0b",
    }
