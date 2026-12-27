"""Colour grading, lighting, vignette and grain utilities (numpy + Pillow)."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

GRADES = ("none", "teal-orange", "archival-sepia", "mono", "vibrant-pop")


def to_array(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), np.float32) / 255.0


def to_image(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0, 1) * 255.0 + 0.5).astype(np.uint8), "RGB")


def luminance(arr: np.ndarray) -> np.ndarray:
    return arr[..., 0] * 0.2126 + arr[..., 1] * 0.7152 + arr[..., 2] * 0.0722


def _contrast(arr: np.ndarray, amount: float, pivot: float = 0.5) -> np.ndarray:
    return (arr - pivot) * amount + pivot


def _saturation(arr: np.ndarray, amount: float) -> np.ndarray:
    lum = luminance(arr)[..., None]
    return lum + (arr - lum) * amount


def grade(img: Image.Image, name: str = "none", strength: float = 1.0) -> Image.Image:
    """Apply a named colour grade. Alpha, if present, is preserved."""
    if name not in GRADES:
        raise ValueError(f"unknown grade {name!r}; choose from {', '.join(GRADES)}")
    if name == "none" or strength <= 0:
        return img
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    src = to_array(img)
    arr = src.copy()
    lum = luminance(arr)
    if name == "teal-orange":
        shadow = np.clip(1.0 - lum * 1.6, 0, 1)[..., None]
        high = np.clip((lum - 0.35) * 1.6, 0, 1)[..., None]
        arr = arr + shadow * np.array([-0.06, 0.03, 0.09]) + high * np.array([0.08, 0.02, -0.07])
        arr = _contrast(arr, 1.12)
        arr = _saturation(arr, 1.12)
    elif name == "archival-sepia":
        sep = np.stack([lum * 1.08 + 0.06, lum * 0.86 + 0.03, lum * 0.62], -1)
        arr = arr * 0.25 + sep * 0.75
        arr = _contrast(arr, 1.08, 0.45)
    elif name == "mono":
        m = _contrast(lum, 1.35)
        arr = np.stack([m, m, m * 1.02], -1)
    elif name == "vibrant-pop":
        arr = _saturation(arr, 1.45)
        arr = _contrast(arr, 1.15)
        arr = arr * 1.03
    out = src * (1 - strength) + arr * strength
    res = to_image(out)
    if alpha is not None:
        res = res.convert("RGBA")
        res.putalpha(alpha)
    return res


def vignette(img: Image.Image, strength: float = 0.55, radius: float = 0.75) -> Image.Image:
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / w - 0.5) * 2
    ny = (yy / h - 0.5) * 2
    r = np.sqrt(nx**2 * 0.9 + ny**2)
    v = np.clip((r - radius) / (1.45 - radius), 0, 1) ** 1.6
    arr = to_array(img) * (1 - strength * v)[..., None]
    res = to_image(arr)
    if img.mode == "RGBA":
        res = res.convert("RGBA")
        res.putalpha(img.getchannel("A"))
    return res


def grain(img: Image.Image, amount: float = 0.035, seed: int = 11) -> Image.Image:
    if amount <= 0:
        return img
    rng = np.random.default_rng(seed)
    w, h = img.size
    n = rng.normal(0, amount, (h, w, 1)).astype(np.float32)
    res = to_image(to_array(img) + n)
    if img.mode == "RGBA":
        res = res.convert("RGBA")
        res.putalpha(img.getchannel("A"))
    return res


def linear_gradient(
    size: tuple[int, int],
    c0: tuple[int, int, int],
    c1: tuple[int, int, int],
    angle_deg: float = 90.0,
) -> Image.Image:
    """Linear gradient from c0 to c1. angle 90 = top to bottom, 0 = left to right."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.deg2rad(angle_deg)
    t = xx / max(1, w - 1) * np.cos(a) + yy / max(1, h - 1) * np.sin(a)
    t = (t - t.min()) / max(1e-6, float(t.max() - t.min()))
    c0a = np.array(c0, np.float32) / 255
    c1a = np.array(c1, np.float32) / 255
    return to_image(c0a + (c1a - c0a) * t[..., None])


def radial_glow(
    size: tuple[int, int],
    center: tuple[float, float],
    radius: float,
    color: tuple[int, int, int],
    alpha: float = 0.6,
    falloff: float = 1.8,
) -> Image.Image:
    """RGBA layer with a soft radial glow. center and radius are fractions of width."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt((xx - center[0] * w) ** 2 + (yy - center[1] * h) ** 2) / max(1.0, radius * w)
    a = np.clip(1 - r, 0, 1) ** falloff * alpha
    layer = np.zeros((h, w, 4), np.float32)
    layer[..., :3] = np.array(color, np.float32) / 255
    layer[..., 3] = a
    return Image.fromarray((layer * 255 + 0.5).astype(np.uint8), "RGBA")


def horizontal_fade(
    size: tuple[int, int],
    color: tuple[int, int, int],
    start: float,
    end: float,
    alpha: float = 1.0,
    reverse: bool = False,
) -> Image.Image:
    """RGBA layer, opaque colour fading to transparent between start and end (fractions)."""
    w, h = size
    x = np.linspace(0, 1, w, dtype=np.float32)
    t = np.clip((x - start) / max(1e-6, end - start), 0, 1)
    t = t * t * (3 - 2 * t)
    a = (t if reverse else 1 - t) * alpha
    layer = np.zeros((h, w, 4), np.float32)
    layer[..., :3] = np.array(color, np.float32) / 255
    layer[..., 3] = a[None, :]
    return Image.fromarray((layer * 255 + 0.5).astype(np.uint8), "RGBA")


def paste_with_shadow(
    canvas: Image.Image,
    subject: Image.Image,
    xy: tuple[int, int],
    shadow_color: tuple[int, int, int] = (0, 0, 0),
    shadow_alpha: float = 0.65,
    blur: float = 24.0,
    offset: tuple[int, int] = (0, 14),
    glow_color: tuple[int, int, int] | None = None,
    glow_alpha: float = 0.55,
    glow_blur: float = 40.0,
) -> None:
    """Composite an RGBA cut-out with drop shadow and optional outer glow."""
    alpha = subject.getchannel("A")
    if glow_color is not None and glow_alpha > 0:
        g = alpha.filter(ImageFilter.GaussianBlur(glow_blur))
        g = g.point(lambda v: int(min(255, v * glow_alpha * 1.6)))
        layer = Image.new("RGBA", subject.size, (*glow_color, 0))
        layer.putalpha(g)
        canvas.alpha_composite(layer, dest=(int(xy[0]), int(xy[1])))
    if shadow_alpha > 0:
        s = alpha.filter(ImageFilter.GaussianBlur(blur))
        s = s.point(lambda v: int(v * shadow_alpha))
        layer = Image.new("RGBA", subject.size, (*shadow_color, 0))
        layer.putalpha(s)
        canvas.alpha_composite(layer, dest=(int(xy[0] + offset[0]), int(xy[1] + offset[1])))
    canvas.alpha_composite(subject, dest=(int(xy[0]), int(xy[1])))


def _mask_extrema(mask: Image.Image, size: int, *, minimum: bool = False) -> Image.Image:
    """Exact square min/max filter for eight-bit alpha masks, including the edges."""
    if mask.mode != "L" or not all(mask.size) or size < 3 or size % 2 == 0:
        operation = ImageFilter.MinFilter if minimum else ImageFilter.MaxFilter
        return mask.filter(operation(size))
    combine = np.minimum if minimum else np.maximum
    values = np.asarray(mask)
    # A square extremum is separable. Merge adjacent equal-width windows,
    # overlapping only the last pair for a non-power-of-two width.
    for axis in (0, 1):
        radius = min(size // 2, values.shape[axis] - 1)
        if not radius:
            continue
        padding = [(0, 0), (0, 0)]
        padding[axis] = (radius, radius)
        values = np.pad(values, padding, mode="edge")
        span, target = 1, 2 * radius + 1
        while span < target:
            step = min(span, target - span)
            if axis == 0:
                values = combine(values[:-step], values[step:])
            else:
                values = combine(values[:, :-step], values[:, step:])
            span += step
    return Image.fromarray(values)


def subject_rim(
    subject: Image.Image,
    color: tuple[int, int, int] = (255, 214, 140),
    width: int = 6,
    strength: float = 0.9,
) -> Image.Image:
    """Add an outer rim-light halo hugging the cut-out edge."""
    alpha = subject.getchannel("A")
    k = max(3, width | 1)
    dil = _mask_extrema(alpha, k)
    ring = np.clip(np.asarray(dil, np.float32) / 255 - np.asarray(alpha, np.float32) / 255, 0, 1)
    ring_img = Image.fromarray((ring * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(1.0, width / 2))
    )
    ring = np.clip(np.asarray(ring_img, np.float32) / 255 * 2.2 * strength, 0, 1)
    halo = Image.new("RGBA", subject.size, (*color, 0))
    halo.putalpha(Image.fromarray((ring * 255).astype(np.uint8)))
    out = Image.alpha_composite(halo, subject)
    return out
