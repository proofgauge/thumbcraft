"""YouTube safe-zone and legibility analyzer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ._output import with_sources
from .effects import _mask_extrema
from .fonts import draw_text, get_font
from .render import RenderResult

# Bottom-right duration pill on YouTube thumbnails, as fractions of width/height.
TIMESTAMP_ZONE = (0.845, 0.855, 0.988, 0.972)
# Progress / hover bar strip along the bottom edge.
PROGRESS_ZONE = (0.0, 0.975, 1.0, 1.0)
MOBILE_SIZE = (168, 94)


def _lin(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def relative_luminance(rgb: np.ndarray) -> np.ndarray:
    rgb = np.asarray(rgb, np.float64) / 255.0
    lin = _lin(rgb)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def contrast_ratio(l1: float, l2: float) -> float:
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _zone_px(zone, size) -> tuple[int, int, int, int]:
    w, h = size
    return (int(zone[0] * w), int(zone[1] * h), int(round(zone[2] * w)), int(round(zone[3] * h)))


def _background_without_text(result: RenderResult) -> Image.Image:
    """Estimate the background behind text by blurring a text-inpainted image."""
    img = result.image.convert("RGB")
    if result.text_mask is None:
        return img
    mask = result.text_mask.point(lambda v: 255 if v > 40 else 0)
    mask = _mask_extrema(mask, 9)
    blurred = img.filter(ImageFilter.GaussianBlur(18))
    if mask.mode == "L":
        # This thresholded 8-bit mask contains only 0 and 255.
        filled = Image.composite(blurred, img, mask)
    else:
        # Preserve the numeric interpretation of caller-supplied masks.
        m = np.asarray(mask, np.float32)[..., None] / 255.0
        values = np.asarray(img, np.float32) * (1 - m) + np.asarray(blurred, np.float32) * m
        filled = Image.fromarray(values.astype(np.uint8))
    return filled.filter(ImageFilter.GaussianBlur(6))


@dataclass
class AnalysisReport:
    preset: str
    size: tuple[int, int]
    headline_contrast: float
    contrast_grade: str
    per_element_contrast: list[dict] = field(default_factory=list)
    timestamp_occlusion: float = 0.0
    timestamp_status: str = "clear"
    progress_bar_occlusion: float = 0.0
    mobile_readability: float = 0.0
    mobile_status: str = ""
    word_count: int = 0
    word_count_status: str = ""
    title_edge_clipped: bool = False
    score: float = 0.0
    verdict: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["size"] = list(self.size)
        return d

    def to_text(self) -> str:
        lines = [
            f"thumbcraft analyze · preset={self.preset} · {self.size[0]}x{self.size[1]}",
            f"  headline contrast   {self.headline_contrast:5.2f}:1  [{self.contrast_grade}]",
        ]
        for e in self.per_element_contrast:
            lines.append(f"    - {e['color']}  {e['ratio']:5.2f}:1")
        lines += [
            f"  timestamp zone      {self.timestamp_occlusion * 100:5.1f}% text overlap  [{self.timestamp_status}]",
            f"  bottom progress bar {self.progress_bar_occlusion * 100:5.1f}% text overlap",
            f"  mobile 168x94       {self.mobile_readability:5.1f}/100  [{self.mobile_status}]",
            f"  word count          {self.word_count}  [{self.word_count_status}]",
            f"  overall score       {self.score:5.1f}/100  → {self.verdict}",
        ]
        for n in self.notes:
            lines.append(f"  note: {n}")
        return "\n".join(lines)


def _grade_contrast(r: float) -> str:
    if r >= 7:
        return "AAA"
    if r >= 4.5:
        return "AA"
    if r >= 3:
        return "AA-large"
    return "fail"


def analyze(result: RenderResult) -> AnalysisReport:
    img = result.image.convert("RGB")
    W, H = img.size
    bg = _background_without_text(result)
    bg_l = relative_luminance(np.asarray(bg))
    mask = (
        np.asarray(result.text_mask) if result.text_mask is not None else np.zeros((H, W), np.uint8)
    )

    per = []
    ratios = []
    for box, col in zip(result.text_boxes, result.headline_colors, strict=False):
        x0, y0, x1, y1 = (int(max(0, v)) for v in box)
        x1, y1 = min(W, x1), min(H, y1)
        if x1 <= x0 or y1 <= y0:
            continue
        sub_m = mask[y0:y1, x0:x1] > 128
        # ring around the box for background estimate
        pad = max(4, int(H * 0.02))
        rx0, ry0 = max(0, x0 - pad), max(0, y0 - pad)
        rx1, ry1 = min(W, x1 + pad), min(H, y1 + pad)
        # Prefer the immediate background: un-inked pixels inside the element box
        # (captures badge / label fills), fall back to the surrounding ring.
        inner_m = mask[y0:y1, x0:x1] > 40
        inner = bg_l[y0:y1, x0:x1]
        if (~inner_m).sum() >= 0.15 * inner_m.size:
            bg_lum = float(np.median(inner[~inner_m]))
        else:
            ring_bg = bg_l[ry0:ry1, rx0:rx1]
            ring_m = mask[ry0:ry1, rx0:rx1] > 40
            bgvals = ring_bg[~ring_m] if (~ring_m).any() else ring_bg.ravel()
            bg_lum = float(np.median(bgvals))
        fg_lum = float(relative_luminance(np.array(col, np.float64)))
        ratio = contrast_ratio(fg_lum, bg_lum)
        # local worst-case: 10th percentile contrast against background under glyphs
        if sub_m.any():
            under = bg_l[y0:y1, x0:x1]
            local = np.array(
                [contrast_ratio(fg_lum, float(v)) for v in np.percentile(under, [10, 90])]
            )
            ratio = float(min(ratio, local.max()))
        ratios.append(ratio)
        per.append({"color": "#{:02x}{:02x}{:02x}".format(*tuple(col)), "ratio": round(ratio, 2)})
    headline = float(min(ratios)) if ratios else 0.0

    text_px = mask > 64
    total_text = int(text_px.sum())
    tz = _zone_px(TIMESTAMP_ZONE, (W, H))
    pz = _zone_px(PROGRESS_ZONE, (W, H))
    ts_hits = int(text_px[tz[1] : tz[3], tz[0] : tz[2]].sum())
    pb_hits = int(text_px[pz[1] : pz[3], pz[0] : pz[2]].sum())
    ts_occ = ts_hits / total_text if total_text else 0.0
    pb_occ = pb_hits / total_text if total_text else 0.0
    if ts_hits == 0:
        ts_status = "clear"
    elif ts_occ < 0.02:
        ts_status = "minor"
    else:
        ts_status = "occluded"

    # mobile readability: downscale, measure local contrast of text vs surround at mobile size
    small = img.resize(MOBILE_SIZE, Image.Resampling.LANCZOS)
    small_mask = Image.fromarray(mask).resize(MOBILE_SIZE, Image.Resampling.LANCZOS)
    sm = np.asarray(small_mask, np.float32) / 255.0
    sl = relative_luminance(np.asarray(small))
    dil = (
        np.asarray(
            _mask_extrema(Image.fromarray(mask), 15).resize(MOBILE_SIZE, Image.Resampling.LANCZOS),
            np.float32,
        )
        / 255.0
    )
    core = sm > 0.55
    surround = (dil > 0.2) & (sm < 0.15)
    if core.any() and surround.any():
        c_l = float(np.median(sl[core]))
        s_l = float(np.median(sl[surround]))
        mob_contrast = contrast_ratio(c_l, s_l)
    else:
        mob_contrast = 1.0
    # text height at mobile scale: median glyph height estimate via boxes
    heights = [(b[3] - b[1]) * MOBILE_SIZE[1] / H for b in result.text_boxes]
    min_h = min(heights) if heights else 0
    size_factor = float(np.clip(min_h / 11.0, 0, 1))
    contrast_factor = float(np.clip((mob_contrast - 1.5) / (7 - 1.5), 0, 1))
    mobile = round(100 * (0.65 * contrast_factor + 0.35 * size_factor), 1)
    mobile_status = "excellent" if mobile >= 80 else "good" if mobile >= 60 else "weak"

    words = len([w for w in result.title.replace("\\n", " ").replace("\n", " ").split() if w])
    if words <= 5:
        wc_status = "good"
    elif words <= 7:
        wc_status = "wordy"
    else:
        wc_status = "too long"

    clipped = any(b[0] < 2 or b[1] < 2 or b[2] > W - 2 or b[3] > H - 2 for b in result.text_boxes)

    notes = []
    score = 100.0
    if headline < 3:
        score -= 35
        notes.append("headline contrast below 3:1; use a darker panel, stroke or lighter text")
    elif headline < 4.5:
        score -= 15
        notes.append("headline contrast below WCAG AA 4.5:1")
    if ts_status == "occluded":
        score -= 25
        notes.append("text sits under the bottom-right duration badge")
    elif ts_status == "minor":
        score -= 8
    if pb_hits:
        score -= 6
        notes.append("text touches the bottom progress-bar strip")
    if mobile < 60:
        score -= 15
        notes.append("headline may be hard to read at mobile thumbnail size")
    if wc_status == "wordy":
        score -= 6
        notes.append("headline has more than 5 words; thumbnails read best with 2-5")
    elif wc_status == "too long":
        score -= 14
        notes.append("headline has more than 7 words; shorten it")
    if clipped:
        score -= 20
        notes.append("text touches the canvas edge")
    score = max(0.0, round(score, 1))
    verdict = (
        "ready to publish"
        if score >= 85
        else "needs minor fixes"
        if score >= 65
        else "rework layout"
    )
    return AnalysisReport(
        preset=result.preset,
        size=(W, H),
        headline_contrast=round(headline, 2),
        contrast_grade=_grade_contrast(headline),
        per_element_contrast=per,
        timestamp_occlusion=round(ts_occ, 4),
        timestamp_status=ts_status,
        progress_bar_occlusion=round(pb_occ, 4),
        mobile_readability=mobile,
        mobile_status=mobile_status,
        word_count=words,
        word_count_status=wc_status,
        title_edge_clipped=clipped,
        score=score,
        verdict=verdict,
        notes=notes,
    )


def safe_zone_overlay(img: Image.Image, report: AnalysisReport | None = None) -> Image.Image:
    """Return a copy with the duration badge, progress strip and action-bar guides drawn."""
    out = img.convert("RGBA")
    W, H = out.size
    s = W / 1280
    lay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    tz = _zone_px(TIMESTAMP_ZONE, (W, H))
    bad = report is not None and report.timestamp_status != "clear"
    col = (255, 64, 64) if bad else (64, 220, 140)
    # simulated duration pill
    pill = (tz[0] + 30 * s, tz[1] + 22 * s, tz[2] - 8 * s, tz[3] - 8 * s)
    d.rounded_rectangle(pill, radius=6 * s, fill=(0, 0, 0, 210))
    f = get_font("inter", 26 * s, "12:34", "SemiBold")
    draw_text(
        d,
        ((pill[0] + pill[2]) / 2, (pill[1] + pill[3]) / 2),
        "12:34",
        f,
        (255, 255, 255, 255),
        anchor="mm",
    )
    # dashed zone border
    dash = 14 * s
    x0, y0, x1, y1 = tz
    x = x0
    while x < x1:
        d.line([(x, y0), (min(x + dash * 0.6, x1), y0)], fill=(*col, 255), width=max(2, int(3 * s)))
        d.line([(x, y1), (min(x + dash * 0.6, x1), y1)], fill=(*col, 255), width=max(2, int(3 * s)))
        x += dash
    y = y0
    while y < y1:
        d.line([(x0, y), (x0, min(y + dash * 0.6, y1))], fill=(*col, 255), width=max(2, int(3 * s)))
        d.line([(x1, y), (x1, min(y + dash * 0.6, y1))], fill=(*col, 255), width=max(2, int(3 * s)))
        y += dash
    lf = get_font("inter", 18 * s, "", "Bold")
    draw_text(
        d, (x1, y0 - 8 * s), "DURATION BADGE ZONE", lf, (*col, 255), anchor="rb", tracking=1.5 * s
    )
    # progress strip
    pz = _zone_px(PROGRESS_ZONE, (W, H))
    d.rectangle(pz, fill=(255, 60, 60, 120))
    # title-safe margin
    m = 0.035
    d.rectangle(
        [W * m, H * m, W * (1 - m), H * (1 - m)],
        outline=(255, 255, 255, 70),
        width=max(1, int(2 * s)),
    )
    out.alpha_composite(lay)
    return with_sources(out.convert("RGB"), img)


def mobile_preview(img: Image.Image, scale: int = 1) -> Image.Image:
    small = img.convert("RGB").resize(MOBILE_SIZE, Image.Resampling.LANCZOS)
    if scale > 1:
        small = small.resize(
            (MOBILE_SIZE[0] * scale, MOBILE_SIZE[1] * scale), Image.Resampling.NEAREST
        )
    return with_sources(small, img)
