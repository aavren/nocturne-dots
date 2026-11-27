#!/usr/bin/env python3
"""nocturne-palette — regenerate the whole rice from one palette.

Usage:
  nocturne-palette.py list
  nocturne-palette.py current
  nocturne-palette.py switch <variant>
  nocturne-palette.py sync          (re-render current variant)

The rice ships muted nocturne configs. Switching variants rewrites every color
in them by hex substitution, so new components only need base hex values.
"""

import argparse
import json
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

RICE_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = RICE_DIR / "config"
CONFIG_HOME = Path.home() / ".config"
STATE_DIR = CONFIG_HOME / "nocturne"
VARIANT_FILE = STATE_DIR / "variant"
PALETTE_FILE = STATE_DIR / "palette.json"
SETTINGS_FILE = CONFIG_HOME / "instant" / "settings.toml"

ROLES = {
    "base": "#2B303B", "mantle": "#232832", "crust": "#1C2028",
    "surface0": "#353B47", "surface1": "#414957", "surface2": "#4D5665",
    "minimized": "#5D6675", "deep": "#5E7391", "deep_hover": "#7388A5",
    "overlay_dim": "#7C8798", "blue": "#829AB5", "accent": "#9BB4C7",
    "overlay": "#98A3B3", "teal": "#8FAFA8", "teal_hover": "#A5C1BA",
    "green": "#A5B99C", "accent_hover": "#B6CBD9", "subtext_dim": "#AAB4C1",
    "magenta": "#A693AE", "green_hover": "#BCCDB4", "red": "#B8838A",
    "red_hover": "#C9999F", "orange": "#C29A80", "subtext": "#C8CFD8",
    "orange_hover": "#D2AE95", "subtext_bright": "#DCE1E8",
    "yellow": "#CDBB93", "text": "#E6EAF0", "yellow_hover": "#DCCDA9",
}

VARIANTS = {
    "nord": dict(ROLES),
    "frost": {
        "base": "#26313C", "mantle": "#1F2933", "crust": "#19222B",
        "surface0": "#313E4A", "surface1": "#3C4A57", "surface2": "#495865",
        "minimized": "#5A6B79", "deep": "#587D9B", "deep_hover": "#7092AC",
        "overlay_dim": "#7C8F9F", "blue": "#7F9EB8", "accent": "#9DBBCD",
        "overlay": "#9AABBA", "teal": "#8FB4B6", "teal_hover": "#A6C7C9",
        "green": "#A3BCAE", "accent_hover": "#B7D0DC", "subtext_dim": "#AABCC9",
        "magenta": "#A79CB8", "green_hover": "#BCD0C4", "red": "#B98A92",
        "red_hover": "#C9A1A8", "orange": "#C29D88", "subtext": "#CAD7E0",
        "orange_hover": "#D2B19E", "subtext_bright": "#DEE7ED",
        "yellow": "#CDBE9E", "text": "#E8EFF4", "yellow_hover": "#DCD0B3",
    },
    "aurora": {
        "base": "#27332C", "mantle": "#202A24", "crust": "#191F1B",
        "surface0": "#334036", "surface1": "#3F4D42", "surface2": "#4C5B4F",
        "minimized": "#5D6F61", "deep": "#5E856E", "deep_hover": "#769B82",
        "overlay_dim": "#819488", "blue": "#88A794", "accent": "#A2BFA9",
        "overlay": "#9CAE9E", "teal": "#8FB5A5", "teal_hover": "#A6C9BA",
        "green": "#A8BE9B", "accent_hover": "#B9D2BF", "subtext_dim": "#AABBAE",
        "magenta": "#A99BB4", "green_hover": "#C0CFB5", "red": "#B78D8C",
        "red_hover": "#C8A3A1", "orange": "#C2A086", "subtext": "#C9D8CC",
        "orange_hover": "#D2B49D", "subtext_bright": "#DDE8DF",
        "yellow": "#CBBB95", "text": "#E7F0E8", "yellow_hover": "#DCCFAC",
    },
    "ember": {
        "base": "#302A31", "mantle": "#28232A", "crust": "#201C22",
        "surface0": "#3B333C", "surface1": "#473E48", "surface2": "#554A55",
        "minimized": "#695B68", "deep": "#846C86", "deep_hover": "#9B839D",
        "overlay_dim": "#8F7F8E", "blue": "#A38FA6", "accent": "#BCA7B9",
        "overlay": "#A798A6", "teal": "#97B0A6", "teal_hover": "#AEC5BB",
        "green": "#A9B99B", "accent_hover": "#D0BFD0", "subtext_dim": "#B7A8B5",
        "magenta": "#B79AAA", "green_hover": "#C1CFB3", "red": "#BE8B91",
        "red_hover": "#CDA3A8", "orange": "#C79E85", "subtext": "#D6CAD4",
        "orange_hover": "#D8B69F", "subtext_bright": "#E6DBE4",
        "yellow": "#CFBC9A", "text": "#EFE7EC", "yellow_hover": "#DED0AF",
    },
}

FILES = {
    "instantwm/colors.toml": "instantwm/colors.toml",
    "waybar/colors.css": "waybar/colors.css",
    "kitty/current-theme.conf": "kitty/current-theme.conf",
    "alacritty/nocturne.toml": "alacritty/nocturne.toml",
    "dunst/dunstrc": "dunst/dunstrc",
    "rofi/nocturne.rasi": "rofi/nocturne.rasi",
    "fuzzel/nocturne.ini": "fuzzel/nocturne.ini",
    "hypr/nocturne.lua": "hypr/themes/nocturne.lua",
    "Xresources": "Xresources",
}
HOME_FILES = {"Xresources": ".Xresources"}


def current_variant():
    try:
        value = VARIANT_FILE.read_text().strip()
    except OSError:
        return "nord"
    return value if value in VARIANTS else "nord"


def substitution(variant):
    palette = VARIANTS[variant]
    return {ROLES[role].lower(): palette[role].lower() for role in ROLES}


def recolor(text, mapping):
    pattern = re.compile(r"#[0-9a-fA-F]{6}\b")
    return pattern.sub(lambda match: mapping.get(match.group(0).lower(), match.group(0)), text)


def recolor_rgba(text, mapping):
    pattern = re.compile(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)%\s*\)")

    def replace(match):
        red, green, blue, alpha = (int(match.group(index)) for index in range(1, 5))
        key = "#%02X%02X%02X" % (red, green, blue)
        value = mapping.get(key.lower(), key[1:]).lstrip("#")
        return "rgba(%d, %d, %d, %s%%)" % (
            int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha
        )

    return pattern.sub(replace, text)


def recolor_bare(text, mapping):
    pattern = re.compile(r"\b([0-9a-fA-F]{6})([0-9a-fA-F]{2})\b|\b([0-9a-fA-F]{6})\b")

    def replace(match):
        value = match.group(1) or match.group(3)
        alpha = match.group(2) or ""
        mapped = mapping.get("#" + value.lower(), "#" + value).lstrip("#")
        return mapped + alpha

    return pattern.sub(replace, text)


def write_palette(variant):
    palette = VARIANTS[variant]
    payload = {
        "variant": variant,
        "base": palette["base"], "surface0": palette["surface0"],
        "surface1": palette["surface1"], "surface2": palette["surface2"],
        "overlay0": palette["overlay_dim"], "text": palette["text"],
        "subtext": palette["subtext"], "blue": palette["blue"],
        "cyan": palette["accent"], "teal": palette["teal"],
        "green": palette["green"], "yellow": palette["yellow"],
        "orange": palette["orange"], "red": palette["red"],
        "magenta": palette["magenta"],
    }
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PALETTE_FILE.write_text(json.dumps(payload, indent=2) + "\n")
    VARIANT_FILE.write_text(variant + "\n")


def update_settings(palette):
    if not SETTINGS_FILE.exists():
        return
    text = SETTINGS_FILE.read_text()
    text = re.sub(r"^wallpaper_bg_color = .*$", f'wallpaper_bg_color = "{palette["base"]}"',
                  text, flags=re.M)
    text = re.sub(r"^wallpaper_fg_color = .*$", f'wallpaper_fg_color = "{palette["text"]}"',
                  text, flags=re.M)
    SETTINGS_FILE.write_text(text)


def restart_services():
    if shutil.which("instantwmctl"):
        subprocess.run(["instantwmctl", "reload"], capture_output=True, check=False)
    result = subprocess.run(["pgrep", "-x", "dunst"], capture_output=True, check=False)
    if result.returncode == 0:
        subprocess.run(["pkill", "-x", "dunst"], capture_output=True, check=False)
        subprocess.Popen(["dunst"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render(variant):
    mapping = substitution(variant)
    for relative, destination in FILES.items():
        source = TEMPLATE_DIR / relative
        if not source.exists():
            print(f"palette: missing template {source}", file=sys.stderr)
            continue
        target = Path.home() / HOME_FILES[relative] if relative in HOME_FILES else CONFIG_HOME / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text()
        if relative.endswith(".rasi"):
            text = recolor_rgba(text, mapping)
        elif relative.endswith((".ini", ".lua")):
            text = recolor_bare(text, mapping)
        target.write_text(recolor(text, mapping))
    write_palette(variant)
    update_settings(VARIANTS[variant])
    restart_services()
    print(f"nocturne: {variant} applied to all components")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["list", "current", "switch", "sync"])
    parser.add_argument("variant", nargs="?", choices=sorted(VARIANTS))
    args = parser.parse_args()

    if args.command == "list":
        active = current_variant()
        for name in sorted(VARIANTS):
            print(f"{'*' if name == active else ' '} {name:<8} "
                  f"{VARIANTS[name]['accent']} {VARIANTS[name]['base']}")
        return 0
    if args.command == "current":
        print(current_variant())
        return 0
    if args.command == "switch" and not args.variant:
        parser.error("switch requires a variant name")
    render(args.variant if args.command == "switch" else current_variant())
    return 0


if __name__ == "__main__":
    sys.exit(main())
