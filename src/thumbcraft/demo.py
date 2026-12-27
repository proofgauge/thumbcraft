"""Animated demo GIF: preset showcase, safe-zone overlay and mobile preview."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from ._output import check_output, staged_output
from .analyze import analyze, mobile_preview, safe_zone_overlay
from .fonts import draw_text, get_font
from .presets import PRESET_NAMES, get_preset
from .render import render

W, H = 960, 612
BG = (11, 13, 18)
TEXT = (232, 236, 244)
MUTED = (140, 150, 168)
GOLD = (232, 184, 74)
GREEN = (74, 214, 146)


def _frame_base(title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    fr = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(fr)
    draw_text(d, (28, 16), "THUMBCRAFT", get_font("anton", 30), TEXT, tracking=1.5)
    draw_text(d, (190, 24), "studio", get_font("inter", 16, "", "Bold"), GOLD)
    draw_text(d, (W - 28, 26), title, get_font("inter", 17, "", "Bold"), TEXT, anchor="ra")
    draw_text(d, (28, 52), subtitle, get_font("inter", 14, "", "Medium"), MUTED)
    return fr, d


def _dots(d: ImageDraw.ImageDraw, active: int, y: int) -> None:
    n = len(PRESET_NAMES)
    x = W / 2 - (n - 1) * 11
    for i in range(n):
        col = GOLD if i == active else (60, 66, 82)
        d.ellipse([x + i * 22 - 5, y - 5, x + i * 22 + 5, y + 5], fill=col)


def build_demo_frames() -> tuple[list[Image.Image], list[int]]:
    frames: list[Image.Image] = []
    durations: list[int] = []
    renders = {name: render(name, grain_amount=0.0) for name in PRESET_NAMES}
    reports = {name: analyze(result) for name, result in renders.items()}
    tw, th = 880, 495

    # 1. preset carousel with crossfades
    for i, name in enumerate(PRESET_NAMES):
        p = get_preset(name)
        rep = reports[name]
        fr, d = _frame_base(f"0{i + 1} / 06  ·  {p.label}", f"preset: {name}")
        fr.paste(renders[name].image.resize((tw, th), Image.Resampling.LANCZOS), (40, 76))
        d.rectangle([40, 76, 40 + tw - 1, 76 + th - 1], outline=(38, 43, 56), width=2)
        _dots(d, i, 586 - 8)
        chip = f"{rep.headline_contrast:.1f}:1  ·  timestamp {rep.timestamp_status}  ·  mobile {rep.mobile_readability:.0f}"
        f_chip = get_font("inter", 14, "", "Bold")
        cw = f_chip.getlength(chip) + 22
        d.rounded_rectangle([40 + tw - cw - 12, 88, 40 + tw - 12, 116], radius=6, fill=(8, 10, 14))
        draw_text(d, (40 + tw - cw / 2 - 12, 102), chip, f_chip, GREEN, anchor="mm")
        if frames:
            prev = frames[-1]
            for k in (1, 2):
                frames.append(Image.blend(prev, fr, k / 3))
                durations.append(70)
        frames.append(fr)
        durations.append(1300)

    # 2. safe-zone overlay sweep
    base = renders["docu-verdict"]
    rep = reports["docu-verdict"]
    ov = safe_zone_overlay(base.image, rep)
    for k in range(4):
        fr, d = _frame_base("SAFE ZONES", "duration badge zone · progress bar · title-safe margin")
        a = k / 3
        img = Image.blend(base.image, ov, a).resize((tw, th), Image.Resampling.LANCZOS)
        fr.paste(img, (40, 76))
        d.rectangle([40, 76, 40 + tw - 1, 76 + th - 1], outline=(38, 43, 56), width=2)
        frames.append(fr)
        durations.append(180 if k < 3 else 1700)

    # 3. mobile preview grid: 2x enlargements of the 168x94 feed size
    fr, d = _frame_base("MOBILE PREVIEW", "each thumbnail at 2x the 168x94 mobile feed size")
    f_lab = get_font("inter", 14, "", "SemiBold")
    bw, bh = 280, 157
    for j, name in enumerate(PRESET_NAMES):
        rep = reports[name]
        big = mobile_preview(renders[name].image).resize((bw, bh), Image.Resampling.LANCZOS)
        x = 40 + (j % 3) * (bw + 20)
        y = 86 + (j // 3) * (bh + 62)
        fr.paste(big, (x, y))
        d.rectangle([x, y, x + bw - 1, y + bh - 1], outline=(38, 43, 56))
        draw_text(d, (x, y + bh + 8), name, f_lab, TEXT)
        chip = f"mobile {rep.mobile_readability:.0f}/100"
        draw_text(d, (x + bw, y + bh + 8), chip, f_lab, GREEN, anchor="ra")
    frames.append(fr)
    durations.append(2400)
    return frames, durations


def write_demo_gif(path: str | Path) -> Path:
    path = Path(path)
    check_output(path)
    frames, durations = build_demo_frames()
    # shared palette keeps the file small and avoids colour flicker between frames
    strip = Image.new("RGB", (W, H * 3))
    picks = [frames[0], frames[len(frames) // 2], frames[-1]]
    for i, f in enumerate(picks):
        strip.paste(f, (0, i * H))
    base_pal = strip.quantize(colors=160, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = [f.quantize(palette=base_pal, dither=Image.Dither.NONE) for f in frames]
    with staged_output(path) as staged:
        pal[0].save(
            staged,
            save_all=True,
            append_images=pal[1:],
            duration=durations,
            loop=0,
            optimize=False,
            disposal=1,
        )
    return path
