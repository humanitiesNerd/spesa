import base64
import hashlib
import io

from PIL import Image
import pytest

from scripts.ocr_scontrino import image_to_base64_jpeg


RED = (230, 20, 20)
GREEN = (20, 230, 20)
BLUE = (20, 20, 230)
YELLOW = (230, 230, 20)


@pytest.mark.parametrize(
    "orientation, expected_size, expected_corners",
    [
        (None, (80, 40), [RED, GREEN, BLUE, YELLOW]),
        (1, (80, 40), [RED, GREEN, BLUE, YELLOW]),
        (3, (80, 40), [YELLOW, BLUE, GREEN, RED]),
        (6, (40, 80), [BLUE, RED, YELLOW, GREEN]),
        (8, (40, 80), [GREEN, YELLOW, RED, BLUE]),
    ],
)
def test_ocr_jpeg_has_display_orientation_without_changing_source(
    tmp_path, orientation, expected_size, expected_corners
):
    source = Image.new("RGB", (80, 40))
    source.paste(RED, (0, 0, 40, 20))
    source.paste(GREEN, (40, 0, 80, 20))
    source.paste(BLUE, (0, 20, 40, 40))
    source.paste(YELLOW, (40, 20, 80, 40))
    exif = Image.Exif()
    if orientation is not None:
        exif[274] = orientation
    path = tmp_path / "receipt.jpg"
    source.save(path, "JPEG", quality=95, exif=exif)
    original_digest = hashlib.sha256(path.read_bytes()).hexdigest()

    encoded = image_to_base64_jpeg(path)

    with Image.open(io.BytesIO(base64.b64decode(encoded))) as prepared:
        assert prepared.format == "JPEG"
        assert prepared.mode == "RGB"
        assert prepared.size == expected_size
        assert prepared.getexif().get(274) in (None, 1)
        width, height = prepared.size
        points = [
            (width // 4, height // 4),
            (3 * width // 4, height // 4),
            (width // 4, 3 * height // 4),
            (3 * width // 4, 3 * height // 4),
        ]
        for point, expected in zip(points, expected_corners):
            actual = prepared.getpixel(point)
            assert all(abs(channel - target) < 30 for channel, target in zip(actual, expected))

    assert hashlib.sha256(path.read_bytes()).hexdigest() == original_digest
