"""Thumbnail compositor: renders the six high-CTR archetypes."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from thumbcraft._output import source_paths, staged_output, with_sources

from .effects import (
    GRADES,
    grade,
    grain,
    horizontal_fade,
    linear_gradient,
    paste_with_shadow,
    radial_glow,
    subject_rim,
    vignette,
)
from .fonts import draw_text, get_font, text_width
from .presets import PRESET_NAMES, get_preset
from .shapes import (
    VectorLayer,
    badge,
    curved_arrow,
    diagonal_mask,
    lightning_seam,
    marker_circle,
    stamp,
)
from .subjects import (
    cover,
    has_cutout_alpha,
    load_subject,
    synthetic_scene,
    synthetic_subject,
)

SIZES = {"720p": (1280, 720), "1080p": (1920, 1080)}
BASE_W, BASE_H = 1280, 720


def parse_size(size: str | tuple[int, int]) -> tuple[int, int]:
    if isinstance(size, tuple):
        w, h = size
    elif size in SIZES:
        w, h = SIZES[size]
    elif "x" in str(size):
        w, h = (int(v) for v in str(size).lower().split("x"))
    else:
        raise ValueError(f"unknown size {size!r}; use 720p, 1080p or WxH")
    if w < 320 or h < 180 or abs(w / h - 16 / 9) > 0.02:
        raise ValueError("thumbnail size must be 16:9 and at least 320x180")
    return int(w), int(h)


def parse_color(value: str | tuple | None) -> tuple[int, int, int] | None:
    if value is None or value == "":
        return None
    if isinstance(value, tuple):
        return tuple(int(v) for v in value[:3])  # type: ignore[return-value]
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"invalid colour {value!r}; use #RRGGBB")
    return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@dataclass
class RenderResult:
    image: Image.Image
    preset: str
    title: str
    subtitle: str
    badge: str
    text_boxes: list[tuple[float, float, float, float]] = field(default_factory=list)
    text_mask: Image.Image | None = None
    headline_colors: list[tuple[int, int, int]] = field(default_factory=list)
    grade: str = "none"


class _Ctx:
    """Per-render context in 1280x720 design units scaled by s."""

    def __init__(self, size, preset, title, subtitle, badge, accent, image, image2, grade_name):
        self.W, self.H = size
        self.s = self.W / BASE_W
        self.preset = preset
        self.title = title
        self.subtitle = subtitle
        self.badge = badge
        self.accent = accent
        self.image = image
        self.image2 = image2
        self.grade_name = grade_name
        self.canvas = Image.new("RGBA", size, (0, 0, 0, 255))
        self.boxes: list[tuple[float, float, float, float]] = []
        self.mask = Image.new("L", size, 0)
        self.colors: list[tuple[int, int, int]] = []

    def u(self, v: float) -> float:
        return v * self.s

    # ---- text -----------------------------------------------------------
    def text(
        self,
        xy,
        text: str,
        role: str,
        size: float,
        fill,
        *,
        anchor="la",
        tracking=0.0,
        stroke=0.0,
        stroke_fill=(0, 0, 0, 255),
        shadow=0.0,
        shadow_offset=(0, 6),
        shadow_alpha=170,
        record=True,
        weight="",
        max_width: float | None = None,
    ):
        if not text:
            return (0, 0, 0, 0)
        px = size * self.s
        font = get_font(role, px, text, weight)
        tr = tracking * px
        if max_width is not None:
            while text_width(text, font, tr) > max_width * self.s and px > 10:
                px -= max(1.0, px * 0.03)
                font = get_font(role, px, text, weight)
                tr = tracking * px
        x, y = xy[0] * self.s, xy[1] * self.s
        w = text_width(text, font, tr)
        asc, desc = font.getmetrics()
        # compute box from anchor
        if anchor[0] == "m":
            bx0 = x - w / 2
        elif anchor[0] == "r":
            bx0 = x - w
        else:
            bx0 = x
        va = anchor[1] if len(anchor) > 1 else "a"
        if va == "m":
            by0 = y - (asc + desc) / 2
        elif va in ("s", "b", "d"):
            by0 = y - asc
        else:
            by0 = y
        bh = asc + desc
        box = (bx0, by0, bx0 + w, by0 + bh)
        st = stroke * self.s
        if shadow > 0:
            sh = Image.new("RGBA", self.canvas.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(sh)
            draw_text(
                sd,
                (x + shadow_offset[0] * self.s, y + shadow_offset[1] * self.s),
                text,
                font,
                (0, 0, 0, shadow_alpha),
                tracking=tr,
                anchor=anchor,
                stroke_width=int(round(st)),
                stroke_fill=(0, 0, 0, shadow_alpha),
            )
            self.canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(shadow * self.s)))
        d = ImageDraw.Draw(self.canvas)
        draw_text(
            d,
            (x, y),
            text,
            font,
            fill,
            tracking=tr,
            anchor=anchor,
            stroke_width=int(round(st)),
            stroke_fill=stroke_fill,
        )
        if record:
            self.boxes.append(box)
            md = ImageDraw.Draw(self.mask)
            draw_text(
                md,
                (x, y),
                text,
                font,
                255,
                tracking=tr,
                anchor=anchor,
                stroke_width=int(round(st)),
                stroke_fill=255,
            )
            self.colors.append(tuple(fill[:3]))
        return box

    def fit_lines(self, lines, role, max_size, max_width, weight="", tracking=0.0):
        size = max_size
        while size > 12:
            font = get_font(role, size * self.s, lines[0] if lines else "", weight)
            widest = max(text_width(ln, font, tracking * size * self.s) for ln in lines)
            if widest <= max_width * self.s:
                break
            size *= 0.96
        return size

    # ---- subjects -------------------------------------------------------
    def subject(self, path, variant, mirror=False, style="noir", height=720):
        h = int(self.u(height))
        w = int(h * 0.8)
        if path is None:
            return synthetic_subject(w, h, variant=variant, mirror=mirror, style=style)
        img = load_subject(path, (w, h))
        if has_cutout_alpha(img):
            scale = h / img.size[1]
            return img.resize((max(1, int(img.size[0] * scale)), h), Image.Resampling.LANCZOS)
        return img

    def background_photo(self, path, scene, grade_name=None, focus=(0.5, 0.45)):
        if path is None:
            img = synthetic_scene(self.W, self.H, scene).convert("RGBA")
        else:
            img = cover(load_subject(path, (self.W, self.H)), (self.W, self.H), focus)
        g = self.grade_name if grade_name is None else grade_name
        if g and g != "none":
            img = grade(img, g)
        return img.convert("RGBA")


def _split_lines(text: str) -> list[str]:
    text = text.replace("\\n", "\n")
    text = text.replace("|", "\n")
    lines = [ln.strip() for ln in text.split("\n")]
    return [ln for ln in lines if ln] or [""]


def _auto_lines(text: str, max_lines: int = 3) -> list[str]:
    if "\n" in text or "\\n" in text or "|" in text:
        return _split_lines(text)
    words = text.split()
    if len(words) <= 3 or max_lines == 1:
        return [" ".join(words)] if words else [""]
    # balance into 2 lines
    best, best_diff = 1, 1e9
    for i in range(1, len(words)):
        a, b = len(" ".join(words[:i])), len(" ".join(words[i:]))
        if abs(a - b) < best_diff:
            best, best_diff = i, abs(a - b)
    return [" ".join(words[:best]), " ".join(words[best:])]


# --------------------------------------------------------------------------
# Archetypes
# --------------------------------------------------------------------------


def _docu_verdict(c: _Ctx) -> None:
    s = c.s
    W, H = c.W, c.H
    # right side: scene or photo
    bg = c.background_photo(c.image if c.image and not _is_cutout(c.image) else None, "city")
    c.canvas.alpha_composite(bg)
    slate = (17, 22, 31)
    crimson = (122, 18, 28)
    # left panel with diagonal edge
    top_x, bot_x = c.u(720), c.u(620)
    panel = VectorLayer((W, H))
    panel.polygon([(0, 0), (top_x, 0), (bot_x, H), (0, H)], fill=(*slate, 255))
    c.canvas.alpha_composite(panel.finish())
    # crimson wedge behind the diagonal
    wedge = VectorLayer((W, H))
    wedge.polygon(
        [(top_x, 0), (top_x + c.u(26), 0), (bot_x + c.u(26), H), (bot_x, H)], fill=(*crimson, 255)
    )
    c.canvas.alpha_composite(wedge.finish())
    gold = c.accent
    seam = VectorLayer((W, H))
    seam.polygon(
        [(top_x + c.u(26), 0), (top_x + c.u(31), 0), (bot_x + c.u(31), H), (bot_x + c.u(26), H)],
        fill=(*gold, 255),
    )
    c.canvas.alpha_composite(seam.finish())
    # subtle texture on panel
    c.canvas.alpha_composite(
        radial_glow((W, H), (0.12, 0.15), 0.55, (60, 80, 120), 0.35),
    )
    # subject on the right
    if c.image and _is_cutout(c.image):
        subj = c.subject(c.image, "short", mirror=True)
    elif c.image:
        subj = None
    else:
        subj = c.subject(None, "short", mirror=True, style="noir")
    if subj is not None:
        subj = subject_rim(subj, (255, 206, 130), width=max(3, int(5 * s)), strength=0.7)
        x = int(W - subj.size[0] * 0.92)
        y = int(H - subj.size[1]) + int(c.u(10))
        paste_with_shadow(c.canvas, subj, (x, y), blur=c.u(26), shadow_alpha=0.6)
    c.canvas = vignette(c.canvas.convert("RGB"), 0.6, 0.7).convert("RGBA")

    # badge
    if c.badge:
        badge(
            c.canvas,
            (c.u(64), c.u(62)),
            c.badge,
            size=c.u(30),
            fill=(*gold, 255),
            text_fill=(24, 18, 8, 255),
            tracking=0.1,
        )
    lines = _auto_lines(c.title)
    size = c.fit_lines(lines, "anton", 128 if len(lines) <= 2 else 104, 560)
    y = 190 if len(lines) <= 2 else 170
    if not c.badge:
        y -= 60
    for i, ln in enumerate(lines):
        col = (255, 255, 255, 255) if i < len(lines) - 1 or len(lines) == 1 else (*gold, 255)
        c.text(
            (64, y),
            ln.upper(),
            "anton",
            size,
            col,
            shadow=10,
            shadow_offset=(0, 8),
            shadow_alpha=190,
        )
        y += size * 1.02
    if c.subtitle:
        yy = y + 22
        bar = VectorLayer((W, H))
        bar.rounded_rect(
            (c.u(64), c.u(yy + 6), c.u(72), c.u(yy + 40)), c.u(3), fill=(*crimson, 255)
        )
        c.canvas.alpha_composite(bar.finish())
        c.text(
            (86, yy),
            c.subtitle,
            "inter",
            30,
            (222, 226, 234, 255),
            weight="SemiBold",
            max_width=540,
        )


def _is_cutout(path) -> bool:
    if path is None:
        return False
    try:
        img = load_subject(path, (10, 10))
    except OSError:
        return False
    return has_cutout_alpha(img)


def _versus_split(c: _Ctx) -> None:
    W, H = c.W, c.H
    top_x, bot_x = c.u(720), c.u(560)
    # left: cool
    if c.image and not _is_cutout(c.image):
        left_bg = c.background_photo(c.image, "studio", "none")
        left_bg = grade(left_bg, "teal-orange", 0.4)
    else:
        left_bg = linear_gradient((W, H), (18, 52, 96), (6, 16, 34), 60).convert("RGBA")
        left_bg.alpha_composite(radial_glow((W, H), (0.22, 0.35), 0.45, (60, 160, 255), 0.55))
    # right: warm
    if c.image2 and not _is_cutout(c.image2):
        right_bg = cover(load_subject(c.image2, (W, H)), (W, H)).convert("RGBA")
    elif c.image and not _is_cutout(c.image):
        right_bg = ImageOps.mirror(c.background_photo(c.image, "studio", "none"))
    else:
        right_bg = linear_gradient((W, H), (120, 22, 26), (40, 6, 10), 120).convert("RGBA")
        right_bg.alpha_composite(radial_glow((W, H), (0.80, 0.35), 0.45, (255, 110, 50), 0.55))
    mask_l = diagonal_mask((W, H), top_x, bot_x, left=True)
    comp = right_bg.copy()
    comp.paste(left_bg, (0, 0), mask_l)
    c.canvas.alpha_composite(comp)

    # subjects
    left_path = c.image if c.image and _is_cutout(c.image) else None
    right_path = c.image2 if c.image2 and _is_cutout(c.image2) else None
    if not (c.image and not _is_cutout(c.image)):
        ls = c.subject(left_path, "short", mirror=True, style="noir", height=700)
        ls = subject_rim(ls, (120, 200, 255), width=max(3, int(5 * c.s)), strength=0.8)
        paste_with_shadow(c.canvas, ls, (int(c.u(20)), int(H - ls.size[1] + c.u(30))), blur=c.u(24))
    if not (c.image2 and not _is_cutout(c.image2)) and not (
        c.image and not _is_cutout(c.image) and not c.image2
    ):
        rs = c.subject(right_path, "bun", mirror=False, style="noir", height=700)
        rs = subject_rim(rs, (255, 170, 90), width=max(3, int(5 * c.s)), strength=0.8)
        paste_with_shadow(
            c.canvas,
            rs,
            (int(W - rs.size[0] - c.u(20)), int(H - rs.size[1] + c.u(30))),
            blur=c.u(24),
        )
    # re-clip? subjects may cross seam; acceptable as overlap drama. Draw seam on top.
    lightning_seam(c.canvas, (top_x, 0), (bot_x, H), width=c.u(9), seed=4, jag=c.u(24))

    # VS emblem
    cx, cy = (top_x + bot_x) / 2, H * 0.40
    r = c.u(78)
    lay = VectorLayer((W, H))
    lay.ellipse(
        (cx - r - c.u(8), cy - r - c.u(8), cx + r + c.u(8), cy + r + c.u(8)),
        fill=(255, 255, 255, 255),
    )
    lay.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(14, 14, 18, 255))
    sh = VectorLayer((W, H))
    sh.ellipse((cx - r, cy - r + c.u(10), cx + r, cy + r + c.u(10)), fill=(0, 0, 0, 150))
    c.canvas.alpha_composite(sh.finish().filter(ImageFilter.GaussianBlur(c.u(14))))
    c.canvas.alpha_composite(lay.finish())
    c.text(
        (cx / c.s, cy / c.s - 4),
        (c.badge or "VS").upper(),
        "anton",
        104,
        (*c.accent, 255),
        anchor="mm",
        record=False,
    )

    # labels
    left_label = c.title.upper()
    right_label = (c.subtitle or "").upper()
    for label, anchor_x, anchor, col in (
        (left_label, 56, "l", (255, 255, 255, 255)),
        (right_label, 1224, "r", (255, 255, 255, 255)),
    ):
        if not label:
            continue
        size = c.fit_lines([label], "anton", 92, 400)
        font = get_font("anton", size * c.s, label)
        tw = text_width(label, font) / c.s
        pad_x, pad_y = 26, 14
        bw, bh = tw + pad_x * 2, size * 1.02 + pad_y * 2
        x0 = anchor_x if anchor == "l" else anchor_x - bw
        y0 = 720 - 118 - bh
        lay = VectorLayer((W, H))
        lay.rounded_rect(
            (c.u(x0), c.u(y0), c.u(x0 + bw), c.u(y0 + bh)), c.u(10), fill=(8, 8, 12, 225)
        )
        lay.rounded_rect(
            (c.u(x0), c.u(y0), c.u(x0 + 12), c.u(y0 + bh)),
            c.u(5),
            fill=(70, 170, 255, 255) if anchor == "l" else (255, 92, 60, 255),
        )
        c.canvas.alpha_composite(lay.finish())
        c.text((x0 + pad_x + 6, y0 + bh / 2), label, "anton", size, col, anchor="lm")


def _red_arrow_expose(c: _Ctx) -> None:
    W, H = c.W, c.H
    bg = c.background_photo(
        c.image, "archive" if c.image is None else "city", None, focus=(0.5, 0.5)
    )
    if c.image is None:
        # archive desk with documents and a small scene of interest
        bg = synthetic_scene(W, H, "map").convert("RGBA")
        bg = grade(bg, "teal-orange", 0.35)
        # documents laid on the desk
        for x, y, ang, col in (
            (905, 60, -8, (214, 206, 188)),
            (640, 150, 7, (222, 214, 196)),
            (800, 330, -4, (232, 224, 206)),
        ):
            doc = Image.new("RGBA", (int(c.u(340)), int(c.u(240))), (*col, 255))
            dd = ImageDraw.Draw(doc)
            dd.rectangle([c.u(26), c.u(24), c.u(190), c.u(36)], fill=(50, 44, 40, 190))
            for k in range(7):
                yy = c.u(58 + k * 24)
                dd.rectangle(
                    [c.u(26), yy, c.u(314 - (k % 3) * 60), yy + c.u(7)], fill=(90, 80, 70, 160)
                )
            dd.rectangle([c.u(236), c.u(160), c.u(314), c.u(212)], fill=(150, 40, 40, 130))
            doc = doc.rotate(ang, expand=True, resample=Image.Resampling.BICUBIC)
            shadow = Image.new("RGBA", doc.size, (0, 0, 0, 0))
            shadow.putalpha(doc.getchannel("A").point(lambda v: int(v * 0.55)))
            shadow = shadow.filter(ImageFilter.GaussianBlur(c.u(12)))
            c_x, c_y = int(c.u(x)), int(c.u(y))
            bg.alpha_composite(shadow, dest=(c_x + int(c.u(8)), c_y + int(c.u(12))))
            bg.alpha_composite(doc, dest=(c_x, c_y))
    c.canvas.alpha_composite(bg)
    # darken left for headline legibility
    c.canvas.alpha_composite(horizontal_fade((W, H), (6, 8, 14), 0.30, 0.62, 0.92))
    c.canvas = vignette(c.canvas.convert("RGB"), 0.55, 0.7).convert("RGBA")

    # focal point
    fx, fy = c.u(1000), c.u(520)
    # zoom callout: magnified circle inset top-right
    zr = c.u(122)
    zcx, zcy = c.u(1112), c.u(164)
    src = c.canvas.convert("RGB")
    crop_r = zr / 2.1
    region = src.crop((int(fx - crop_r), int(fy - crop_r), int(fx + crop_r), int(fy + crop_r)))
    region = region.resize((int(zr * 2), int(zr * 2)), Image.Resampling.LANCZOS)
    region = grade(region, "vibrant-pop", 0.5)
    circ = VectorLayer((int(zr * 2), int(zr * 2)))
    circ.ellipse((0, 0, zr * 2, zr * 2), fill=(255, 255, 255, 255))
    mask = circ.finish().convert("L")
    shadow = Image.new("RGBA", (int(zr * 2 + c.u(60)), int(zr * 2 + c.u(60))), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        [c.u(30), c.u(38), c.u(30) + zr * 2, c.u(38) + zr * 2], fill=(0, 0, 0, 170)
    )
    c.canvas.alpha_composite(
        shadow.filter(ImageFilter.GaussianBlur(c.u(14))),
        dest=(int(zcx - zr - c.u(30)), int(zcy - zr - c.u(30))),
    )
    c.canvas.paste(region.convert("RGBA"), (int(zcx - zr), int(zcy - zr)), mask)
    ring = VectorLayer((W, H))
    ring.ellipse(
        (zcx - zr - c.u(7), zcy - zr - c.u(7), zcx + zr + c.u(7), zcy + zr + c.u(7)),
        outline=(255, 255, 255, 255),
        width=c.u(9),
    )
    ring.ellipse(
        (zcx - zr - c.u(15), zcy - zr - c.u(15), zcx + zr + c.u(15), zcy + zr + c.u(15)),
        outline=(226, 34, 40, 255),
        width=c.u(6),
    )
    c.canvas.alpha_composite(ring.finish())

    # circled focal area + arrow from zoom to focus
    marker_circle(
        c.canvas,
        (fx - c.u(112), fy - c.u(80), fx + c.u(112), fy + c.u(80)),
        width=c.u(11),
        outline_width=c.u(4),
    )
    curved_arrow(
        c.canvas,
        (c.u(1090), c.u(318)),
        (c.u(1062), c.u(432)),
        bend=0.28,
        width=c.u(24),
    )

    # headline
    lines = _auto_lines(c.title)
    size = c.fit_lines(lines, "anton", 124, 600)
    y = 150 if len(lines) <= 2 else 110
    for i, ln in enumerate(lines):
        col = (255, 255, 255, 255) if i == 0 else (255, 214, 64, 255)
        c.text(
            (60, y),
            ln.upper(),
            "anton",
            size,
            col,
            stroke=0,
            shadow=12,
            shadow_offset=(0, 8),
            shadow_alpha=220,
        )
        y += size * 1.0
    if c.subtitle:
        c.text(
            (62, y + 18),
            c.subtitle,
            "inter",
            32,
            (230, 232, 238, 255),
            weight="SemiBold",
            max_width=560,
            shadow=6,
        )
    if c.badge:
        stamp(c.canvas, (c.u(300), c.u(590)), c.badge, size=c.u(78), angle=-9)


def _timeline_reveal(c: _Ctx) -> None:
    W, H = c.W, c.H
    p = get_preset("timeline-reveal")
    yl = p.demo_extra["year_left"]
    yr = p.demo_extra["year_right"]
    if c.badge and "/" in c.badge:
        a, b = c.badge.split("/", 1)
        yl, yr = a.strip() or yl, b.strip() or yr
    split = W // 2
    if c.image:
        full = cover(load_subject(c.image, (W, H)), (W, H)).convert("RGBA")
        left = full.copy()
        right = (
            cover(load_subject(c.image2, (W, H)), (W, H)).convert("RGBA")
            if c.image2
            else full.copy()
        )
    else:
        left = synthetic_scene(W, H, "city", seed=5).convert("RGBA")
        right = synthetic_scene(W, H, "city", seed=5).convert("RGBA")
    left = grade(left, "archival-sepia")
    right = grade(right, "teal-orange")
    c.canvas.paste(left.crop((0, 0, split, H)), (0, 0))
    c.canvas.paste(right.crop((split, 0, W, H)), (split, 0))

    # subjects: past (left, facing right) and present (right)
    lpath = None
    rpath = None
    if not c.image:
        ls = synthetic_subject(
            int(c.u(520)), int(c.u(650)), variant="long", mirror=True, style="tone"
        )
        ls = grade(ls, "archival-sepia", 0.8)
        paste_with_shadow(
            c.canvas,
            ls,
            (int(c.u(30)), int(H - ls.size[1] + c.u(20))),
            blur=c.u(20),
            shadow_alpha=0.5,
        )
        rs = synthetic_subject(
            int(c.u(520)), int(c.u(650)), variant="short", mirror=False, style="noir"
        )
        rs = subject_rim(rs, (120, 220, 255), width=max(3, int(5 * c.s)), strength=0.7)
        paste_with_shadow(
            c.canvas,
            rs,
            (int(W - c.u(550)), int(H - rs.size[1] + c.u(20))),
            blur=c.u(20),
            shadow_alpha=0.5,
        )
    del lpath, rpath
    # film scratches on left
    scratches = VectorLayer((W, H))
    rng = np.random.default_rng(2)
    for _ in range(9):
        x = rng.uniform(0, split)
        scratches.line(
            [(x, 0), (x + rng.uniform(-8, 8) * c.s, H)],
            fill=(255, 245, 220, int(rng.uniform(18, 50))),
            width=c.u(rng.uniform(1, 2.5)),
        )
    lay = scratches.finish()
    lm = Image.new("L", (W, H), 0)
    ImageDraw.Draw(lm).rectangle([0, 0, split, H], fill=255)
    lay.putalpha(Image.fromarray(np.minimum(np.asarray(lay.getchannel("A")), np.asarray(lm))))
    c.canvas.alpha_composite(lay)

    # divider
    div = VectorLayer((W, H))
    div.line([(split, 0), (split, H)], fill=(255, 255, 255, 235), width=c.u(6))
    c.canvas.alpha_composite(div.finish())
    c.canvas = vignette(c.canvas.convert("RGB"), 0.55, 0.72).convert("RGBA")

    # dark band behind top for title legibility
    band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    for i in range(int(c.u(330))):
        a = int(200 * (1 - i / c.u(330)) ** 1.3)
        bd.line([(0, i), (W, i)], fill=(0, 0, 0, a))
    c.canvas.alpha_composite(band)

    # year badges
    for label, x, anchor, fill in (
        (yl, 48, "lt", (232, 214, 176, 255)),
        (yr, 1232, "rt", (80, 220, 230, 255)),
    ):
        badge(
            c.canvas,
            (c.u(x), c.u(44)),
            label,
            size=c.u(44),
            fill=fill,
            text_fill=(20, 16, 12, 255),
            font_role="bebas",
            tracking=0.06,
            anchor=anchor[0] + "t",
            radius=c.u(8),
        )
        c.boxes.append(_last_badge_box(c, label, x, anchor))
        c.colors.append((20, 16, 12))
        _mark_box(c, c.boxes[-1], label, 44)

    lines = _auto_lines(c.title, max_lines=1)
    if len(lines) > 2:
        lines = lines[:2]
    size = c.fit_lines(lines, "anton", 112, 900)
    y = 44
    for ln in lines:
        c.text(
            (640, y),
            ln.upper(),
            "anton",
            size,
            (255, 255, 255, 255),
            anchor="ma",
            shadow=12,
            shadow_offset=(0, 6),
            shadow_alpha=220,
            stroke=2,
            stroke_fill=(10, 8, 6, 255),
        )
        y += size * 0.98
    if c.subtitle:
        c.text(
            (640, y + 6),
            c.subtitle.upper(),
            "inter",
            28,
            (240, 230, 210, 255),
            anchor="ma",
            weight="Bold",
            tracking=0.12,
            shadow=6,
        )


def _mark_box(
    c: _Ctx, box, text: str, size: float, role: str = "bebas", tracking: float = 0.06
) -> None:
    """Draw badge label glyphs into the text mask (box in pixels, size in design units)."""
    px = size * c.s
    font = get_font(role, px, text)
    draw_text(
        ImageDraw.Draw(c.mask),
        ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2),
        text.upper(),
        font,
        255,
        tracking=tracking * px,
        anchor="mm",
    )


def _last_badge_box(c: _Ctx, label, x, anchor):
    # approximate badge bounds for analysis (badges drawn by shapes.badge)
    font = get_font("bebas", c.u(44), label)
    tw = text_width(label.upper(), font, 0.06 * c.u(44))
    bw = tw + c.u(44) * 1.24
    bh = c.u(44) * 1.5
    x0 = c.u(x) if anchor == "lt" else c.u(x) - bw
    y0 = c.u(44)
    return (x0, y0, x0 + bw, y0 + bh)


def _minimal_authority(c: _Ctx) -> None:
    W, H = c.W, c.H
    bg = linear_gradient((W, H), (26, 27, 32), (8, 8, 11), 110).convert("RGBA")
    bg.alpha_composite(radial_glow((W, H), (0.74, 0.36), 0.55, (120, 112, 100), 0.45, 1.5))
    c.canvas.alpha_composite(bg)
    if c.image and not _is_cutout(c.image):
        photo = c.background_photo(c.image, "studio")
        photo = grade(photo, "mono", 0.8)
        c.canvas.alpha_composite(photo)
        c.canvas.alpha_composite(horizontal_fade((W, H), (8, 8, 11), 0.35, 0.7, 0.95))
    else:
        path = c.image if c.image and _is_cutout(c.image) else None
        subj = c.subject(path, "short", mirror=False, style="noir", height=760)
        # warm rim glow behind subject
        c.canvas.alpha_composite(radial_glow((W, H), (0.76, 0.42), 0.40, (*c.accent,), 0.30, 2.0))
        subj = subject_rim(subj, (255, 226, 180), width=max(3, int(4 * c.s)), strength=0.55)
        paste_with_shadow(
            c.canvas,
            subj,
            (int(c.u(700)), int(H - subj.size[1] + c.u(60))),
            blur=c.u(30),
            shadow_alpha=0.7,
        )
    c.canvas = vignette(c.canvas.convert("RGB"), 0.5, 0.75).convert("RGBA")
    # thin gold rule
    rule = VectorLayer((W, H))
    rule.line([(c.u(84), c.u(150)), (c.u(164), c.u(150))], fill=(*c.accent, 255), width=c.u(5))
    c.canvas.alpha_composite(rule.finish())
    if c.badge:
        c.text(
            (180, 150),
            c.badge.upper(),
            "inter",
            24,
            (*c.accent, 255),
            anchor="lm",
            weight="Bold",
            tracking=0.22,
        )

    words = c.title.replace("\\n", "\n")
    lines = _auto_lines(words)
    lines = lines[:3]
    size = c.fit_lines(lines, "anton", 190 if len(lines) <= 2 else 140, 640)
    total = size * 0.96 * len(lines)
    y = 360 - total / 2 + 20
    for i, ln in enumerate(lines):
        col = (246, 244, 238, 255) if i == 0 else (*c.accent, 255)
        c.text(
            (84, y),
            ln.upper(),
            "anton",
            size,
            col,
            shadow=14,
            shadow_offset=(0, 10),
            shadow_alpha=150,
        )
        y += size * 0.96
    if c.subtitle:
        c.text(
            (86, y + 26),
            c.subtitle,
            "playfair-italic",
            38,
            (206, 202, 194, 255),
            weight="Medium",
            max_width=600,
        )


def _data_shock(c: _Ctx) -> None:
    W, H = c.W, c.H
    bg = linear_gradient((W, H), (14, 18, 30), (6, 7, 12), 135).convert("RGBA")
    bg.alpha_composite(radial_glow((W, H), (0.30, 0.45), 0.55, (40, 70, 130), 0.45))
    c.canvas.alpha_composite(bg)
    # grid
    grid = VectorLayer((W, H))
    for gx in range(0, 1280, 64):
        grid.line([(c.u(gx), 0), (c.u(gx), H)], fill=(255, 255, 255, 10), width=1)
    for gy in range(0, 720, 64):
        grid.line([(0, c.u(gy)), (W, c.u(gy))], fill=(255, 255, 255, 10), width=1)
    c.canvas.alpha_composite(grid.finish())

    if c.image:
        photo = c.background_photo(c.image, "city", "mono")
        photo.putalpha(110)
        c.canvas.alpha_composite(photo)

    # chart panel on right
    px0, py0, px1, py1 = 790, 150, 1224, 600
    panel = VectorLayer((W, H))
    panel.rounded_rect(
        (c.u(px0), c.u(py0), c.u(px1), c.u(py1)),
        c.u(18),
        fill=(20, 24, 36, 235),
        outline=(255, 255, 255, 28),
        width=c.u(2),
    )
    c.canvas.alpha_composite(panel.finish())
    vals = [0.92, 0.86, 0.88, 0.74, 0.70, 0.62, 0.55, 0.41, 0.33, 0.25]
    n = len(vals)
    bw = (px1 - px0 - 60) / n
    chart = VectorLayer((W, H))
    base_y = py1 - 50
    top_y = py0 + 70
    pts = []
    for i, v in enumerate(vals):
        x0 = px0 + 30 + i * bw + bw * 0.18
        x1 = px0 + 30 + (i + 1) * bw - bw * 0.18
        yv = base_y - v * (base_y - top_y)
        col = (70, 120, 200, 230) if i < n - 3 else (*c.accent, 240)
        chart.rounded_rect((c.u(x0), c.u(yv), c.u(x1), c.u(base_y)), c.u(4), fill=col)
        pts.append(((x0 + x1) / 2, yv))
    chart.line(
        [(c.u(px0 + 24), c.u(base_y)), (c.u(px1 - 24), c.u(base_y))],
        fill=(255, 255, 255, 60),
        width=c.u(2),
    )
    c.canvas.alpha_composite(chart.finish())
    spark = VectorLayer((W, H))
    spark.line([(c.u(x), c.u(y - 16)) for x, y in pts], fill=(255, 255, 255, 220), width=c.u(4))
    for x, y in pts[-1:]:
        r = c.u(9)
        spark.ellipse(
            (c.u(x) - r, c.u(y - 16) - r, c.u(x) + r, c.u(y - 16) + r),
            fill=(*c.accent, 255),
            outline=(255, 255, 255, 255),
            width=c.u(3),
        )
    c.canvas.alpha_composite(spark.finish())
    c.text(
        (px0 + 28, py0 + 22),
        "18-MONTH TREND",
        "inter",
        22,
        (170, 180, 200, 255),
        weight="Bold",
        tracking=0.16,
        record=False,
    )

    if c.badge:
        badge(
            c.canvas,
            (c.u(64), c.u(64)),
            c.badge,
            size=c.u(26),
            fill=(*c.accent, 255),
            text_fill=(255, 255, 255, 255),
            radius=c.u(6),
            tracking=0.16,
        )

    stat = c.title.upper()
    size = c.fit_lines([stat], "anton", 300, 680)
    box = c.text(
        (58, 340),
        stat,
        "anton",
        size,
        (255, 255, 255, 255),
        anchor="lm",
        shadow=18,
        shadow_offset=(0, 12),
        shadow_alpha=200,
    )
    # underline accent
    ul = VectorLayer((W, H))
    ul.rounded_rect(
        (box[0], box[3] - c.u(6), box[0] + (box[2] - box[0]) * 0.42, box[3] + c.u(8)),
        c.u(6),
        fill=(*c.accent, 255),
    )
    c.canvas.alpha_composite(ul.finish())
    if c.subtitle:
        sub = c.subtitle.upper()
        ssize = c.fit_lines([sub], "anton", 58, 690)
        y0 = box[3] / c.s + 34
        font = get_font("anton", ssize * c.s, sub)
        tw = text_width(sub, font) / c.s
        lab = VectorLayer((W, H))
        lab.rounded_rect(
            (c.u(60), c.u(y0), c.u(60 + tw + 40), c.u(y0 + ssize * 1.35)),
            c.u(8),
            fill=(*tuple(int(v * 0.72) for v in c.accent), 255),
        )
        c.canvas.alpha_composite(lab.finish())
        c.text(
            (80, y0 + ssize * 0.675),
            sub,
            "anton",
            ssize,
            (255, 255, 255, 255),
            anchor="lm",
            max_width=690,
        )


_RENDERERS = {
    "docu-verdict": _docu_verdict,
    "versus-split": _versus_split,
    "red-arrow-expose": _red_arrow_expose,
    "timeline-reveal": _timeline_reveal,
    "minimal-authority": _minimal_authority,
    "data-shock": _data_shock,
}


def render(
    preset: str = "docu-verdict",
    title: str | None = None,
    subtitle: str | None = None,
    badge: str | None = None,
    image: str | Path | Image.Image | None = None,
    image2: str | Path | Image.Image | None = None,
    size: str | tuple[int, int] = "720p",
    accent: str | tuple[int, int, int] | None = None,
    grade_name: str | None = None,
    grain_amount: float = 0.025,
) -> RenderResult:
    """Render a thumbnail. Returns a RenderResult with the image and text telemetry."""
    p = get_preset(preset)
    dims = parse_size(size)
    if grade_name is not None and grade_name not in GRADES:
        raise ValueError(f"unknown grade {grade_name!r}; choose from {', '.join(GRADES)}")
    title = p.demo_title if title is None else title
    subtitle = p.demo_subtitle if subtitle is None else subtitle
    badge = p.demo_badge if badge is None else badge
    acc = parse_color(accent) or p.accent
    c = _Ctx(dims, preset, title, subtitle, badge, acc, image, image2, grade_name or p.grade)
    _RENDERERS[preset](c)
    img = c.canvas.convert("RGB")
    if grain_amount > 0:
        img = grain(img, grain_amount)
    return RenderResult(
        image=with_sources(img, image, image2),
        preset=preset,
        title=title,
        subtitle=subtitle,
        badge=badge,
        text_boxes=c.boxes,
        text_mask=c.mask,
        headline_colors=c.colors,
        grade=c.grade_name,
    )


def save_image(
    img: Image.Image,
    path: str | Path,
    quality: int = 92,
    *,
    inputs: str | Path | Iterable[str | Path] = (),
) -> Path:
    """Save separately from known sources. Supply inputs after external Pillow edits."""
    final = Path(path)
    if isinstance(inputs, (str, Path)):
        inputs = (inputs,)
    sources = source_paths(img, *inputs)
    with staged_output(final, sources=sources) as path:
        # Bake in phone orientation and avoid exporting source camera details.
        prepared = ImageOps.exif_transpose(img)
        for key in ("exif", "Raw profile type exif", "xmp", "XML:com.adobe.xmp"):
            prepared.info.pop(key, None)
        if path.suffix.lower() in (".jpg", ".jpeg"):
            if "A" in prepared.getbands() or "transparency" in prepared.info:
                rgba = prepared.convert("RGBA")
                prepared = Image.new("RGB", rgba.size, "white")
                prepared.paste(rgba, mask=rgba.getchannel("A"))
            prepared.convert("RGB").save(path, quality=quality, subsampling=0, optimize=True)
        else:
            prepared.save(path)
        return final


__all__ = [
    "render",
    "RenderResult",
    "parse_size",
    "parse_color",
    "save_image",
    "SIZES",
    "PRESET_NAMES",
]
