import base64
import io
import json
import threading
import urllib.error
import urllib.request

import pytest
from PIL import Image

from thumbcraft import studio


def pixels(data):
    header, value = data.split(",", 1)
    assert header == "data:image/png;base64"
    with Image.open(io.BytesIO(base64.b64decode(value, validate=True))) as pic:
        assert pic.format == "PNG"
        return pic.size, pic.convert("RGB").tobytes()


def test_guides_and_download_use_the_same_render(monkeypatch):
    images = []
    original = studio.render

    def capture(**kwargs):
        result = original(**kwargs)
        images.append(result.image.convert("RGB").tobytes())
        return result

    monkeypatch.setattr(studio, "render", capture)
    data = studio.render_request({"preset": "data-shock", "safe_zones": True, "size": "480x270"})
    assert len(images) == 1
    size, clean = pixels(data["clean"])
    assert size == (480, 270)
    assert clean == images[0]
    assert pixels(data["image"])[1] != clean
    assert pixels(data["mobile"])[0] == (168, 94)


def test_without_guides_response_only_includes_one_full_size_png():
    data = studio.render_request({"safe_zones": False, "size": "480x270"})
    assert "clean" not in data
    assert pixels(data["image"])[0] == (480, 270)


@pytest.fixture(scope="module")
def endpoint():
    with studio.make_server(port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/api/render"
        finally:
            server.shutdown()
            thread.join(timeout=5)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ([], "JSON object"),
        ({"grade": []}, "grade"),
        ({"size": [1280, 720]}, "size"),
        ({"preset": {}}, "preset"),
        ({"accent": 123}, "accent"),
        ({"safe_zones": "false"}, "boolean"),
        ({"image": {}}, "base64 string"),
        ({"image": "data:image/png;base64,QWJj"}, "valid PNG"),
        ({"image": "not-base64!"}, "valid PNG"),
    ],
)
def test_invalid_payload_reports_the_field_without_rendering(endpoint, payload, message, monkeypatch):
    def unexpected(**kwargs):
        pytest.fail("Rendering started before handling the invalid input")

    monkeypatch.setattr(studio, "render", unexpected)
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(endpoint, json.dumps(payload).encode(), timeout=5)
    with exc.value as response:
        assert response.code == 400
        assert message in json.load(response)["error"]
