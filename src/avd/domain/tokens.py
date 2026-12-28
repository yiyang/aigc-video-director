"""Design tokens for deterministic styling."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

HEX_COLOR = r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"


class ColorToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    value: str = Field(pattern=HEX_COLOR)

    @field_validator("value", mode="before")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class FontToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    family: str = Field(min_length=1)
    weight: int = Field(default=400, ge=100, le=900)
    size_px: int = Field(default=48, ge=6, le=512)
    line_height: float = Field(default=1.35, ge=0.8, le=3.0)
    letter_spacing_px: float = Field(default=0.0, ge=-10.0, le=40.0)


class StyleTokens(BaseModel):
    """A named palette and typography set applied to a whole project."""

    model_config = ConfigDict(extra="forbid")
    name: str = "default"
    colors: dict[str, str] = Field(
        default_factory=lambda: {
            "bg": "#0b1020",
            "surface": "#17213a",
            "fg": "#f5f7fa",
            "muted": "#94a3b8",
            "accent": "#38bdf8",
            "danger": "#f43f5e",
            "success": "#22c55e",
            "warn": "#f59e0b",
        }
    )
    fonts: dict[str, FontToken] = Field(
        default_factory=lambda: {
            "title": FontToken(name="title", family="Noto Sans CJK SC", weight=700, size_px=72),
            "body": FontToken(name="body", family="Noto Sans CJK SC", weight=400, size_px=44),
            "caption": FontToken(name="caption", family="Noto Sans CJK SC", weight=400, size_px=30),
        }
    )
    spacing: dict[str, int] = Field(default_factory=lambda: {"xs": 12, "sm": 24, "md": 48, "lg": 80})

    @field_validator("colors")
    @classmethod
    def validate_colors(cls, colors: dict[str, str]) -> dict[str, str]:
        import re

        for key, value in colors.items():
            if not re.match(HEX_COLOR, value.strip()):
                raise ValueError(f"颜色 token {key!r} 非法: {value!r}")
        return {k: v.strip().lower() for k, v in colors.items()}

    def color(self, name: str) -> str:
        if name.startswith("#"):
            return name.lower()
        return self.colors.get(name, self.colors.get("fg", "#ffffff"))

    def font(self, name: str) -> FontToken:
        return self.fonts.get(name, self.fonts["body"])
