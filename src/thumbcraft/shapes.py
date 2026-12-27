"""Supersampled vector shapes: badges, arrows, circles, seams, stamps."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .fonts import draw_text, get_font, text_width

SS = 3


class VectorLayer:
    """Draw shapes at SS x resolution, then downsample for smooth edges."""

    def __init__(self, size: tuple[int, int]):
        self.size = size
        self.img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.img)

    def polygon(self, pts, fill=None, outline=None, width: float = 1):
        self.draw.polygon([(x * SS, y * SS) for x, y in pts], fill=fill, outline=outline)
        if outline and width > 1:
            self.draw.line(
                [(x * SS, y * SS) for x, y in list(pts) + [pts[0]]],
                fill=outline,
                width=int(width * SS),
                joint="curve",
            )

    def line(self, pts, fill, width: float):
        self.draw.line(
            [(x * SS, y * SS) for x, y in pts],
            fill=fill,
            width=max(1, int(width * SS)),
            joint="curve",
        )

    def ellipse(self, box, fill=None, outline=None, width: float = 1):
        b = [v * SS for v in box]
        self.draw.ellipse(b, fill=fill, outline=outline, width=max(1, int(width * SS)))

    def rounded_rect(self, box, radius: float, fill=None, outline=None, width: float = 1):
        b = [v * SS for v in box]
        self.draw.rounded_rectangle(
            b, radius=radius * SS, fill=fill, outline=outline, width=max(1, int(width * SS))
        )

    def pieslice(self, box, start, end, fill=None):
        self.draw.pieslice([v * SS for v in box], start, end, fill=fill)

    def finish(self) -> Image.Image:
        # Lanczos reaches three output pixels beyond the ink. Keep the
        # exact SS grid and resize from the original image via box=. A
        # separate crop can change Pillow's filter pass order on tall,
        # narrow seams and round intermediate values differently.
        bounds = self.img.getbbox()
        if bounds is None:
            return Image.new("RGBA", self.size)
        w, h = self.size
        x0, y0, x1, y1 = bounds
        left, top = max(0, x0 // SS - 3), max(0, y0 // SS - 3)
        right = min(w, (x1 + SS - 1) // SS + 3)
        bottom = min(h, (y1 + SS - 1) // SS + 3)
        size = right - left, bottom - top
        if size[0] * size[1] * 4 >= w * h * 3:
            return self.img.resize(self.size, Image.Resampling.LANCZOS)
        source = (left * SS, top * SS, right * SS, bottom * SS)
        patch = self.img.resize(size, Image.Resampling.LANCZOS, box=source)
        result = Image.new("RGBA", self.size)
        result.paste(patch, (left, top))
        return result


def composite_layer(canvas: Image.Image, layer: Image.Image) -> None:
    canvas.alpha_composite(layer)


def badge(
    canvas: Image.Image,
    xy: tuple[float, float],
    text: str,
    *,
    size: float,
    fill=(232, 184, 74, 255),
    text_fill=(20, 16, 10, 255),
    radius: float | None = None,
    pad_x: float | None = None,
    pad_y: float | None = None,
    tracking: float = 0.08,
    font_role: str = "inter",
    weight: str = "ExtraBold",
    outline=None,
    outline_width: float = 0,
    shadow: bool = True,
    anchor: str = "lt",
) -> tuple[float, float, float, float]:
    """Draw a pill/rounded badge. xy is the anchor corner (lt, rt, lm...). Returns box."""
    font = get_font(font_role, size, text, weight)
    tr = tracking * size
    tw = text_width(text.upper() if font_role != "inter" else text, font, tr)
    label = text.upper() if font_role != "inter" else text
    tw = text_width(label, font, tr)
    pad_x = size * 0.62 if pad_x is None else pad_x
    pad_y = size * 0.36 if pad_y is None else pad_y
    bbox = font.getbbox(label or "X")
    th = bbox[3] - bbox[1]
    bw = tw + pad_x * 2
    bh = th + pad_y * 2
    x, y = xy
    if anchor[0] == "r":
        x -= bw
    elif anchor[0] == "m":
        x -= bw / 2
    if len(anchor) > 1 and anchor[1] == "m":
        y -= bh / 2
    elif len(anchor) > 1 and anchor[1] == "b":
        y -= bh
    r = bh / 2 if radius is None else radius
    if shadow:
        sh = VectorLayer(canvas.size)
        sh.rounded_rect((x + 3, y + 6, x + bw + 3, y + bh + 6), r, fill=(0, 0, 0, 120))
        canvas.alpha_composite(sh.finish().filter(ImageFilter.GaussianBlur(size * 0.25)))
    lay = VectorLayer(canvas.size)
    lay.rounded_rect((x, y, x + bw, y + bh), r, fill=fill, outline=outline, width=outline_width)
    canvas.alpha_composite(lay.finish())
    d = ImageDraw.Draw(canvas)
    draw_text(d, (x + pad_x, y + bh / 2), label, font, text_fill, tracking=tr, anchor="lm")
    return (x, y, x + bw, y + bh)


def stamp(
    canvas: Image.Image,
    center: tuple[float, float],
    text: str,
    *,
    size: float,
    color=(214, 32, 38, 235),
    angle: float = -12.0,
    pad_x: float | None = None,
) -> None:
    """Rubber-stamp style label, rotated, with double border."""
    font = get_font("anton", size, text)
    tw = text_width(text.upper(), font, size * 0.06)
    pad_x = size * 0.45 if pad_x is None else pad_x
    bb = font.getbbox(text.upper())
    th = bb[3] - bb[1]
    bw, bh = int(tw + pad_x * 2), int(th + size * 0.62)
    pad = int(size * 0.6)
    lay = Image.new("RGBA", ((bw + pad * 2) * SS, (bh + pad * 2) * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x0, y0 = pad * SS, pad * SS
    lw = max(2, int(size * 0.09 * SS))
    d.rounded_rectangle(
        [x0, y0, x0 + bw * SS, y0 + bh * SS], radius=size * 0.12 * SS, outline=color, width=lw
    )
    inset = lw * 2.2
    d.rounded_rectangle(
        [x0 + inset, y0 + inset, x0 + bw * SS - inset, y0 + bh * SS - inset],
        radius=size * 0.08 * SS,
        outline=color,
        width=max(1, lw // 3),
    )
    lay = lay.resize((bw + pad * 2, bh + pad * 2), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(lay)
    draw_text(
        d,
        (pad + bw / 2, pad + bh / 2),
        text.upper(),
        font,
        color,
        tracking=size * 0.06,
        anchor="mm",
    )
    # distress: knock out noise speckles
    arr = np.asarray(lay).copy()
    rng = np.random.default_rng(5)
    noise = rng.random(arr.shape[:2])
    arr[..., 3] = np.where(noise < 0.10, (arr[..., 3] * 0.35).astype(np.uint8), arr[..., 3])
    lay = Image.fromarray(arr, "RGBA").rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(
        lay, dest=(int(center[0] - lay.size[0] / 2), int(center[1] - lay.size[1] / 2))
    )


def _bezier(p0, p1, p2, p3, n=80) -> np.ndarray:
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = (np.asarray(p, float) for p in (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3 * p3


def curved_arrow(
    canvas: Image.Image,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    bend: float = 0.35,
    width: float = 22,
    color=(226, 34, 40, 255),
    outline=(255, 255, 255, 255),
    outline_width: float = 6,
    head_scale: float = 2.6,
    shadow: bool = True,
) -> None:
    """Curved vector arrow from start to end: tapered tail, outlined head."""
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    dist = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / dist, dx / dist
    c1 = (sx + dx * 0.30 + nx * bend * dist, sy + dy * 0.30 + ny * bend * dist)
    c2 = (sx + dx * 0.70 + nx * bend * dist, sy + dy * 0.70 + ny * bend * dist)
    curve = _bezier(start, c1, c2, end, 120)
    tx, ty = curve[-1] - curve[-4]
    tl = math.hypot(tx, ty) or 1
    tx, ty = tx / tl, ty / tl
    head_len = min(width * head_scale, dist * 0.45)
    head_w = head_len * 0.58
    # arc-length parameter
    seg = np.hypot(*np.diff(curve, axis=0).T)
    arc = np.concatenate([[0], np.cumsum(seg)])
    total = arc[-1] or 1.0
    shaft_len = max(1.0, total - head_len * 0.82)
    idx = int(np.searchsorted(arc, shaft_len))
    idx = max(2, min(idx, len(curve) - 1))
    shaft = curve[:idx]
    sarc = arc[:idx]

    def ribbon(extra: float):
        left, right = [], []
        m = len(shaft)
        for i in range(m):
            p_prev = shaft[max(0, i - 1)]
            p_next = shaft[min(m - 1, i + 1)]
            vx, vy = p_next - p_prev
            vl = math.hypot(vx, vy) or 1
            px, py = -vy / vl, vx / vl
            t = sarc[i] / max(1e-6, sarc[-1])
            hw = width * (0.28 + 0.72 * t) + extra
            left.append((shaft[i][0] + px * hw, shaft[i][1] + py * hw))
            right.append((shaft[i][0] - px * hw, shaft[i][1] - py * hw))
        return left + right[::-1]

    _bx, _by = ex - tx * head_len, ey - ty * head_len
    px, py = -ty, tx

    def head(extra: float):
        tip = (ex + tx * extra * 1.6, ey + ty * extra * 1.6)
        back = head_len + extra * 0.6
        bbx, bby = ex - tx * back, ey - ty * back
        w2 = head_w + extra * 1.5
        return [tip, (bbx + px * w2, bby + py * w2), (bbx - px * w2, bby - py * w2)]

    if shadow:
        lay = VectorLayer(canvas.size)
        off = width * 0.35
        lay.polygon(
            [(x + off, y + off * 1.4) for x, y in ribbon(outline_width)], fill=(0, 0, 0, 120)
        )
        lay.polygon([(x + off, y + off * 1.4) for x, y in head(outline_width)], fill=(0, 0, 0, 120))
        canvas.alpha_composite(
            lay.finish().filter(ImageFilter.GaussianBlur(max(1.0, width * 0.35)))
        )
    if outline is not None and outline_width > 0:
        lay = VectorLayer(canvas.size)
        lay.polygon(ribbon(outline_width), fill=outline)
        lay.polygon(head(outline_width), fill=outline)
        canvas.alpha_composite(lay.finish())
    lay = VectorLayer(canvas.size)
    lay.polygon(ribbon(0), fill=color)
    lay.polygon(head(0), fill=color)
    canvas.alpha_composite(lay.finish())


def marker_circle(
    canvas: Image.Image,
    box: tuple[float, float, float, float],
    *,
    color=(226, 34, 40, 255),
    width: float = 12,
    outline=(255, 255, 255, 230),
    outline_width: float = 5,
    start: float = -60,
    sweep: float = 345,
) -> None:
    """Hand-drawn style open ellipse circling a focal area."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    pts = []
    for i in range(120):
        t = i / 119
        a = math.radians(start + sweep * t)
        wob = 1 + 0.035 * math.sin(t * math.pi) + 0.05 * t
        pts.append((cx + rx * wob * math.cos(a), cy + ry * wob * math.sin(a)))
    lay = VectorLayer(canvas.size)
    if outline is not None and outline_width > 0:
        lay.line(pts, fill=outline, width=width + outline_width * 2)
        for p in (pts[0], pts[-1]):
            r = (width + outline_width * 2) / 2
            lay.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=outline)
    lay.line(pts, fill=color, width=width)
    for p in (pts[0], pts[-1]):
        r = width / 2
        lay.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)
    canvas.alpha_composite(lay.finish())


def lightning_seam(
    canvas: Image.Image,
    top: tuple[float, float],
    bottom: tuple[float, float],
    *,
    width: float = 10,
    color=(255, 236, 150, 255),
    glow=(255, 170, 40, 255),
    seed: int = 4,
    jag: float = 26,
) -> list[tuple[float, float]]:
    """Jagged energy seam between two points with glow. Returns the seam polyline."""
    rng = np.random.default_rng(seed)
    n = 14
    pts = []
    dx, dy = bottom[0] - top[0], bottom[1] - top[1]
    ln = math.hypot(dx, dy) or 1
    nx, ny = -dy / ln, dx / ln
    for i in range(n + 1):
        t = i / n
        off = 0 if i in (0, n) else rng.uniform(-jag, jag) * (1.0 if i % 2 else -0.6)
        pts.append((top[0] + dx * t + nx * off, top[1] + dy * t + ny * off))
    glow_lay = VectorLayer(canvas.size)
    glow_lay.line(pts, fill=(*glow[:3], 200), width=width * 4.5)
    canvas.alpha_composite(glow_lay.finish().filter(ImageFilter.GaussianBlur(width * 1.8)))
    lay = VectorLayer(canvas.size)
    lay.line(pts, fill=(*glow[:3], 255), width=width * 1.9)
    lay.line(pts, fill=color, width=width)
    canvas.alpha_composite(lay.finish())
    return pts


def diagonal_mask(
    size: tuple[int, int], top_x: float, bottom_x: float, left: bool = True
) -> Image.Image:
    """L mask: 255 on the left (or right) side of the line from (top_x,0) to (bottom_x,h)."""
    lay = VectorLayer(size)
    w, h = size
    if left:
        pts = [(0, 0), (top_x, 0), (bottom_x, h), (0, h)]
    else:
        pts = [(top_x, 0), (w, 0), (w, h), (bottom_x, h)]
    lay.polygon(pts, fill=255)
    return lay.finish().getchannel("A")
