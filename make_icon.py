"""Builds icon.ico (used by the Start Menu shortcuts) from Icon.svg.
Run:  python make_icon.py   (install.bat runs it automatically)"""
import io
import os
import struct
import sys

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_PATH = os.path.join(HERE, "Icon.svg")
ICO_PATH = os.path.join(HERE, "icon.ico")
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def render(size):
    return pygame.image.load_sized_svg(SVG_PATH, (size, size))


def png_bytes(surface):
    buf = io.BytesIO()
    pygame.image.save(surface, buf, "icon.png")
    return buf.getvalue()


def dib_bytes(surface):
    """Classic 32-bit ICO bitmap (BGRA, bottom-up, plus an empty AND mask) - readable everywhere."""
    w, h = surface.get_size()
    pixels = pygame.image.tobytes(pygame.transform.flip(surface, False, True), "BGRA")
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    mask_row = ((w + 31) // 32) * 4
    return header + pixels + bytes(mask_row * h)


def build_ico(path=ICO_PATH):
    images = [(s, png_bytes(render(s)) if s >= 256 else dib_bytes(render(s))) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, data = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size  # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        data += png
    with open(path, "wb") as f:
        f.write(header + entries + data)
    return path


if __name__ == "__main__":
    if not os.path.exists(SVG_PATH):
        sys.exit("Icon.svg not found")
    print("Wrote", build_ico())
