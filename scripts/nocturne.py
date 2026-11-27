#!/usr/bin/env python3
"""nocturne — one command to drive the whole rice."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
STATE_DIR = Path.home() / ".config/nocturne"
PID_DIR = STATE_DIR / "pids"
VARIANT_FILE = STATE_DIR / "variant"
LOG_DIR = Path.home() / ".local/share/nocturne"

PATTERNS = {
    "status": "nocturne-[s]tatus.py",
    "pulse": "nocturne-[p]ulse.py",
}


def call(script, *arguments):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *arguments], check=False).returncode


def current():
    try:
        return VARIANT_FILE.read_text().strip() or "nord"
    except OSError:
        return "nord"


def find_pid(name):
    result = subprocess.run(["pgrep", "-f", PATTERNS[name]], capture_output=True, text=True, check=False)
    for value in result.stdout.split():
        pid = int(value)
        if pid != os.getpid():
            return pid
    return None


def launch(name, script, log_name):
    if find_pid(name):
        print(f"nocturne: {name} already running")
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    PID_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / log_name, "ab") as log:
        process = subprocess.Popen(
            [sys.executable, str(SCRIPTS / script)],
            stdout=log, stderr=log, start_new_session=True,
        )
    (PID_DIR / f"{name}.pid").write_text(str(process.pid))
    print(f"nocturne: {name} daemon started")


def stop_process(name, label):
    pid = find_pid(name)
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            if not find_pid(name):
                break
            time.sleep(0.1)
        if find_pid(name):
            os.kill(pid, signal.SIGKILL)
    (PID_DIR / f"{name}.pid").unlink(missing_ok=True)
    print(f"nocturne: {label} stopped")


def main():
    parser = argparse.ArgumentParser(
        description="nocturne rice control center",
        epilog=(
            "examples:\n"
            "  nocturne theme aurora     switch the entire rice palette\n"
            "  nocturne info             show themed system info\n"
            "  nocturne status           preview one status-bar frame\n"
            "  nocturne launcher         open the themed application launcher\n"
            "  nocturne pulse            optional breathing border animation\n"
            "  nocturne wallpaper        regenerate and apply the graded wallpaper"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command",
        choices=[
            "theme", "themes", "info", "status", "start", "stop", "wallpaper",
            "restart", "pulse", "no-pulse", "launcher",
        ],
        help="action to perform",
    )
    parser.add_argument("variant", nargs="?", help="palette name for 'theme'")
    args = parser.parse_args()

    if args.command == "themes":
        return call("nocturne-palette.py", "list")
    if args.command == "info":
        return call("nocturne-info.py")
    if args.command == "launcher":
        binary = shutil.which("nocturne-launcher")
        if not binary:
            print("nocturne: launcher is not installed", file=sys.stderr)
            return 1
        return subprocess.run([binary], check=False).returncode
    if args.command == "status":
        return call("nocturne-status.py", "--once")
    if args.command == "start":
        launch("status", "nocturne-status.py", "status.log")
        return 0
    if args.command == "stop":
        stop_process("status", "status daemon")
        stop_process("pulse", "border pulse")
        return 0
    if args.command == "pulse":
        launch("pulse", "nocturne-pulse.py", "pulse.log")
        return 0
    if args.command == "no-pulse":
        stop_process("pulse", "border pulse")
        return 0
    if args.command == "wallpaper":
        return call("nocturne-wallpaper.py", "--variant", current(), "--set")
    if args.command == "restart":
        stop_process("status", "status daemon")
        stop_process("pulse", "border pulse")
        launch("status", "nocturne-status.py", "status.log")
        return 0
    if args.command == "theme":
        if not args.variant:
            return call("nocturne-palette.py", "list")
        code = call("nocturne-palette.py", "switch", args.variant)
        if code:
            return code
        return call("nocturne-wallpaper.py", "--variant", args.variant, "--set")
    return 1


if __name__ == "__main__":
    sys.exit(main())
