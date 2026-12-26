"""Test suite for thumbcraft."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import thumbcraft
from thumbcraft import analyze, mobile_preview, render, safe_zone_overlay
from thumbcraft.analyze import contrast_ratio, relative_luminance
from thumbcraft.cli import main
from thumbcraft.effects import GRADES, grade
from thumbcraft.presets import PRESET_NAMES, get_preset
from thumbcraft.render import parse_color, parse_size
from thumbcraft.sheet import build_proof_sheet
from thumbcraft.studio import make_server, render_request
from thumbcraft.subjects import synthetic_scene, synthetic_subject


def test_version():
    assert thumbcraft.__version__ == "1.0.0"


def test_six_presets():
    assert len(PRESET_NAMES) == 6
    assert set(PRESET_NAMES) == {
        "docu-verdict",
        "versus-split",
        "red-arrow-expose",
        "timeline-reveal",
        "minimal-authority",
        "data-shock",
    }


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_render_default_size(name):
    res = render(name)
    assert res.image.size == (1280, 720)
    assert res.image.mode == "RGB"
    assert res.preset == name
    assert len(res.text_boxes) >= 1


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_render_1080p(name):
    assert render(name, size="1080p").image.size == (1920, 1080)


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_presets_are_visually_distinct(name):
    arr = np.asarray(render(name).image, np.float32)
    assert arr.std() > 20


def test_all_presets_differ_pairwise():
    imgs = {n: np.asarray(render(n).image.resize((160, 90)), np.float32) for n in PRESET_NAMES}
    for i, a in enumerate(PRESET_NAMES):
        for b in PRESET_NAMES[i + 1 :]:
            assert np.abs(imgs[a] - imgs[b]).mean() > 8


def test_deterministic():
    a = np.asarray(render("docu-verdict").image)
    b = np.asarray(render("docu-verdict").image)
    assert np.array_equal(a, b)


def test_custom_copy():
    res = render(
        "minimal-authority", title="DEEP|FOCUS".replace("|", "\n"), subtitle="x", badge="EP 12"
    )
    assert res.title.startswith("DEEP")
    assert len(res.text_boxes) >= 3


def test_long_title_fits_inside_canvas():
    res = render("docu-verdict", title="AN EXTREMELY LONG HEADLINE THAT MUST SHRINK TO FIT")
    w, h = res.image.size
    for x0, y0, x1, y1 in res.text_boxes:
        assert x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h


def test_japanese_title():
    res = render("minimal-authority", title="静かな 力")
    assert res.image.size == (1280, 720)


def test_unknown_preset():
    with pytest.raises(ValueError):
        render("nope")
    with pytest.raises(ValueError):
        get_preset("nope")


@pytest.mark.parametrize("bad", ["100x100", "abc", (100, 50)])
def test_bad_size(bad):
    with pytest.raises(ValueError):
        parse_size(bad)


def test_parse_size_variants():
    assert parse_size("720p") == (1280, 720)
    assert parse_size("1920x1080") == (1920, 1080)
    assert parse_size((640, 360)) == (640, 360)


def test_parse_color():
    assert parse_color("#ff8800") == (255, 136, 0)
    assert parse_color("#f80") == (255, 136, 0)
    assert parse_color(None) is None
    with pytest.raises(ValueError):
        parse_color("blue!")


def test_accent_override_changes_pixels():
    a = np.asarray(render("data-shock").image, np.int16)
    b = np.asarray(render("data-shock", accent="#22cc88").image, np.int16)
    assert np.abs(a - b).sum() > 0


@pytest.mark.parametrize("g", GRADES)
def test_grades(g):
    img = synthetic_scene(320, 180, "city")
    out = grade(img, g)
    assert out.size == img.size


def test_unknown_grade():
    with pytest.raises(ValueError):
        render("docu-verdict", grade_name="psychedelic")


def test_synthetic_subject_has_alpha():
    s = synthetic_subject(200, 250, "bun", mirror=True)
    assert s.mode == "RGBA"
    a = np.asarray(s.getchannel("A"))
    assert (a == 0).any() and (a == 255).any()


@pytest.mark.parametrize("kind", ["city", "archive", "studio", "map"])
def test_synthetic_scenes(kind):
    assert synthetic_scene(320, 180, kind).size == (320, 180)


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    p = tmp_path / "photo.jpg"
    synthetic_scene(800, 600, "city").save(p)
    return p


@pytest.fixture
def cutout(tmp_path: Path) -> Path:
    p = tmp_path / "cutout.png"
    synthetic_subject(400, 500, "long").save(p)
    return p


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_user_photo(name, photo):
    res = render(name, image=photo)
    assert res.image.size == (1280, 720)


@pytest.mark.parametrize("name", ["docu-verdict", "versus-split", "minimal-authority"])
def test_user_cutout(name, cutout):
    res = render(name, image=cutout, image2=cutout)
    assert res.image.size == (1280, 720)


def test_wcag_contrast_extremes():
    white = relative_luminance(np.array([255, 255, 255]))
    black = relative_luminance(np.array([0, 0, 0]))
    assert contrast_ratio(float(white), float(black)) == pytest.approx(21.0, abs=0.01)
    assert contrast_ratio(float(white), float(white)) == pytest.approx(1.0)


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_analysis_defaults_pass(name):
    rep = analyze(render(name))
    assert rep.timestamp_status == "clear"
    assert rep.headline_contrast >= 4.5
    assert rep.score >= 85
    assert not rep.title_edge_clipped


def test_analysis_detects_wordiness():
    rep = analyze(render("docu-verdict", title="one two three four five six seven eight nine"))
    assert rep.word_count == 9
    assert rep.word_count_status == "too long"
    assert rep.score < 100


def test_analysis_json_serialisable():
    d = analyze(render("data-shock")).to_dict()
    json.dumps(d)
    assert "mobile_readability" in d


def test_safe_zone_overlay_marks_corner():
    res = render("docu-verdict")
    ov = safe_zone_overlay(res.image, analyze(res))
    assert ov.size == res.image.size
    assert not np.array_equal(np.asarray(ov)[600:, 1050:], np.asarray(res.image)[600:, 1050:])
    assert np.array_equal(np.asarray(ov)[200:300, 100:300], np.asarray(res.image)[200:300, 100:300])


def test_mobile_preview_size():
    assert mobile_preview(render("versus-split").image).size == (168, 94)


def test_proof_sheet():
    sheet = build_proof_sheet()
    assert sheet.size[0] > 1500 and sheet.size[1] > 1000


def test_cli_render_png_and_jpg(tmp_path):
    out = tmp_path / "a.png"
    assert main(["render", "-p", "versus-split", "-o", str(out)]) == 0
    with Image.open(out) as image:
        assert image.size == (1280, 720)
    out2 = tmp_path / "b.jpg"
    assert (
        main(["render", "-p", "data-shock", "--size", "1080p", "--safe-zones", "-o", str(out2)])
        == 0
    )
    with Image.open(out2) as image:
        assert image.size == (1920, 1080)


def test_cli_analyze_json(capsys):
    assert main(["analyze", "-p", "timeline-reveal", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["preset"] == "timeline-reveal"


def test_cli_sheet_and_errors(tmp_path, capsys):
    out = tmp_path / "sheet.png"
    assert main(["sheet", "-o", str(out)]) == 0
    assert out.is_file()
    assert main(["render", "-i", str(tmp_path / "missing.png")]) == 2
    assert main(["presets"]) == 0


def test_cli_entrypoint():
    proc = subprocess.run(
        [sys.executable, "-m", "thumbcraft.cli", "--version"], capture_output=True, text=True
    )
    assert proc.returncode == 0
    assert "1.0.0" in proc.stdout


def test_studio_render_request():
    d = render_request(
        {"preset": "red-arrow-expose", "title": "HIDDEN | TRUTH", "safe_zones": True}
    )
    assert d["image"].startswith("data:image/png;base64,")
    assert d["mobile"].startswith("data:image/png;base64,")
    assert d["analysis"]["preset"] == "red-arrow-expose"


def test_studio_http_server():
    httpd = make_server(port=0)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        html = urllib.request.urlopen(base + "/").read().decode()
        assert "thumbcraft studio" in html
        meta = json.loads(urllib.request.urlopen(base + "/api/presets").read())
        assert len(meta["presets"]) == 6
        d = json.loads(urllib.request.urlopen(base + "/api/render?preset=data-shock").read())
        assert "analysis" in d
        req = urllib.request.Request(
            base + "/api/render",
            data=json.dumps({"preset": "bogus"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        with exc.value as response:
            assert response.code == 400
        with pytest.raises(urllib.error.HTTPError) as failure:
            urllib.request.urlopen(base + "/nope")
        failure.value.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
