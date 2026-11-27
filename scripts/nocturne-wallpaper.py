#!/usr/bin/env python3
"""nocturne-wallpaper — color-grade the wallpaper to the active palette.

Uses Pillow when available. Without Pillow the script exits cleanly so the
installer can fall back to the original wallpaper.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps
except ImportError:
    Image = None

RICE_DIR = Path(__file__).resolve().parent.parent
SOURCE = RICE_DIR / "wallpaper.png"
CONFIG_HOME = Path.home() / ".config"
STATE_DIR = CONFIG_HOME / "nocturne"
WALL_DIR = Path.home() / ".local/share/instant/wallpaper"
COLORS_FILE = STATE_DIR / "wallpaper-colors.json"

NORD = {
    "nord": ("#9BB4C7", "#2B303B"), "frost": ("#9DBBCD", "#26313C"),
    "aurora": ("#A2BFA9", "#27332C"), "ember": ("#BCA7B9", "#302A31"),
}


def rgb(value):
    text = value.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def grade(source, destination, accent, base, strength, vignette):
    image = Image.open(source).convert("RGB")
    image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
    width, height = image.size

    muted = ImageEnhance.Color(image).enhance(1 - 0.55 * strength)
    muted = ImageEnhance.Contrast(muted).enhance(1 - 0.05 * strength)
    result = muted

    glow_mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(glow_mask).ellipse(
        (-width // 5, -height // 3, width * 4 // 5, height * 3 // 4), fill=90
    )
    glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(min(width, height) // 4))
    result = Image.composite(
        Image.blend(result, Image.new("RGB", image.size, rgb(accent)), 0.10 * strength),
        result, glow_mask,
    )

    if vignette:
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).ellipse(
            (width // 20, height // 20, width * 19 // 20, height * 19 // 20), fill=255
        )
        mask = mask.filter(ImageFilter.GaussianBlur(min(width, height) // 6))
        dark = Image.blend(result, Image.new("RGB", image.size, rgb(base)), 0.28 * strength)
        result = Image.composite(result, dark, mask)

    result.save(destination, "JPEG", quality=92, optimize=True)
    return image


def dominant_colors(image):
    small = image.copy()
    small.thumbnail((220, 220))
    quantized = small.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    colors = []
    for index in range(6):
        offset = index * 3
        if offset + 2 < len(palette):
            colors.append("#%02X%02X%02X" % tuple(palette[offset:offset + 3]))
    return colors


def set_wallpaper(path):
    if shutil.which("ins"):
        subprocess.run(["ins", "wallpaper", "set", str(path)], capture_output=True, check=False)
    elif shutil.which("feh") and "DISPLAY" in os.environ:
        subprocess.run(["feh", "--bg-fill", str(path)], capture_output=True, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=sorted(NORD), default="nord")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--strength", type=float, default=0.7)
    parser.add_argument("--no-vignette", action="store_true")
    parser.add_argument("--set", action="store_true", help="apply the generated wallpaper")
    args = parser.parse_args()

    if Image is None:
        print("nocturne-wallpaper: Pillow is not installed; keeping original wallpaper")
        return 0
    if not args.source.exists():
        print(f"nocturne-wallpaper: missing {args.source}", file=sys.stderr)
        return 1

    accent, base = NORD[args.variant]
    WALL_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    destination = WALL_DIR / f"nocturne-{args.variant}.jpg"

    source_image = grade(args.source, destination, accent, base,
                         args.strength, not args.no_vignette)
    COLORS_FILE.write_text(json.dumps({
        "variant": args.variant,
        "accent": accent,
        "palette": dominant_colors(source_image),
    }, indent=2) + "\n")

    print(f"nocturne-wallpaper: wrote {destination}")
    if args.set:
        set_wallpaper(destination)
        print("nocturne-wallpaper: wallpaper applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
