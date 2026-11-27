#!/usr/bin/env python3
"""nocturne-info — themed terminal intro for the instantWM rice."""

import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

CONFIG_HOME = Path.home() / ".config"
PALETTE_FILE = CONFIG_HOME / "nocturne" / "palette.json"

FALLBACK = {
    "base": "#2B303B", "surface0": "#353B47", "surface2": "#4D5665", "text": "#E6EAF0",
    "subtext": "#C8CFD8", "blue": "#829AB5", "cyan": "#9BB4C7",
    "teal": "#8FAFA8", "green": "#A5B99C", "yellow": "#CDBB93",
    "orange": "#C29A80", "red": "#B8838A", "magenta": "#A693AE",
    "variant": "nord",
}

LOGO = [
    "███╗   ██╗ ██████╗ ██╗   ██╗███████╗████████╗██╗   ██╗███╗   ██╗███████╗███████╗",
    "████╗  ██║██╔═══██╗██║   ██║██╔════╝╚══██╔══╝██║   ██║████╗  ██║██╔════╝██╔════╝",
    "██╔██╗ ██║██║   ██║██║   ██║█████╗     ██║   ██║   ██║██╔██╗ ██║█████╗  ███████╗",
    "██║╚██╗██║██║   ██║██║   ██║██╔══╝     ██║   ██║   ██║██║╚██╗██║██╔══╝  ╚════██║",
    "██║ ╚████║╚██████╔╝╚██████╔╝███████╗   ██║   ╚██████╔╝██║ ╚████║███████╗███████║",
    "╚═╝  ╚═══╝ ╚═════╝  ╚═════╝ ╚══════╝   ╚═╝    ╚═════╝ ╚═╝  ╚═══╝╚══════╝╚══════╝",
]


def rgb(hex_color):
    value = hex_color.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def paint(text, hex_color, bold=False):
    r, g, b = rgb(hex_color)
    prefix = "\x1b[1m" if bold else ""
    return f"{prefix}\x1b[38;2;{r};{g};{b}m{text}\x1b[0m"


def swatches(palette):
    colors = [palette["surface2"], palette["blue"], palette["cyan"], palette["text"]]
    return "".join(paint("████", color) for color in colors)


def run(cmd, timeout=1.5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def info_rows(palette):
    rows = []
    user = os.environ.get("USER", "user")
    rows.append(("user", paint(f"{user}@{socket.gethostname()}", palette["cyan"], True)))

    try:
        release = Path("/etc/os-release").read_text()
        pretty = re.search(r'^PRETTY_NAME="([^"]+)"', release, re.M)
        rows.append(("os", pretty.group(1) if pretty else platform.system()))
    except OSError:
        rows.append(("os", platform.system()))

    rows.append(("kernel", platform.release()))

    theme = run(["instantwmctl", "theme"])
    wm = f"instantWM {theme}" if theme else "instantWM (offline)"
    rows.append(("wm", wm))

    rows.append(("shell", Path(os.environ.get("SHELL", "/bin/sh")).name))
    terminal = os.environ.get("TERM_PROGRAM") or os.environ.get("TERMINAL") or os.environ.get("TERM", "unknown")
    rows.append(("term", terminal))

    uptime = float(Path("/proc/uptime").read_text().split()[0])
    hours, remainder = divmod(int(uptime), 3600)
    minutes = remainder // 60
    rows.append(("uptime", f"{hours}h {minutes}m"))

    model = "unknown"
    with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    rows.append(("cpu", f"{model} ({os.cpu_count()} threads)"))

    fields = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, value = line.split(":", 1)
            fields[key] = int(value.strip().split()[0]) // 1024
    total = fields.get("MemTotal", 1)
    used = total - fields.get("MemAvailable", 0)
    rows.append(("memory", f"{used} MiB / {total} MiB"))

    usage = os.statvfs("/")
    size = (usage.f_blocks * usage.f_frsize) // (1024 ** 3)
    free = (usage.f_bavail * usage.f_frsize) // (1024 ** 3)
    rows.append(("disk", f"{size - free} GiB / {size} GiB (/)"))

    status = run(["instantwmctl", "status"])
    match = re.search(r"Monitors:\s*(\d+)", status)
    rows.append(("monitors", match.group(1) if match else "n/a"))

    settings = CONFIG_HOME / "instant" / "settings.toml"
    wallpaper = "unset"
    if settings.exists():
        match = re.search(r'^wallpaper_path = "([^"]+)"', settings.read_text(), re.M)
        if match:
            wallpaper = Path(match.group(1)).name
    rows.append(("wallpaper", wallpaper))

    rows.append(("palette", f"{palette.get('variant', 'nord')}  {swatches(palette)}"))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--short", action="store_true", help="one-line prompt decoration")
    args = parser.parse_args()

    palette = dict(FALLBACK)
    try:
        palette.update(json.loads(PALETTE_FILE.read_text()))
    except (OSError, ValueError):
        pass

    if args.short:
        print(paint(" nocturne ", palette["base"], True)
              + paint(" ❯ ", palette["cyan"]), end="")
        return 0

    gradient = [palette["blue"], palette["cyan"], palette["teal"],
                palette["green"], palette["subtext"], palette["magenta"]]
    for line, color in zip(LOGO, gradient):
        print(paint(line, color, True))

    print()
    print(paint("─" * 78, palette["surface0"]))
    for label, value in info_rows(palette):
        key = paint(f"{label:>10}", palette["magenta"])
        separator = paint(" :: ", palette["surface2"])
        print(f"{key}{separator}{value}")
    print(paint("─" * 78, palette["surface0"]))
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
