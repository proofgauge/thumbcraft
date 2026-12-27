"""Reference checks for the compositor, using deterministic synthetic pixels."""

import numpy as np
import pytest
from PIL import Image, ImageFilter

from thumbcraft.analyze import _background_without_text
from thumbcraft.effects import _mask_extrema
from thumbcraft.render import RenderResult
from thumbcraft.shapes import VectorLayer


@pytest.mark.parametrize("size", [3, 5, 9, 11, 15, 17])
@pytest.mark.parametrize("minimum", [False, True])
def test_alpha_extrema_match_pillow_including_edges(size, minimum):
    rng = np.random.default_rng(241)
    operation = ImageFilter.MinFilter if minimum else ImageFilter.MaxFilter
    for shape in [(1, 9), (8, 1), (5, 6), (23, 41)]:
        pixels = rng.integers(0, 256, size=shape, dtype=np.uint8)
        pixels[0, 0], pixels[-1, -1] = 0, 255
        mask = Image.fromarray(pixels)
        expected = mask.filter(operation(size))
        result = _mask_extrema(mask, size, minimum=minimum)
        assert result.mode == expected.mode and result.size == expected.size
        assert result.tobytes() == expected.tobytes()


@pytest.mark.parametrize("size", [(160, 90), (91, 37), (31, 101)])
def test_supersampled_shapes_match_full_resize(size):
    # Compare every RGBA channel including RGB at fully transparent pixels.
    w, h = size
    shapes = [
        lambda layer: None,
        lambda layer: layer.ellipse((3, 4, 9, 12), fill=(62, 32, 78, 0)),
        # A tall seam is particularly sensitive to the order of resampling passes.
        lambda layer: layer.polygon(
            [(w * 0.56, 0), (w * 0.61, 0), (w * 0.51, h), (w * 0.46, h)],
            fill=(122, 18, 28, 255),
        ),
        lambda layer: layer.line([(-4, 3.1), (w + 6, 6.7)], (22, 81, 133, 174), 1.3),
        lambda layer: layer.rounded_rect(
            (5.4, 7.8, 20.7, 18.6), radius=2.1, fill=(190, 60, 20, 123)
        ),
        lambda layer: layer.ellipse((w - 9, h - 9, w + 4, h + 4), fill=(210, 11, 32, 255)),
        lambda layer: layer.ellipse((-12, -4, 6, 10), fill=(0, 0, 0, 1)),
        lambda layer: layer.line([(0, 0), (w, h)], (100, 55, 0, 211), 2),
    ]
    for draw in shapes:
        layer = VectorLayer(size)
        draw(layer)
        expected = layer.img.resize(size, Image.Resampling.LANCZOS)
        result = layer.finish()
        assert result.mode == expected.mode and result.size == expected.size
        assert result.tobytes() == expected.tobytes()


@pytest.mark.parametrize("mode", ["L", "1"])
def test_background_matches_original_float_blend(mode):
    rng = np.random.default_rng(127)
    photo = Image.fromarray(rng.integers(0, 256, (43, 89, 3), dtype=np.uint8))
    alpha = np.zeros((43, 89), dtype=np.uint8)
    alpha[2:34, :39] = 40
    alpha[2:34, 55:81] = 41
    alpha[4:9, 14:28] = 255
    mask = Image.fromarray(alpha).convert(mode)
    result = RenderResult(photo, "docu-verdict", "A", "", "", text_mask=mask)
    expanded = mask.point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.MaxFilter(9))
    m = np.asarray(expanded, np.float32)[..., None] / 255.0
    blurred = np.asarray(photo.filter(ImageFilter.GaussianBlur(18)), np.float32)
    filled = np.asarray(photo, np.float32) * (1 - m) + blurred * m
    expected = Image.fromarray(filled.astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    assert _background_without_text(result).tobytes() == expected.tobytes()
