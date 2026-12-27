# thumbcraft

**YouTube thumbnail compositor & CTR layout studio** — six high-CTR thumbnail archetypes, supersampled vector callouts (arrows, badges, diagonal splits, marker circles, stamps), automatic colour grading and rim lighting, a YouTube safe-zone & legibility analyzer, and a local dark-mode web studio (`thumbcraft studio`). Pure CPU Python (`numpy` + `pillow`), no external assets required.

![thumbcraft demo: preset carousel, safe-zone overlay and mobile preview](docs/demo.gif)

---

## Proof Sheet

![thumbcraft proof sheet: six presets with safe-zone and contrast telemetry](docs/proof-sheet.png)

---

## Features

- **6 high-CTR archetypes**

  | Preset | Look | Best for |
  | --- | --- | --- |
  | `docu-verdict` | Deep slate / crimson documentary split, bold condensed headline, gold badge, vignette | Documentaries, investigations, case files |
  | `versus-split` | Diagonal VS split, dual rim-lit subjects, lightning energy seam, bold labels | Comparisons, debates, challenges |
  | `red-arrow-expose` | Zoom callout inset, curved outlined red arrow, hand-drawn marker circle, rubber stamp | Exposés, hidden details, "look here" |
  | `timeline-reveal` | Before/after era split, year badges, sepia → teal-orange grade | History, "then vs now" |
  | `minimal-authority` | Dark studio framing, giant two-word hook, gold accent, subtle rim glow | Essays, authority / mindset content |
  | `data-shock` | Big-number hero stat, bar chart + sparkline accent, contrasting sub-label | Data stories, finance, science |

- **Compositing & polish**
  - Native 1280×720 and 1920×1080 rendering; shapes drawn at 3× supersampling for clean vector edges
  - Subject rim lighting, drop shadows, outer glow; colour grades `teal-orange`, `archival-sepia`, `mono`, `vibrant-pop`
  - Built-in synthetic demo subjects (rim-lit profile cut-outs) and scenes (city skyline, archive paper, studio, map), so everything works out of the box; your own PNG/JPG photos and transparent cut-outs are accepted too
- **YouTube safe-zone & legibility analyzer**
  - Bottom-right duration-badge occlusion and bottom progress-bar strip
  - Mobile-scale legibility at 168×94 px
  - WCAG 2.x contrast ratio of each text element against its local background
  - Word-count discipline (2–5 words recommended) and edge-clipping check
- **Local web studio** on the standard-library `http.server`

---

## Installation

```bash
pip install git+https://github.com/proofgauge/thumbcraft
# or from a clone, with dev tools:
pip install -e ".[dev]"
```

Display fonts (Anton, Bebas Neue, Oswald, Inter, Playfair Display — SIL Open Font License) are bundled, so output is identical on every machine.

---

## Quick Start

```bash
# Render the default documentary preset with demo copy and synthetic subject
thumbcraft render -o thumbnail.png

# Your own copy and photo
thumbcraft render -p timeline-reveal -t "100 YEARS|APART" -b "1924/2024" -i old.jpg --image2 new.jpg -o thumb.jpg

# 1080p with the safe-zone overlay drawn on top
thumbcraft render -p versus-split --size 1080p --safe-zones -o vs.png

# Legibility report
thumbcraft analyze -p red-arrow-expose
thumbcraft analyze -p docu-verdict -t "one two three four five six seven eight" --json

# 6-preset proof sheet
thumbcraft sheet -o proof-sheet.png

# Local web studio
thumbcraft studio --open
```

Use `|` or `\n` in `--title` to force a line break.

---

## CLI Reference

| Command | Purpose | Key options |
| --- | --- | --- |
| `thumbcraft render` | Render one thumbnail (PNG/JPG) | `-p/--preset`, `-t/--title`, `-s/--subtitle`, `-b/--badge`, `-i/--image`, `--image2`, `--size 720p\|1080p\|WxH`, `--accent #RRGGBB`, `--grade`, `--safe-zones`, `--json` |
| `thumbcraft analyze` | Contrast, timestamp occlusion, mobile readability, word count | same copy/image options, `--json` |
| `thumbcraft sheet` | 3×2 proof sheet with telemetry footer | `-o`, `--size` |
| `thumbcraft studio` | Dark-mode web UI | `--host`, `--port`, `--open` |
| `thumbcraft presets` | List presets | |
| `thumbcraft demo` | Write all six demo thumbnails + proof sheet | `-o DIR` |

---

## Python API

```python
from thumbcraft import analyze, render, safe_zone_overlay, save_image

result = render(
    "docu-verdict", title="THE VERDICT\nTHEY BURIED", badge="Case File 07", size="1080p"
)
report = analyze(result)
print(report.to_text())

save_image(result.image, "thumbnail.png")
save_image(safe_zone_overlay(result.image, report), "thumbnail-safezones.png")
```

---

## thumbcraft studio

```bash
thumbcraft studio --port 8765 --open
```

The studio shows a live preview with preset switching, headline / subtitle / badge fields (`|` inserts a line break), accent colour and grade pickers, 720p/1080p output, optional image upload, a safe-zone toggle, the 168×94 mobile preview, live contrast / timestamp / mobile / score metrics, and one-click PNG download. It binds to `127.0.0.1` by default.

Wait for **Preview ready** before saving. The download uses the same composition
as the on-screen preview, with the safe-zone guides removed. It needs no second
render or network request. Changing a field or choosing another file disables
the previous download immediately. If a render fails, correct the input or
press **Retry**. **Reset copy** also clears the uploaded subject image.

The local render API returns both `image` (the marked preview) and `clean`
(the original PNG) when `safe_zones` is true. Without guides, use `image`
directly. The Studio request size limit is 25 MiB including the base64 image
and JSON. Run `python -m pytest -q tests/test_studio_exports.py` to check
the two images and error responses.

---

## License

Code: MIT License — Copyright (c) 2026 proofgauge.
The bundled fonts use the [SIL Open Font License 1.1](src/thumbcraft/fonts/OFL.txt). See the [notices for all five fonts](src/thumbcraft/fonts/NOTICE.txt).

## Replacing an existing export

For thumbnail images, choose a regular file in a writable directory with enough room for a new copy. The exporter prepares the replacement beside the destination. It only replaces the previous file after a successful write and a nonempty result. Symlinks and directory destinations are rejected for these file outputs. A nonempty file can still contain invalid media.

The filename extension still selects the image format. A failed JPEG conversion or PNG save leaves the previous thumbnail in place.

Covered entry points include `save_image`. Run `python -m pytest -q tests/test_output_commit.py` to exercise interrupted and successful writes.

### Protecting input photographs

Choose an output separate from both `--image` and `--image2`. The CLI checks the
default `thumbnail.png` too. Reusing either input, including through a hard link
or another spelling of the same path, returns exit code 2. An existing regular
file unrelated to the inputs can still be replaced.

```sh
thumbcraft render -p versus-split -i left.png --image2 right.jpg -o comparison.png
python -m pytest -q tests/test_input_protection.py tests/test_output_commit.py
```

`save_image` checks files opened by Pillow with a filename and remembers the
sources of `render(...).image`, `safe_zone_overlay` and `mobile_preview` in memory.
The exported image contains no source-path metadata added by this check.
External edits such as cropping can discard the source information. Supply the
original paths explicitly after those edits or when using unnamed streams.

```python
from thumbcraft import render, save_image

result = render("versus-split", image="left.png", image2="right.jpg")
detail = result.image.crop((0, 0, 640, 360))
save_image(detail, "detail.png", inputs=("left.png", "right.jpg"))
```

Pillow's own `Image.save` bypasses these checks. Proof sheets and demo GIFs also
use staged writes. The demo command checks all targets before starting, then
publishes one file at a time. If a later file fails, earlier files may already
have changed. Avoid editing or moving inputs and outputs during a render.

## Phone photos and transparent subjects

The Studio, filesystem and Pillow input paths apply EXIF orientation before
cropping. `save_image` drops source EXIF and XMP fields from the prepared copy.
Review the final image for visible personal information before publication.
JPEG uses a white background under transparent pixels. Use PNG for a cut-out
that needs to retain transparency.

### Small screens

The Studio adapts its controls and preview to narrow windows. Resizing the page leaves the export dimensions unchanged.

To check the layout locally, start `thumbcraft studio` on the loopback address.
With Node.js, Playwright and Chromium installed, run the command below in a
second terminal. Set `STUDIO_URL` to the local URL printed by Studio.
The test checks eight widths from 320 to 1280 pixels, saves the exact PNG,
then exercises failed requests, retry and edits during rendering.
Playwright is only needed for this test.

```sh
node tests/check-studio.cjs "$STUDIO_URL"
```

The layout check defaults to Chromium. To check the same page in another
installed Playwright browser, set `STUDIO_BROWSER` to `firefox` or `webkit`.
The test waits for each viewport resize before measuring the page.

### Comparing render and analysis results

The thumbnail renderer restricts supersampled downsampling to the bounds of
each shape plus the Lanczos filter margin. It keeps the same sampling grid
for narrow seams, shadows and strokes near an edge. Mask dilation and erosion
use horizontal and vertical passes. Demo frames share each preset's analysis
only while building that demo.

Run `python -m pytest -q tests/test_exact_fast_paths.py` to compare the
results with full-image resizing and direct Pillow filters. The comparisons
use the same installed versions and fonts. Results can differ across font
installations and rendering libraries.
