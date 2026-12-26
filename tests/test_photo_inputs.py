import base64

import pytest
from PIL import Image

from thumbcraft.render import save_image
from thumbcraft.studio import _decode_image
from thumbcraft.subjects import load_subject


def photo(tmp_path):
    path = tmp_path / "camera.jpg"
    img = Image.new("RGB", (60, 40), "red")
    img.paste("blue", (30, 0, 60, 40))
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "camera-owner"
    img.save(path, quality=95, exif=exif)
    return path


def test_phone_orientation_matches_studio_path_and_memory(tmp_path):
    path = photo(tmp_path)
    data = "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()
    studio = _decode_image(data)
    with Image.open(path) as source:
        memory = load_subject(source, (40, 60))
        assert source.size == (60, 40)
    disk = load_subject(path, (40, 60))
    assert disk.size == (40, 60)
    assert disk.getpixel((20, 10))[0] > 240
    assert disk.tobytes() == memory.tobytes() == studio.tobytes()


@pytest.mark.parametrize("extension", ["png", "jpg", "webp"])
def test_camera_tags_do_not_follow_thumbnail(tmp_path, extension):
    path = photo(tmp_path)
    with Image.open(path) as source:
        out = save_image(source, tmp_path / ("public." + extension))
        assert source.getexif()[315] == "camera-owner"
    with Image.open(out) as result:
        assert result.size == (40, 60)
        assert 315 not in result.getexif()
        assert 274 not in result.getexif()


def test_jpeg_does_not_reveal_hidden_rgb(tmp_path):
    cutout = Image.new("RGBA", (32, 32), (255, 0, 0, 0))
    with Image.open(save_image(cutout, tmp_path / "public.jpg")) as result:
        assert min(result.getpixel((4, 4))) >= 250
    with Image.open(save_image(cutout, tmp_path / "public.png")) as result:
        assert result.getpixel((4, 4))[3] == 0
