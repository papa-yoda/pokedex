import io

import httpx
from PIL import Image


def gif_frame_count(data: bytes) -> int:
    """Count image descriptors in a GIF byte stream (stdlib only)."""
    assert data[:6] in (b"GIF87a", b"GIF89a"), "Not a GIF file"
    packed = data[10]
    offset = 13
    if packed & 0x80:  # Global color table
        offset += 3 * (2 ** ((packed & 0x07) + 1))
    frames = 0
    while offset < len(data):
        marker = data[offset]
        if marker == 0x3B:  # Trailer
            break
        if marker == 0x21:  # Extension: label, then sub-blocks
            offset += 2
        elif marker == 0x2C:  # Image descriptor
            frames += 1
            local_packed = data[offset + 9]
            offset += 10
            if local_packed & 0x80:  # Local color table
                offset += 3 * (2 ** ((local_packed & 0x07) + 1))
            offset += 1  # LZW minimum code size
        else:
            raise ValueError(f"Unexpected GIF block marker {marker:#x}")
        while True:  # Skip data sub-blocks
            size = data[offset]
            offset += 1
            if size == 0:
                break
            offset += size
    return frames


def test_sprite_gif_is_animated(live_url):
    with httpx.Client(trust_env=False, timeout=2) as client:
        for species_id in (1, 25):
            response = client.get(f"{live_url}/api/v1/sprite/{species_id}.gif")
            assert response.status_code == 200
            assert response.headers["content-type"] == "image/gif"
            assert len(response.content) > 0
            assert response.content[:6] == b"GIF89a"
            assert gif_frame_count(response.content) > 1, "portrait must animate"


def test_sprite_png_still_decodes(live_url):
    with httpx.Client(trust_env=False, timeout=2) as client:
        gif = client.get(f"{live_url}/api/v1/sprite/25.gif")
        png = client.get(f"{live_url}/api/v1/sprite/25.png")
        assert png.status_code == 200
        assert png.headers["content-type"] == "image/png"
        with Image.open(io.BytesIO(png.content)) as still:
            still.load()
            assert still.format == "PNG"
            with Image.open(io.BytesIO(gif.content)) as animated:
                assert still.size == animated.size
