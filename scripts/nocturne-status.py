#!/usr/bin/env python3
"""nocturne-status — a rich status feed for instantWM's native status bar.

Streams i3status-style JSON blocks to `instantwmctl update-status -`.
No third-party Python modules required.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path.home()
CONFIG_PATH = HOME / ".config/nocturne/config.json"
PALETTE_PATH = HOME / ".config/nocturne/palette.json"

DEFAULT_CONFIG = {
    "interval": 1.0,
    "modules": ["media", "cpu", "mem", "temp", "volume", "net", "clock"],
    "weather": {"enabled": False, "latitude": None, "longitude": None},
    "updates_interval": 1800,
    "media_max_length": 32,
}

DEFAULT_PALETTE = {
    "base": "#2B303B", "surface0": "#353B47", "surface1": "#414957",
    "surface2": "#4D5665", "overlay0": "#7C8798", "text": "#E6EAF0",
    "subtext": "#C8CFD8", "blue": "#829AB5", "cyan": "#9BB4C7",
    "teal": "#8FAFA8", "green": "#A5B99C", "yellow": "#CDBB93",
    "orange": "#C29A80", "red": "#B8838A", "magenta": "#A693AE",
}

_cache = {}


def load_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as handle:
            return {**fallback, **json.load(handle)}
    except (OSError, ValueError):
        return dict(fallback)


def run(cmd, timeout=1.0):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def cached(key, ttl, producer, failure_ttl=60):
    now = time.monotonic()
    entry = _cache.get(key)
    if entry and now - entry[0] < entry[2]:
        return entry[1]
    value = producer()
    _cache[key] = (now, value, ttl if value is not None else failure_ttl)
    return value


def block(name, text, color=None, background=None, urgent=False, separator=False):
    item = {
        "name": name,
        "full_text": f" {text} ",
        "separator": separator,
        "separator_block_width": 4,
    }
    if color:
        item["color"] = color
    if background:
        item["background"] = background
    if urgent:
        item["urgent"] = True
    return item


def level_color(pct, palette):
    if pct >= 90:
        return palette["red"]
    if pct >= 75:
        return palette["orange"]
    return palette["subtext"]


def read_cpu():
    with open("/proc/stat", encoding="utf-8") as handle:
        fields = [float(x) for x in handle.readline().split()[1:8]]
    idle = fields[3] + fields[4]
    total = sum(fields)
    previous = _cache.get("cpu_sample")
    _cache["cpu_sample"] = (idle, total)
    if not previous:
        return 0.0
    delta_idle = idle - previous[0]
    delta_total = total - previous[1]
    if delta_total <= 0:
        return 0.0
    return max(0.0, 100.0 * (1.0 - delta_idle / delta_total))


def read_memory():
    info = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, value = line.split(":", 1)
            info[key] = float(value.strip().split()[0])
    total = info.get("MemTotal", 1)
    available = info.get("MemAvailable", info.get("MemFree", 0))
    return 100.0 * (1.0 - available / total)


def read_temperature():
    best = None
    for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            value = int(zone.read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        name = (zone.parent / "type").read_text().strip().lower()
        if any(token in name for token in ("cpu", "pkg", "soc", "x86")):
            return value
        best = value if best is None else max(best, value)
    if best is not None:
        return best
    output = run(["sensors", "-u"], timeout=1.5)
    for line in output.splitlines():
        if "temp" in line and "input" in line:
            try:
                return float(line.split(":")[1].strip())
            except (IndexError, ValueError):
                pass
    return None


def read_battery():
    supplies = list(Path("/sys/class/power_supply").glob("BAT*"))
    if not supplies:
        return None
    battery = supplies[0]
    try:
        percent = int((battery / "capacity").read_text().strip())
        status = (battery / "status").read_text().strip().lower()
    except (OSError, ValueError):
        return None
    return percent, status


def read_volume():
    output = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if output:
        muted = "MUTED" in output.upper()
        parts = output.split()
        for index, part in enumerate(parts):
            if part.replace(".", "", 1).isdigit():
                return int(float(part) * 100), muted
    output = run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
    if output and "%" in output:
        values = [int(x.strip("%")) for x in output.split() if x.endswith("%")]
        if values:
            muted = "Mute: yes" in run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
            return max(values), muted
    return None


def read_brightness():
    current = run(["brightnessctl", "g"])
    maximum = run(["brightnessctl", "m"])
    if current.isdigit() and maximum.isdigit() and int(maximum) > 0:
        return int(100 * int(current) / int(maximum))
    for controller in Path("/sys/class/backlight").iterdir():
        try:
            value = int((controller / "brightness").read_text())
            top = int((controller / "max_brightness").read_text())
            return int(100 * value / top)
        except (OSError, ValueError, ZeroDivisionError):
            continue
    return None


def read_network():
    candidates = []
    for interface in Path("/sys/class/net").iterdir():
        if interface.name == "lo":
            continue
        try:
            state = (interface / "operstate").read_text().strip()
        except OSError:
            continue
        if state == "up":
            candidates.append(interface.name)
    if not candidates:
        return None
    name = candidates[0]
    address = run(["ip", "-4", "-o", "addr", "show", name], timeout=1.0)
    if address:
        parts = address.split()
        if len(parts) > 3:
            return f"{name} {parts[3].split('/')[0]}"
    return name


def read_updates(interval):
    def check():
        command = "checkupdates"
        if shutil.which(command):
            return len(run([command], timeout=20).splitlines())
        output = run(["pacman", "-Qu"], timeout=15)
        return len(output.splitlines())
    return cached("updates", interval, check, failure_ttl=120)


def read_weather(config):
    weather = config.get("weather", {})
    if not weather.get("enabled"):
        return None
    lat, lon = weather.get("latitude"), weather.get("longitude")
    if lat is None or lon is None:
        def locate():
            try:
                with urllib.request.urlopen("https://ipapi.co/json/", timeout=4) as response:
                    data = json.load(response)
                return float(data["latitude"]), float(data["longitude"])
            except (OSError, ValueError, KeyError, TypeError):
                return None
        position = cached("location", 86400, locate, failure_ttl=300)
        if not position:
            return None
        lat, lon = position

    def fetch():
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,weather_code"
            "&temperature_unit=celsius"
        )
        try:
            with urllib.request.urlopen(url, timeout=4) as response:
                data = json.load(response)["current"]
            code = data.get("weather_code", 0)
            icon = "☀"
            if code in (1, 2, 3):
                icon = "☁"
            elif 51 <= code <= 67 or 80 <= code <= 82:
                icon = "☂"
            elif 71 <= code <= 77 or 85 <= code <= 86:
                icon = "❄"
            elif code >= 95:
                icon = "⚡"
            return f"{icon} {round(data['temperature_2m'])}°"
        except (OSError, ValueError, KeyError, TypeError):
            return None
    return cached("weather", 900, fetch, failure_ttl=300)


def render(tick, config, palette):
    modules = config.get("modules", DEFAULT_CONFIG["modules"])
    quiet = palette["overlay0"]
    text = palette["subtext"]
    blocks = []

    for name in modules:
        if name == "pulse":
            blocks.append(block("pulse", "·", color=quiet))

        elif name == "media":
            status_line = cached(
                "media", 2,
                lambda: run(
                    ["playerctl", "metadata", "--format", "{{status}}|{{artist}} - {{title}}"],
                    timeout=0.8,
                ),
                failure_ttl=2,
            )
            if not status_line or "|" not in status_line:
                continue
            _, _, title = status_line.partition("|")
            title = title.strip(" -")
            if not title:
                continue
            limit = int(config.get("media_max_length", 32))
            if len(title) > limit:
                title = title[: limit - 1] + "…"
            blocks.append(block("media", f"♫ {title}", color=text))

        elif name == "cpu":
            value = read_cpu()
            blocks.append(block("cpu", f"CPU {value:2.0f}%", color=level_color(value, palette)))

        elif name == "mem":
            value = read_memory()
            blocks.append(block("mem", f"MEM {value:2.0f}%", color=level_color(value, palette)))

        elif name == "temp":
            value = cached("temperature", 10, read_temperature)
            if value is not None:
                blocks.append(block("temp", f"TMP {value:2.0f}°", color=level_color(value, palette)))

        elif name == "battery":
            reading = read_battery()
            if reading:
                percent, status = reading
                label = f"BAT {percent:2}%" if status != "charging" else f"BAT +{percent:2}%"
                color = quiet if status == "charging" else level_color(percent, palette)
                blocks.append(block("battery", label, color=color,
                                    urgent=percent <= 10 and status != "charging"))

        elif name == "volume":
            reading = cached("volume", 3, read_volume)
            if reading:
                percent, muted = reading
                label = "MUTED" if muted else f"VOL {percent:2}%"
                blocks.append(block("volume", label, color=quiet if muted else text))

        elif name == "brightness":
            value = cached("brightness", 5, read_brightness)
            if value is not None:
                blocks.append(block("brightness", f"BL {value:2}%", color=quiet))

        elif name == "net":
            value = cached("network", 5, read_network)
            if value:
                blocks.append(block("network", value, color=quiet))

        elif name == "disk":
            usage = os.statvfs("/")
            total = usage.f_blocks * usage.f_frsize
            free = usage.f_bavail * usage.f_frsize
            percent = 100 * (1 - free / total) if total else 0
            blocks.append(block("disk", f"DSK {percent:2.0f}%", color=level_color(percent, palette)))

        elif name == "updates":
            count = read_updates(int(config.get("updates_interval", 1800)))
            if count:
                blocks.append(block("updates", f"{count} updates", color=quiet))

        elif name == "weather":
            value = read_weather(config)
            if value:
                blocks.append(block("weather", value, color=text))

        elif name == "clock":
            blocks.append(block("clock", time.strftime("%a %d %b %H:%M", time.localtime()),
                                color=palette["text"]))

    return blocks


def spawn_stream():
    return subprocess.Popen(
        ["instantwmctl", "update-status", "-"],
        stdin=subprocess.PIPE, text=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="render one frame and exit")
    parser.add_argument("--interval", type=float, help="override refresh interval")
    args = parser.parse_args()

    config = load_json(CONFIG_PATH, DEFAULT_CONFIG)
    palette = load_json(PALETTE_PATH, DEFAULT_PALETTE)
    interval = args.interval or float(config.get("interval", 1.0))

    if args.once:
        print(json.dumps(render(0, config, palette), ensure_ascii=False))
        return 0

    if not shutil.which("instantwmctl"):
        print("nocturne-status: instantwmctl not found", file=sys.stderr)
        return 1

    render(-1, config, palette)
    stream = spawn_stream()
    tick = 0
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        while running:
            payload = json.dumps(render(tick, config, palette), ensure_ascii=False)
            try:
                stream.stdin.write(payload + "\n")
                stream.stdin.flush()
            except (BrokenPipeError, OSError, AttributeError):
                stream = spawn_stream()
                continue
            tick += 1
            time.sleep(max(0.25, interval))
    finally:
        if stream.stdin:
            stream.stdin.close()
        stream.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
