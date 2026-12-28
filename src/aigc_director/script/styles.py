"""12 种视觉风格：提示词 + 确定性渲染色板。"""

from __future__ import annotations

from aigc_director.domain.errors import ScriptError
from aigc_director.domain.models import VisualStyle

_STYLE_SPEC: dict[str, dict[str, object]] = {
    "cinematic": {
        "name": "电影感",
        "prompt": (
            "电影画面，宽银幕构图，戏剧性光影，电影级调色，氛围感，故事性，"
            "摄影机运动感，专业电影镜头，无文字，纯画面"
        ),
        "keywords": ("电影", "戏剧光", "宽屏", "氛围", "故事性", "镜头感", "电影摄影", "无字"),
        "palette": ("#101828", "#29374F", "#C98A4B", "#F2E4CE", "#8EA9C1"),
        "accent": "#E3A857",
        "grain": 0.12,
    },
    "realistic_photo": {
        "name": "写实摄影",
        "prompt": "专业摄影，写实风格，超高清画质，真实细节，自然光影，照片级真实感，无文字，纯摄影画面",
        "keywords": ("摄影", "写实", "高清", "自然光", "细节", "无字"),
        "palette": ("#20211F", "#4F524C", "#9A9E92", "#D9D6CB", "#6C7A6B"),
        "accent": "#C7C1A9",
        "grain": 0.15,
    },
    "shonen": {
        "name": "少年漫画",
        "prompt": "日本少年漫画风格，动感十足，热血氛围，强烈对比，速度线效果，无文字，纯漫画画面",
        "keywords": ("热血", "战斗", "冒险", "友情", "成长", "漫画", "无字"),
        "palette": ("#141B34", "#2546A8", "#F25C2A", "#FFD65A", "#F7F2E7"),
        "accent": "#FF7A29",
        "grain": 0.05,
    },
    "shoujo": {
        "name": "少女漫画",
        "prompt": "日本少女漫画风格，大眼睛，华丽细节，浪漫氛围，柔和色彩，花卉元素，无文字，纯画面",
        "keywords": ("浪漫", "爱情", "校园", "少女", "情感", "漫画", "无字"),
        "palette": ("#3A2440", "#8C5B8F", "#E8A6C0", "#FCE3EC", "#FFF7F2"),
        "accent": "#F29BBE",
        "grain": 0.04,
    },
    "seinen": {
        "name": "青年漫画",
        "prompt": "日本青年漫画风格，写实画风，成熟主题，细腻心理描写，复杂构图，深沉色调，无文字，纯画面",
        "keywords": ("现实", "心理", "社会", "人性", "悬疑", "漫画", "无字"),
        "palette": ("#17191E", "#353B45", "#636B78", "#A7AFB8", "#B95D4A"),
        "accent": "#C46B54",
        "grain": 0.14,
    },
    "dark": {
        "name": "暗黑幻想",
        "prompt": "暗黑幻想风格，哥特元素，黑暗氛围，神秘诡异，强烈对比，华丽颓废，无文字，纯画面",
        "keywords": ("黑暗", "恐怖", "哥特", "奇幻", "神秘", "无字"),
        "palette": ("#0B0A10", "#25182E", "#5A2745", "#9F4F5A", "#D9C5B2"),
        "accent": "#C03B5A",
        "grain": 0.18,
    },
    "scifi": {
        "name": "赛博朋克",
        "prompt": "赛博朋克风格，未来都市，霓虹灯光，机械义体，雨夜街道，反乌托邦，无文字，纯画面",
        "keywords": ("科幻", "未来", "机械", "霓虹", "反乌托邦", "无字"),
        "palette": ("#08121F", "#14304A", "#18B6C9", "#F0388B", "#F5E27A"),
        "accent": "#27E0D2",
        "grain": 0.08,
    },
    "oil_painting": {
        "name": "古典油画",
        "prompt": "古典油画风格，笔触感丰富，厚重质感，古典大师用光，深沉色调，艺术感，无文字，纯画面",
        "keywords": ("油画", "古典", "艺术", "笔触", "质感", "无字"),
        "palette": ("#1C150F", "#4A3421", "#8C6239", "#C5A46B", "#E7D8B6"),
        "accent": "#D9AE60",
        "grain": 0.22,
    },
    "watercolor": {
        "name": "水彩手绘",
        "prompt": "水彩画风格，透明感，色彩晕染，纸纹质感，柔和过渡，艺术手绘感，无文字，纯画面",
        "keywords": ("水彩", "手绘", "柔和", "晕染", "艺术", "无字"),
        "palette": ("#F7F3E8", "#D7E5D7", "#9FC4CE", "#E6B9A8", "#6F8C82"),
        "accent": "#E49F8A",
        "grain": 0.10,
    },
    "cyberpunk_city": {
        "name": "赛博朋克都市",
        "prompt": "赛博朋克城市景观，霓虹灯光，雨夜街道，未来建筑，高科技与低生活，氛围感，无文字，纯画面",
        "keywords": ("赛博朋克", "都市", "霓虹", "雨夜", "未来", "无字"),
        "palette": ("#070D1B", "#1C233D", "#3B2F6B", "#FF4D8D", "#35E5E1"),
        "accent": "#FF4D8D",
        "grain": 0.09,
    },
    "street_photography": {
        "name": "街头摄影",
        "prompt": "街头摄影风格，纪实感，捕捉瞬间，城市生活，人文气息，黑白或色彩，无文字，纯画面",
        "keywords": ("街头", "纪实", "人文", "瞬间", "城市", "无字"),
        "palette": ("#1E1E1E", "#4A4A4A", "#8A8A8A", "#D4D4D4", "#A67C52"),
        "accent": "#C08A5A",
        "grain": 0.20,
    },
    "studio_portrait": {
        "name": "影棚人像",
        "prompt": "专业影棚人像摄影，studio lighting，纯净背景，突出人物，专业布光，肖像，无文字，纯画面",
        "keywords": ("人像", "影棚", "肖像", "专业", "布光", "无字"),
        "palette": ("#181A20", "#3D414D", "#7B8090", "#D3D5DC", "#E5B995"),
        "accent": "#E8C19A",
        "grain": 0.06,
    },
}

STYLES: dict[str, VisualStyle] = {
    key: VisualStyle(key=key, **spec)  # type: ignore[arg-type]
    for key, spec in _STYLE_SPEC.items()
}


def get_style(key: str) -> VisualStyle:
    if key not in STYLES:
        raise ScriptError(f"未知视觉风格: {key}，可选: {', '.join(STYLES)}")
    return STYLES[key]


def list_styles() -> list[VisualStyle]:
    return list(STYLES.values())
