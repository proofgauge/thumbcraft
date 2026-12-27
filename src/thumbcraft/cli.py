"""thumbcraft command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from ._output import check_output, source_paths
from .analyze import analyze, safe_zone_overlay
from .effects import GRADES
from .presets import PRESET_NAMES
from .render import parse_color, render, save_image
from .sheet import write_proof_sheet


def _add_render_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("-p", "--preset", default="docu-verdict", choices=PRESET_NAMES)
    p.add_argument(
        "-t", "--title", help="headline text; use '|', '\\n' or a newline for manual line breaks"
    )
    p.add_argument("-s", "--subtitle", help="subtitle / secondary label")
    p.add_argument("-b", "--badge", help="badge text (timeline-reveal: 'LEFT/RIGHT' years)")
    p.add_argument("-i", "--image", type=Path, help="subject or background image (PNG/JPG)")
    p.add_argument(
        "--image2", type=Path, help="second image (versus-split right side, timeline right)"
    )
    p.add_argument("--size", default="720p", help="720p, 1080p or WxH (16:9)")
    p.add_argument("--accent", help="accent colour, e.g. #E2B654")
    p.add_argument("--grade", choices=GRADES, help="colour grade override")


def _render_from_args(a: argparse.Namespace):
    for img in (a.image, a.image2):
        if img is not None and not img.is_file():
            raise FileNotFoundError(f"image not found: {img}")
    return render(
        preset=a.preset,
        title=a.title,
        subtitle=a.subtitle,
        badge=a.badge,
        image=a.image,
        image2=a.image2,
        size=a.size,
        accent=a.accent,
        grade_name=a.grade,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thumbcraft",
        description="YouTube thumbnail compositor and CTR layout studio.",
    )
    parser.add_argument("--version", action="version", version=f"thumbcraft {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("render", help="render a thumbnail")
    _add_render_args(r)
    r.add_argument(
        "-o", "--output", type=Path, default=Path("thumbnail.png"), help="PNG or JPG output"
    )
    r.add_argument(
        "--safe-zones", action="store_true", help="draw the duration-badge safe zone overlay"
    )
    r.add_argument("--quality", type=int, default=92, help="JPEG quality")
    r.add_argument("--json", action="store_true", help="print analysis JSON")

    an = sub.add_parser("analyze", help="analyze a preset render or an existing image")
    _add_render_args(an)
    an.add_argument("--json", action="store_true", help="output JSON")

    sh = sub.add_parser("sheet", help="generate the 6-preset proof sheet")
    sh.add_argument("-o", "--output", type=Path, default=Path("proof-sheet.png"))
    sh.add_argument("--size", default="720p")

    st = sub.add_parser("studio", help="launch the local dark-mode web studio")
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--open", action="store_true", help="open the studio in a browser")

    sub.add_parser("presets", help="list presets")
    dm = sub.add_parser("demo", help="write demo thumbnails for every preset")
    dm.add_argument("-o", "--output", type=Path, default=Path("thumbcraft-demo"))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    a = parser.parse_args(argv)
    try:
        if a.command == "render":
            check_output(a.output, source_paths(a.image, a.image2))
            res = _render_from_args(a)
            report = analyze(res)
            img = safe_zone_overlay(res.image, report) if a.safe_zones else res.image
            out = save_image(img, a.output, quality=a.quality)
            if a.json:
                print(json.dumps({"output": str(out), **report.to_dict()}, indent=2))
            else:
                print(f"wrote {out} ({img.size[0]}x{img.size[1]}, preset={res.preset})")
            return 0
        if a.command == "analyze":
            res = _render_from_args(a)
            report = analyze(res)
            print(json.dumps(report.to_dict(), indent=2) if a.json else report.to_text())
            return 0
        if a.command == "sheet":
            out = write_proof_sheet(a.output, a.size)
            print(f"wrote {out}")
            return 0
        if a.command == "studio":
            from .studio import serve

            serve(host=a.host, port=a.port, open_browser=a.open)
            return 0
        if a.command == "presets":
            from .presets import PRESETS

            for name in PRESET_NAMES:
                print(f"{name:18s} {PRESETS[name].description}")
            return 0
        if a.command == "demo":
            a.output.mkdir(parents=True, exist_ok=True)
            # Reject an unsafe target anywhere in the set before updating earlier files.
            for name in (*PRESET_NAMES, "proof-sheet"):
                check_output(a.output / f"{name}.png")
            for name in PRESET_NAMES:
                save_image(render(name).image, a.output / f"{name}.png")
            write_proof_sheet(a.output / "proof-sheet.png")
            print(f"wrote demo thumbnails to {a.output}")
            return 0
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"thumbcraft: error: {exc}", file=sys.stderr)
        return 2
    return 1


__all__ = ["main", "build_parser", "parse_color"]


if __name__ == "__main__":
    raise SystemExit(main())
