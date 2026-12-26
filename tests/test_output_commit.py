"""Verify the publication boundary without requiring an encoder binary."""

import pytest

from thumbcraft._output import staged_output


def test_interrupted_export_preserves_existing_result(tmp_path):
    out = tmp_path / "見本 1.png"
    out.write_bytes(b"approved")
    with pytest.raises(OSError, match="encoder interrupted"), staged_output(out) as stage:
        assert stage.name == out.name and stage != out
        stage.write_bytes(b"incomplete")
        assert out.read_bytes() == b"approved"
        raise OSError("encoder interrupted")
    assert out.read_bytes() == b"approved"
    assert list(tmp_path.iterdir()) == [out]


def test_empty_export_is_not_a_delivery(tmp_path):
    out = tmp_path / "out.png"
    with pytest.raises(RuntimeError, match="No data"), staged_output(out) as stage:
        stage.touch()
    assert not list(tmp_path.iterdir())


def test_replace_only_on_success(tmp_path):
    out = tmp_path / "sub" / "result.png"
    with staged_output(out) as stage:
        stage.write_bytes(b"first")
        assert not out.exists()
    with staged_output(out) as stage:
        stage.write_bytes(b"second")
        assert out.read_bytes() == b"first"
    assert out.read_bytes() == b"second"
    assert list(out.parent.iterdir()) == [out]


def test_image_save_error_keeps_approved_file(tmp_path, monkeypatch):
    from pathlib import Path

    from PIL import Image

    from thumbcraft.render import save_image

    out = tmp_path / "approved.png"
    out.write_bytes(b"original")
    pixel = Image.new("RGB", (16, 16))

    def interrupt(self, path, *args, **kwargs):
        Path(path).write_bytes(b"truncated")
        raise OSError("disk full")

    monkeypatch.setattr(Image.Image, "save", interrupt)
    with pytest.raises(OSError, match="disk full"):
        save_image(pixel, out)
    assert out.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [out]
