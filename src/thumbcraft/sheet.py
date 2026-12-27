"""Proof sheet: 3x2 showcase of all presets with safe-zone / contrast telemetry."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from ._output import staged_output
from .analyze import AnalysisReport, analyze, mobile_preview, safe_zone_overlay
from .fonts import draw_text, get_font
from .presets import PRESET_NAMES, get_preset
from .render import render

BG = (11, 13, 18)
CARD = (20, 23, 31)
LINE = (38, 43, 56)
TEXT = (232, 236, 244)
MUTED = (140, 150, 168)
GOLD = (232, 184, 74)
GREEN = (74, 214, 146)
CYAN = (88, 196, 232)


def _status_color(ok: bool, warn: bool = False):
    if ok:
        return GREEN
    return GOLD if warn else (240, 92, 92)


def build_proof_sheet(size: str = "720p") -> Image.Image:
    cols, rows = 3, 2
    tw, th = 600, 338
    gap = 28
    margin = 40
    header_h = 132
    footer_h = 380
    W = margin * 2 + cols * tw + (cols - 1) * gap
    H = header_h + rows * (th + 64) + (rows - 1) * gap + footer_h
    sheet = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(sheet)

    # header
    f_title = get_font("anton", 54, "THUMBCRAFT")
    draw_text(d, (margin, 34), "THUMBCRAFT", f_title, TEXT, tracking=2)
    tw_logo = f_title.getlength("THUMBCRAFT")
    f_ver = get_font("inter", 20, "", "Bold")
    draw_text(d, (margin + tw_logo + 18, 80), "v1.0.0", f_ver, GOLD, anchor="ls")
    f_sub = get_font("inter", 21, "", "Medium")
    draw_text(
        d,
        (margin, 98),
        "YouTube Thumbnail Compositor  ·  6 High-CTR Archetypes  ·  Safe-Zone & Legibility Telemetry",
        f_sub,
        MUTED,
    )
    d.line([(margin, header_h - 8), (W - margin, header_h - 8)], fill=LINE, width=2)

    reports: list[AnalysisReport] = []
    renders = []
    for i, name in enumerate(PRESET_NAMES):
        res = render(name, size=size)
        rep = analyze(res)
        reports.append(rep)
        renders.append(res)
        cx = margin + (i % cols) * (tw + gap)
        cy = header_h + (i // cols) * (th + 64 + gap)
        thumb = res.image.resize((tw, th), Image.Resampling.LANCZOS)
        d.rounded_rectangle(
            [cx - 2, cy - 2, cx + tw + 2, cy + th + 2], radius=6, outline=LINE, width=2
        )
        sheet.paste(thumb, (cx, cy))
        # caption row
        p = get_preset(name)
        fy = cy + th + 14
        f_idx = get_font("bebas", 30)
        draw_text(d, (cx, fy + 2), f"0{i + 1}", f_idx, GOLD)
        f_name = get_font("inter", 22, "", "Bold")
        draw_text(d, (cx + 40, fy + 4), p.label, f_name, TEXT)
        # telemetry chips on the right
        chips = [
            (
                f"{rep.headline_contrast:.1f}:1",
                _status_color(rep.headline_contrast >= 4.5, rep.headline_contrast >= 3),
            ),
            (
                "TS OK" if rep.timestamp_status == "clear" else "TS !",
                _status_color(rep.timestamp_status == "clear"),
            ),
            (
                f"M {rep.mobile_readability:.0f}",
                _status_color(rep.mobile_readability >= 60, rep.mobile_readability >= 45),
            ),
        ]
        f_chip = get_font("inter", 16, "", "Bold")
        rx = cx + tw
        for label, col in reversed(chips):
            cw = f_chip.getlength(label) + 18
            d.rounded_rectangle([rx - cw, fy + 4, rx, fy + 30], radius=6, fill=CARD, outline=LINE)
            draw_text(d, (rx - cw / 2, fy + 17), label, f_chip, col, anchor="mm")
            rx -= cw + 8

    # footer telemetry
    fy0 = header_h + rows * (th + 64) + (rows - 1) * gap + 8
    d.line([(margin, fy0), (W - margin, fy0)], fill=LINE, width=2)
    fy0 += 22
    f_h = get_font("inter", 20, "", "Bold")
    draw_text(d, (margin, fy0), "SAFE-ZONE & LEGIBILITY TELEMETRY", f_h, TEXT, tracking=1.5)

    # table
    tx = margin
    ty = fy0 + 40
    cols_x = [tx, tx + 250, tx + 390, tx + 520, tx + 640, tx + 760]
    headers = ["PRESET", "CONTRAST", "WCAG", "TIMESTAMP", "MOBILE", "WORDS"]
    f_th = get_font("inter", 14, "", "Bold")
    f_td = get_font("inter", 17, "", "SemiBold")
    f_tdm = get_font("inter", 17, "", "Medium")
    for hx, htxt in zip(cols_x, headers, strict=True):
        draw_text(d, (hx, ty), htxt, f_th, MUTED, tracking=1.2)
    ty += 26
    for name, rep in zip(PRESET_NAMES, reports, strict=True):
        draw_text(d, (cols_x[0], ty), name, f_td, TEXT)
        draw_text(d, (cols_x[1], ty), f"{rep.headline_contrast:.2f}:1", f_tdm, TEXT)
        draw_text(
            d,
            (cols_x[2], ty),
            rep.contrast_grade,
            f_td,
            _status_color(rep.headline_contrast >= 4.5, rep.headline_contrast >= 3),
        )
        draw_text(
            d,
            (cols_x[3], ty),
            "clear" if rep.timestamp_status == "clear" else rep.timestamp_status,
            f_td,
            _status_color(rep.timestamp_status == "clear", rep.timestamp_status == "minor"),
        )
        draw_text(d, (cols_x[4], ty), f"{rep.mobile_readability:.0f}/100", f_tdm, TEXT)
        draw_text(d, (cols_x[5], ty), f"{rep.word_count} · {rep.word_count_status}", f_tdm, TEXT)
        ty += 30

    # right side: safe-zone overlay + mobile previews
    rx0 = tx + 900
    demo = renders[0]
    ov = safe_zone_overlay(demo.image, reports[0]).resize((400, 225), Image.Resampling.LANCZOS)
    sheet.paste(ov, (rx0, fy0 + 40))
    d.rectangle([rx0, fy0 + 40, rx0 + 399, fy0 + 264], outline=LINE, width=2)
    draw_text(d, (rx0, fy0 + 2), "SAFE-ZONE OVERLAY · DOCU-VERDICT", f_th, MUTED, tracking=1.2)
    # overlay legend
    ly = fy0 + 276
    f_lg = get_font("inter", 14, "", "SemiBold")
    d.rounded_rectangle([rx0, ly, rx0 + 34, ly + 16], radius=3, fill=(0, 0, 0), outline=GREEN)
    draw_text(d, (rx0 + 42, ly + 8), "duration badge zone (keep clear)", f_lg, MUTED, anchor="lm")
    d.rectangle([rx0 + 262, ly + 4, rx0 + 296, ly + 12], fill=(255, 60, 60))
    draw_text(d, (rx0 + 304, ly + 8), "progress bar", f_lg, MUTED, anchor="lm")

    mx = rx0 + 424
    draw_text(d, (mx, fy0 + 2), "MOBILE 168×94 PREVIEW", f_th, MUTED, tracking=1.2)
    for j, res in enumerate(renders):
        mp = mobile_preview(res.image)
        px = mx + (j % 2) * (168 + 12)
        py = fy0 + 40 + (j // 2) * (94 + 10)
        sheet.paste(mp, (px, py))
        d.rectangle([px, py, px + 167, py + 93], outline=LINE, width=1)

    f_foot = get_font("inter", 15, "", "Medium")
    draw_text(
        d,
        (margin, H - 26),
        "Contrast = WCAG 2.x ratio of headline vs. local background  ·  TS = bottom-right duration badge zone  ·  M = 168×94 mobile legibility",
        f_foot,
        MUTED,
    )
    return sheet


def write_proof_sheet(path: str | Path, size: str = "720p") -> Path:
    path = Path(path)
    with staged_output(path) as staged:
        build_proof_sheet(size).save(staged)
    return path
