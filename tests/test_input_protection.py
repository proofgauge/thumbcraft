"""Protect source photos and keep the last good copy of each exported file."""

from pathlib import Path

import pytest
from PIL import Image

from thumbcraft import cli, demo, mobile_preview, render, safe_zone_overlay, save_image, sheet
from thumbcraft._output import staged_output


def photo(path, color="steelblue"):
    Image.new("RGB", (80, 48), color).save(path)
    return path


def link_to(alias, source, *, symbolic=False):
    try:
        if symbolic:
            alias.symlink_to(source)
        else:
            alias.hardlink_to(source)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"Filesystem link not available: {exc}")
    return alias


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("alias", ["same", "relative", "hardlink", "symlink"])
def test_cli_rejects_either_photo_before_render(tmp_path, monkeypatch, capsys, which, alias):
    paths = [photo(tmp_path / "left.png"), photo(tmp_path / "右.jpg", "red")]
    before = [p.read_bytes() for p in paths]
    source = paths[which]
    target = source
    if alias == "relative":
        (tmp_path / "sub").mkdir()
        target = tmp_path / "sub" / ".." / source.name
    elif alias in ("hardlink", "symlink"):
        target = link_to(tmp_path / "alias.png", source, symbolic=alias == "symlink")

    monkeypatch.setattr(cli, "render", lambda **kwargs: pytest.fail("render started"))
    args = ["render", "-p", "versus-split", "--image", str(paths[0]), "--image2", str(paths[1])]
    assert cli.main([*args, "--safe-zones", "-o", str(target)]) == 2
    assert "output" in capsys.readouterr().err
    assert [p.read_bytes() for p in paths] == before
    assert target.samefile(source)


def test_default_output_and_input_symlink_are_protected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = photo(tmp_path / "thumbnail.png")
    original = src.read_bytes()
    assert cli.main(["render", "-i", "thumbnail.png"]) == 2
    assert src.read_bytes() == original
    alias = link_to(tmp_path / "subject.png", src, symbolic=True)
    assert cli.main(["render", "-i", str(alias)]) == 2
    assert src.read_bytes() == original


def test_open_photo_render_and_guides_preserve_sources_across_chdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = photo(tmp_path / "first.png")
    second = photo(tmp_path / "second.png", "orange")
    originals = [p.read_bytes() for p in (first, second)]
    with Image.open(second) as opened:
        with pytest.raises(ValueError, match="input"):
            save_image(opened, second)
        result = render("versus-split", size=(320, 180), image=first.name, image2=opened)
    dest = tmp_path / "exports"
    dest.mkdir()
    monkeypatch.chdir(dest)
    for image in (result.image, safe_zone_overlay(result.image), mobile_preview(result.image)):
        for source in (first, second):
            with pytest.raises(ValueError, match="input"):
                save_image(image, source)
    assert [p.read_bytes() for p in (first, second)] == originals
    out = save_image(result.image, Path("first.png"))
    assert str(tmp_path).encode() not in out.read_bytes()
    with Image.open(out) as saved:
        assert saved.size == (320, 180)


def test_explicit_inputs_after_external_edit(tmp_path):
    source = photo(tmp_path / "camera.png")
    original = source.read_bytes()
    with Image.open(source) as image:
        edited = image.crop((0, 0, 24, 24))
    for inputs in (str(source), source, [source], (source,)):
        with pytest.raises(ValueError, match="input"):
            save_image(edited, source, inputs=inputs)
    assert source.read_bytes() == original


def test_replace_unrelated_output_and_preserve_both_inputs(tmp_path):
    first = photo(tmp_path / "left.png")
    second = photo(tmp_path / "right.png", "orange")
    output = photo(tmp_path / "result.jpg", "black")
    before = [p.read_bytes() for p in (first, second)]
    args = [
        "render", "-p", "timeline-reveal", "-i", str(first), "--image2", str(second),
        "--safe-zones", "--size", "320x180", "-o", str(output),
    ]
    assert cli.main(args) == 0
    with Image.open(output) as saved:
        assert saved.format == "JPEG" and saved.size == (320, 180)
        saved.verify()
    assert [p.read_bytes() for p in (first, second)] == before


def test_recheck_just_before_publish(tmp_path):
    src = photo(tmp_path / "original.png")
    out = tmp_path / "out.png"
    with pytest.raises(ValueError, match="input"), staged_output(out, sources=(src,)) as stage:
        stage.write_bytes(b"new")
        link_to(out, src)
    assert out.samefile(src)
    assert not list(tmp_path.glob(".thumbcraft-*"))


@pytest.mark.parametrize("kind", ["sheet", "gif"])
def test_interruption_does_not_truncate_showcase(tmp_path, monkeypatch, kind):
    pixel = Image.new("RGB", (16, 16))
    monkeypatch.setattr(sheet, "build_proof_sheet", lambda size: pixel)
    monkeypatch.setattr(demo, "build_demo_frames", lambda: ([pixel], [80]))
    write = sheet.write_proof_sheet if kind == "sheet" else demo.write_demo_gif
    out = tmp_path / ("sheet.png" if kind == "sheet" else "demo.gif")
    out.write_bytes(b"approved")

    def interrupted(self, path, *args, **kwargs):
        Path(path).write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(Image.Image, "save", interrupted)
    with pytest.raises(OSError, match="disk full"):
        write(out)
    assert out.read_bytes() == b"approved"
    assert list(tmp_path.iterdir()) == [out]


def test_demo_checks_later_targets_before_replacing_first_thumbnail(tmp_path, monkeypatch):
    original = photo(tmp_path / "camera.png")
    first = photo(tmp_path / f"{cli.PRESET_NAMES[0]}.png")
    previous = first.read_bytes()
    link_to(tmp_path / "proof-sheet.png", original, symbolic=True)
    monkeypatch.setattr(cli, "render", lambda *args: pytest.fail("render started"))
    assert cli.main(["demo", "-o", str(tmp_path)]) == 2
    assert first.read_bytes() == previous
