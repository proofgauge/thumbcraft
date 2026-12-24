"""Bundled OFL display fonts and cross-platform fallbacks."""

from __future__ import annotations

import contextlib
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

_HERE = Path(__file__).resolve().parent / "fonts"

_BUNDLED = {
    "anton": "Anton-Regular.ttf",
    "bebas": "BebasNeue-Regular.ttf",
    "oswald": "Oswald-VariableFont_wght.ttf",
    "inter": "Inter-VariableFont_opsz,wght.ttf",
    "playfair-italic": "PlayfairDisplay-Italic-VariableFont_wght.ttf",
}

_FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]

_CJK = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "C:/Windows/Fonts/YuGothB.ttc",
    "C:/Windows/Fonts/meiryob.ttc",
]


def contains_cjk(text: str) -> bool:
    return any(
        0x3000 <= ord(ch) <= 0x30FF
        or 0x3400 <= ord(ch) <= 0x9FFF
        or 0xF900 <= ord(ch) <= 0xFAFF
        or 0xFF00 <= ord(ch) <= 0xFFEF
        or 0xAC00 <= ord(ch) <= 0xD7AF
        for ch in text
    )


@lru_cache(maxsize=512)
def _load(role: str, size: int, cjk: bool, weight: str):
    size = max(6, int(round(size)))
    if cjk:
        for p in _CJK:
            if Path(p).is_file():
                try:
                    return ImageFont.truetype(p, size=size)
                except OSError:
                    continue
    p = _HERE / _BUNDLED.get(role, "Anton-Regular.ttf")
    if p.is_file():
        try:
            font = ImageFont.truetype(str(p), size=size)
            if weight:
                with contextlib.suppress(OSError, AttributeError, ValueError):
                    font.set_variation_by_name(weight)
            return font
        except OSError:
            pass
    for fb in _FALLBACKS:
        if Path(fb).is_file():
            try:
                return ImageFont.truetype(fb, size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def get_font(role: str, size: float, text: str = "", weight: str = ""):
    """Return a font for a role (anton, bebas, oswald, inter, playfair-italic)."""
    return _load(role, int(round(size)), contains_cjk(text), weight)


def text_width(text: str, font, tracking: float = 0.0) -> float:
    if not text:
        return 0.0
    if tracking == 0.0:
        return float(font.getlength(text))
    return sum(float(font.getlength(ch)) for ch in text) + tracking * (len(text) - 1)


def draw_text(draw, xy, text, font, fill, tracking: float = 0.0, anchor: str = "la", **kw) -> float:
    """Draw text with optional tracking. Returns advance width."""
    x, y = xy
    w = text_width(text, font, tracking)
    if anchor[0] == "m":
        x -= w / 2
    elif anchor[0] == "r":
        x -= w
    va = anchor[1] if len(anchor) > 1 else "a"
    if tracking == 0.0:
        draw.text((x, y), text, font=font, fill=fill, anchor="l" + va, **kw)
        return w
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="l" + va, **kw)
        x += float(font.getlength(ch)) + tracking
    return w
