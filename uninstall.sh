#!/usr/bin/env bash
# nocturne — uninstaller: stops the status daemon and restores the
# oldest backup (the state before nocturne was first applied).

set -euo pipefail

CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
BACKUP_BASE="$CONFIG_HOME/instantwm-rice-backups"
DATA_DIR="$HOME/.local/share/nocturne"
STATE_DIR="$CONFIG_HOME/nocturne"
BIN_DIR="$HOME/.local/bin"

info() { printf '\033[1;34m::\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!\033[0m %s\n' "$*" >&2; }

if [[ -f "$DATA_DIR/scripts/nocturne.py" ]]; then
  python3 "$DATA_DIR/scripts/nocturne.py" stop >/dev/null 2>&1 || true
  ok "stopped nocturne daemons"
elif command -v pkill >/dev/null 2>&1; then
  pkill -f 'nocturne-[s]tatus.py' 2>/dev/null || true
  pkill -f 'nocturne-[p]ulse.py' 2>/dev/null || true
  ok "stopped status daemon and border pulse"
fi

for name in nocturne nocturne-status nocturne-info nocturne-palette nocturne-wallpaper nocturne-pulse nocturne-launcher; do
  rm -f -- "$BIN_DIR/$name"
done

if [[ -d "$BACKUP_BASE" ]]; then
  mapfile -t backups < <(find "$BACKUP_BASE" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort)
  if (( ${#backups[@]} > 0 )); then
    oldest="${backups[0]}"
    info "restoring from $oldest"
    while IFS= read -r -d '' file; do
      rel="${file#$oldest/}"
      dest="$HOME/$rel"
      mkdir -p "$(dirname "$dest")"
      cp -a -- "$file" "$dest"
    done < <(find "$oldest" -type f -print0)
    ok "restored pre-nocturne configs"

    for rel in \
      .config/instantwm/config.toml \
      .config/instantwm/colors.toml \
      .config/waybar/colors.css \
      .config/alacritty/nocturne.toml \
      .config/alacritty/nord.toml \
      .config/rofi/nocturne.rasi \
      .config/rofi/nord.rasi \
      .config/fuzzel/nocturne.ini \
      .config/fuzzel/nord.ini \
      .config/hypr/themes/nocturne.lua \
      .config/hypr/themes/nord.lua \
      .local/share/instant/wallpaper/nocturne.png
    do
      [[ -e "$oldest/$rel" ]] && continue
      rm -f -- "$HOME/$rel"
    done
    rm -f -- "$HOME"/.local/share/instant/wallpaper/nocturne-*.jpg
  else
    warn "no backups found; only removing nocturne data"
  fi
else
  warn "no backup directory found; only removing nocturne data"
fi

rm -rf -- "$DATA_DIR" "$STATE_DIR"
[[ -d "$BIN_DIR" ]] && rmdir --ignore-fail-on-non-empty "$BIN_DIR" 2>/dev/null || true

if command -v instantwmctl >/dev/null 2>&1; then
  instantwmctl reload >/dev/null 2>&1 && ok "reloaded instantWM" || true
fi
ok "nocturne removed"
