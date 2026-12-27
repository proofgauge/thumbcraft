"""Synthetic demo subjects (profile cut-outs, RGBA) and helpers for user images.

Everything is generated procedurally with numpy + Pillow so the CLI, tests,
proof sheets and studio work with zero external assets.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .effects import _mask_extrema

SS = 3  # supersampling for silhouette rasterisation


def _bez(p0, p1, p2, p3, n: int = 30) -> np.ndarray:
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = (np.asarray(p, float) for p in (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3 * p3


def _profile_points(variant: str) -> list[tuple[float, float]]:
    """Side-profile head-and-shoulders outline (facing left), x 0..1, y 0..1.25."""
    pts: list[tuple[float, float]] = []

    def add(a):
        pts.extend((float(x), float(y)) for x, y in a)

    def line(p):
        pts.append(p)

    if variant == "long":
        # back of neck hidden by hair; hair falls to the shoulder
        add(_bez((0.66, 0.86), (0.76, 0.64), (0.78, 0.40), (0.71, 0.24)))
    elif variant == "bun":
        add(_bez((0.62, 0.80), (0.70, 0.62), (0.73, 0.44), (0.70, 0.28)))
        # bun at the back of the head
        add(_bez((0.70, 0.28), (0.80, 0.26), (0.82, 0.12), (0.72, 0.10)))
        add(_bez((0.72, 0.10), (0.72, 0.04), (0.62, 0.01), (0.52, 0.04)))
    else:
        add(_bez((0.62, 0.80), (0.70, 0.62), (0.74, 0.40), (0.70, 0.24)))
    if variant != "bun":
        top = 0.71 if variant == "long" else 0.70
        add(_bez((top, 0.24), (0.66, 0.08), (0.50, 0.02), (0.40, 0.06)))
    add(_bez((0.40, 0.06), (0.31, 0.10), (0.28, 0.18), (0.285, 0.25)))
    line((0.275, 0.30))  # brow
    line((0.29, 0.33))
    add(_bez((0.29, 0.33), (0.27, 0.37), (0.22, 0.41), (0.215, 0.435)))  # nose
    line((0.25, 0.455))
    line((0.262, 0.47))
    line((0.245, 0.49))  # upper lip
    line((0.262, 0.505))
    line((0.25, 0.52))  # lower lip
    add(_bez((0.25, 0.52), (0.255, 0.56), (0.27, 0.585), (0.30, 0.60)))  # chin
    add(_bez((0.30, 0.60), (0.36, 0.615), (0.41, 0.60), (0.44, 0.57)))  # jaw
    add(_bez((0.44, 0.57), (0.455, 0.62), (0.45, 0.70), (0.46, 0.78)))  # throat
    add(_bez((0.46, 0.78), (0.40, 0.82), (0.25, 0.84), (0.12, 0.90)))  # front shoulder
    line((0.06, 1.25))
    line((1.0, 1.25))
    if variant == "long":
        add(_bez((0.98, 1.00), (0.92, 0.90), (0.80, 0.88), (0.66, 0.86)))
    else:
        add(_bez((0.98, 0.98), (0.92, 0.88), (0.78, 0.83), (0.62, 0.80)))
    return pts


def _silhouette(w: int, h: int, variant: str, mirror: bool) -> np.ndarray:
    img = Image.new("L", (w * SS, h * SS), 0)
    pts = [(x * w * SS, y * h / 1.25 * SS) for x, y in _profile_points(variant)]
    ImageDraw.Draw(img).polygon(pts, fill=255)
    if mirror:
        img = ImageOps.mirror(img)
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    return np.asarray(img, np.float32) / 255.0


def _noise(h: int, w: int, seed: int, scale: int = 6) -> np.ndarray:
    rng = np.random.default_rng(seed)
    small = rng.random((max(2, h // scale), max(2, w // scale))).astype(np.float32)
    im = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.Resampling.BICUBIC)
    return np.asarray(im, np.float32) / 255.0


def synthetic_subject(
    width: int = 640,
    height: int = 800,
    variant: str = "short",
    mirror: bool = False,
    style: str = "noir",
    seed: int = 7,
) -> Image.Image:
    """Return a rim-lit side-profile head-and-shoulders cut-out (RGBA).

    variant: short, long or bun. style: noir (dark silhouette with coloured
    rim light) or tone (mid-tone duotone).
    """
    w, h = max(8, int(width)), max(8, int(height))
    mask = _silhouette(w, h, variant, mirror)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xx / w
    if mirror:
        nx = 1.0 - nx
    ny = yy / h * 1.25

    if style == "tone":
        base = np.array([0.50, 0.40, 0.36], np.float32)
    else:
        base = np.array([0.085, 0.095, 0.125], np.float32)
    glow = np.exp(-(((nx - 0.40) / 0.30) ** 2 + ((ny - 0.36) / 0.42) ** 2))
    lum = 0.75 + 0.55 * glow
    grain = 0.94 + 0.12 * _noise(h, w, seed, scale=max(3, w // 120))
    rgb = base[None, None, :] * (lum * grain)[..., None]
    cloth = np.clip((ny - 0.86) / 0.08, 0, 1)
    rgb = rgb * (1 - 0.35 * cloth[..., None])

    m_img = Image.fromarray((mask * 255).astype(np.uint8))
    k = max(3, (w // 55) | 1)
    eroded = np.asarray(_mask_extrema(m_img, k, minimum=True), np.float32) / 255.0
    edge = np.clip(mask - eroded, 0, 1)
    edge = (
        np.asarray(
            Image.fromarray((edge * 255).astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(max(0.8, w / 190))
            ),
            np.float32,
        )
        / 255.0
    )
    rim = np.clip(edge * 3.4, 0, 1)
    face_side = np.clip((0.64 - nx) / 0.30, 0, 1)
    warm = np.array([1.0, 0.82, 0.55], np.float32)
    cool = np.array([0.35, 0.75, 1.0], np.float32)
    rgb = rgb + rim[..., None] * face_side[..., None] * warm * 1.25
    rgb = rgb + rim[..., None] * (1 - face_side)[..., None] * cool * 0.95
    halo = (
        np.asarray(
            Image.fromarray((rim * 255).astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(max(2.0, w / 40))
            ),
            np.float32,
        )
        / 255.0
    )
    rgb = rgb + halo[..., None] * face_side[..., None] * warm * 0.35 * mask[..., None]

    rgb = np.clip(rgb, 0, 1) * mask[..., None]
    out = np.dstack([rgb, mask])
    return Image.fromarray((out * 255).astype(np.uint8), "RGBA")


def synthetic_scene(
    width: int = 1280, height: int = 720, kind: str = "city", seed: int = 3
) -> Image.Image:
    """Full-frame synthetic background scenes: city, archive, studio, map."""
    w, h = int(width), int(height)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx, ny = xx / w, yy / h
    rng = np.random.default_rng(seed)
    if kind == "archive":
        base = np.stack(
            [0.34 + 0.10 * (1 - ny), 0.27 + 0.08 * (1 - ny), 0.19 + 0.05 * (1 - ny)], -1
        )
        fibres = 0.92 + 0.16 * _noise(h, w, seed, 3)
        blotch = 0.90 + 0.18 * _noise(h, w, seed + 1, max(20, w // 12))
        base *= (fibres * blotch)[..., None]
        img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
        d = ImageDraw.Draw(img, "RGBA")
        for i in range(14):
            y0 = int(h * (0.06 + i * 0.07))
            d.line([(w * 0.04, y0), (w * 0.96, y0)], fill=(60, 40, 25, 40), width=1)
        for i in range(60):
            x0 = rng.uniform(0.06, 0.9) * w
            y0 = rng.uniform(0.05, 0.95) * h
            ln = rng.uniform(0.02, 0.08) * w
            pts = [(x0 + t * ln / 8, y0 + np.sin(t * 1.3 + i) * h * 0.006) for t in range(9)]
            d.line(pts, fill=(45, 30, 20, 70), width=max(1, h // 400))
        return img
    if kind == "map":
        base = np.stack([0.07 + 0.05 * nx, 0.10 + 0.05 * ny, 0.16 + 0.04 * (1 - nx)], -1)
        img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
        d = ImageDraw.Draw(img, "RGBA")
        step = max(24, w // 26)
        for x in range(0, w, step):
            d.line([(x, 0), (x, h)], fill=(120, 170, 210, 26), width=1)
        for y in range(0, h, step):
            d.line([(0, y), (w, y)], fill=(120, 170, 210, 26), width=1)
        for k in range(5):
            cx, cy = rng.uniform(0.05, 0.95) * w, rng.uniform(0.05, 0.95) * h
            pts = []
            for a in np.linspace(0, 2 * np.pi, 90):
                r = (0.12 + 0.05 * np.sin(3 * a + k * 1.7) + 0.025 * np.cos(9 * a + k)) * w
                pts.append((cx + r * np.cos(a), cy + r * 0.62 * np.sin(a)))
            d.polygon(pts, fill=(60, 100, 130, 55), outline=(150, 200, 230, 80))
        for k in range(7):
            y0 = h * (0.1 + k * 0.12)
            pts = [(x, y0 + np.sin(x / w * 9 + k) * h * 0.04) for x in range(0, w, 8)]
            d.line(pts, fill=(130, 180, 210, 30), width=1)
        return img
    if kind == "studio":
        r = np.sqrt(((nx - 0.64) / 0.7) ** 2 + ((ny - 0.38) / 0.8) ** 2)
        lum = np.clip(1 - r, 0, 1) ** 1.6
        base = np.stack([0.05 + 0.20 * lum, 0.05 + 0.20 * lum, 0.07 + 0.24 * lum], -1)
        return Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
    sky_top = np.array([0.04, 0.06, 0.12])
    sky_bot = np.array([0.46, 0.24, 0.20])
    t = np.clip(ny / 0.8, 0, 1)[..., None]
    base = sky_top * (1 - t) + sky_bot * t
    img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([w * 0.55, h * 0.35, w * 0.95, h * 0.85], fill=(255, 150, 80, 80))
    img = Image.alpha_composite(
        img.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(w / 18))
    ).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    for layer, (col, ymax, ymin) in enumerate(
        [((34, 34, 52), 0.62, 0.40), ((13, 14, 22), 0.78, 0.52)]
    ):
        x = -10
        while x < w:
            bw = int(rng.uniform(0.03, 0.08) * w)
            top = int(h * rng.uniform(ymin, ymax))
            d.rectangle([x, top, x + bw, h], fill=(*col, 255))
            if layer == 1:
                for wy in range(top + 8, h - 6, max(8, h // 50)):
                    for wx in range(x + 5, x + bw - 5, max(7, w // 120)):
                        if rng.random() < 0.35:
                            d.rectangle([wx, wy, wx + 3, wy + 4], fill=(255, 200, 120, 180))
            x += bw + int(rng.uniform(0.004, 0.015) * w)
    return img


def load_subject(
    path: str | Path | Image.Image | None,
    size: tuple[int, int],
    variant: str = "short",
    mirror: bool = False,
    style: str = "noir",
) -> Image.Image:
    """Load a user image as RGBA, or synthesise a cut-out subject."""
    if path is None:
        return synthetic_subject(size[0], size[1], variant=variant, mirror=mirror, style=style)
    if isinstance(path, Image.Image):
        return ImageOps.exif_transpose(path).convert("RGBA")
    with Image.open(path) as img:
        return ImageOps.exif_transpose(img).convert("RGBA")


def has_cutout_alpha(img: Image.Image) -> bool:
    """True if the image has meaningful transparency (a cut-out subject)."""
    if img.mode != "RGBA":
        return False
    a = np.asarray(img.getchannel("A"))
    return bool((a < 250).mean() > 0.02)


def cover(
    img: Image.Image, size: tuple[int, int], focus: tuple[float, float] = (0.5, 0.4)
) -> Image.Image:
    """Resize and crop to fill size keeping aspect ratio."""
    tw, th = max(1, size[0]), max(1, size[1])
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = max(tw, int(round(sw * scale))), max(th, int(round(sh * scale)))
    r = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left = int(round((nw - tw) * focus[0]))
    top = int(round((nh - th) * focus[1]))
    return r.crop((left, top, left + tw, top + th))
