#!/usr/bin/env python3
"""Builds the reduced cube frames from resources/Assets (port of Scripts/make_frames.swift
+ CubeRecolor.swift): same crop, two heights (card 180 px, menubar 44 px), and the orange
and green versions computed here once (the Shell cannot recolor pixels cheaply).

Output: resources/frames/<size>/<tint>/<Folder>/<name>.png  (the eye only in blue/).
Usage: python3 tools/make_frames.py
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "resources" / "Assets"
OUT = ROOT / "resources" / "frames"

CROP = (236, 160, 236 + 900, 160 + 870)   # must match constants SOURCE_CROP
FULL_SIZE = (1371, 1147)
HEIGHTS = {"card": 180, "menubar": 44}
FOLDERS = ["Travail", "Sommeil", "Regard"]
GRADIENTS = {
    "orange": (0x2A1A10, 0xE5671A, 0xFFE2C8),
    "green": (0x0E2416, 0x3FBF6E, 0xDDF7E6),
}


def table(gradient):
    def rgb(h):
        return ((h >> 16) & 255) / 255, ((h >> 8) & 255) / 255, (h & 255) / 255

    dark, mid, light = map(rgb, gradient)

    def mix(a, b, t):
        return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))

    out = []
    for level in range(256):
        t = level / 255
        out.append(mix(dark, mid, t * 2) if t < 0.5 else mix(mid, light, (t - 0.5) * 2))
    return out


def recolor(image, gradient):
    """Each pixel to gray (its luminance), then that gray picks a color in the gradient."""
    colors = table(gradient)
    src = image.load()
    result = image.copy()
    dst = result.load()
    w, h = image.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = src[x, y]
            if a == 0:
                continue
            gray = min(1.0, max(0.0, (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255))
            c = colors[round(gray * 255)]
            dst[x, y] = (round(c[0] * 255), round(c[1] * 255), round(c[2] * 255), a)
    return result


def main():
    count = 0
    for folder in FOLDERS:
        for path in sorted((ASSETS / folder).glob("*.png")):
            original = Image.open(path).convert("RGBA")
            source = original.crop(CROP) if original.size == FULL_SIZE else original
            for size, height in HEIGHTS.items():
                scale = height / (CROP[3] - CROP[1])
                small = source.resize((max(1, round(source.width * scale)), max(1, round(source.height * scale))),
                                      Image.LANCZOS)
                tints = {"blue": small}
                if path.name != "oeil.png":   # the eye is never recolored
                    tints.update({name: recolor(small, grad) for name, grad in GRADIENTS.items()})
                for tint, image in tints.items():
                    out = OUT / size / tint / folder
                    out.mkdir(parents=True, exist_ok=True)
                    image.save(out / path.name, optimize=True)
            count += 1
    print(f"✓ {count} frames generated in {OUT}")


if __name__ == "__main__":
    main()
