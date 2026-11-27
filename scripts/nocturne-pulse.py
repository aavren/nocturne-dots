#!/usr/bin/env python3
"""nocturne-pulse — gently breathe the focused window border in the accent hue."""

import argparse
import json
import math
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

CONFIG_HOME = Path.home() / ".config"
PALETTE_FILE = CONFIG_HOME / "nocturne" / "palette.json"
VARIANT_FILE = CONFIG_HOME / "nocturne" / "variant"


def rgb(value):
    text = value.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def mix(first, second, weight):
    a, b = rgb(first), rgb(second)
    return "#%02X%02X%02X" % tuple(int(a[i] + (b[i] - a[i]) * weight) for i in range(3))


def palette():
    try:
        return json.loads(PALETTE_FILE.read_text())
    except (OSError, ValueError):
        return {"accent": "#9BB4C7", "text": "#E6EAF0", "variant": "nord"}


def read_border():
    try:
        output = subprocess.run(
            ["instantwmctl", "config", "get", "colors.border"],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout.strip()
        return json.loads(output)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"normal": "#4D5665", "float_focus": "#A5B99C", "snap": "#CDBB93", "tile_focus": "#9BB4C7"}


def write_border(border):
    subprocess.run(
        ["instantwmctl", "config", "set", "colors.border", json.dumps(border)],
        capture_output=True, timeout=2, check=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="print the current target color")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--period", type=float, default=12.0)
    args = parser.parse_args()

    if not shutil.which("instantwmctl"):
        print("nocturne-pulse: instantwmctl not found", file=sys.stderr)
        return 1

    data = palette()
    accent = data.get("accent") or data.get("cyan") or "#9BB4C7"
    bright = mix(accent, data.get("text", "#E6EAF0"), 0.45)
    if args.once:
        print(accent)
        return 0

    border = read_border()
    variant = data.get("variant")
    last_written = None
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    start = time.monotonic()
    try:
        while running:
            current = palette()
            if current.get("variant") != variant:
                variant = current.get("variant")
                accent = current.get("accent") or current.get("cyan") or "#9BB4C7"
                bright = mix(accent, current.get("text", "#E6EAF0"), 0.45)
                border = read_border()
                last_written = None
            phase = (1 + math.sin(2 * math.pi * (time.monotonic() - start) / args.period)) / 2
            shade = mix(accent, bright, round(phase * 12) / 12)
            if shade != last_written:
                border["tile_focus"] = shade
                write_border(border)
                last_written = shade
            time.sleep(max(0.1, args.interval))
    finally:
        if last_written is not None:
            border["tile_focus"] = accent
            write_border(border)
    return 0


if __name__ == "__main__":
    sys.exit(main())
