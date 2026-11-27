#!/usr/bin/env bash
set -euo pipefail

RICE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
STATE_DIR="$CONFIG_HOME/nocturne"
DATA_DIR="$HOME/.local/share/nocturne"
BIN_DIR="$HOME/.local/bin"
BACKUP_BASE="$CONFIG_HOME/instantwm-rice-backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_ROOT=""

LAUNCHER_REPO="${LAUNCHER_REPO:-https://github.com/aavren/nocturne-launcher.git}"
LAUNCHER_SRC="${LAUNCHER_SRC:-$HOME/nocturne-launcher}"
LAUNCHER_CACHE="${LAUNCHER_CACHE:-$HOME/.local/share/nocturne-launcher-src}"

DRY_RUN=0
NO_WALLPAPER=0
NO_BACKUP=0
NO_LAUNCHER=0

info() { printf '\033[1;34m::\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!\033[0m %s\n' "$*" >&2; }
fail() { printf '\033[1;31mx\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
nocturne-dots installer

Usage: ./install.sh [options]

Options:
  -h, --help             Show this help
  -n, --dry-run          Preview without changing files
      --no-wallpaper     Keep the current wallpaper
      --no-backup        Do not back up replaced configs
      --no-launcher      Skip building/installing the Rust launcher
      --prefix DIR       Binary directory (default: ~/.local/bin)
      --launcher-src DIR Build launcher from this local checkout

Environment:
  LAUNCHER_REPO          Launcher git URL (default: aavren/nocturne-launcher)
  LAUNCHER_CACHE         Clone cache (default: ~/.local/share/nocturne-launcher-src)

Super+d opens nocturne-launcher after install.
Undo with: ./uninstall.sh
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    -n|--dry-run) DRY_RUN=1; shift ;;
    --no-wallpaper) NO_WALLPAPER=1; shift ;;
    --no-backup) NO_BACKUP=1; shift ;;
    --no-launcher) NO_LAUNCHER=1; shift ;;
    --prefix)
      [[ $# -ge 2 ]] || fail "--prefix needs a directory"
      BIN_DIR="$2"; shift 2 ;;
    --launcher-src)
      [[ $# -ge 2 ]] || fail "--launcher-src needs a directory"
      LAUNCHER_SRC="$2"; shift 2 ;;
    *) fail "unknown option: $1" ;;
  esac
done

prepare_backup() {
  (( NO_BACKUP )) && return 0
  if [[ -d "$BACKUP_BASE" ]]; then
    local oldest
    oldest="$(find "$BACKUP_BASE" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort | head -n 1)"
    if [[ -n "$oldest" ]]; then
      BACKUP_ROOT="$oldest"
      info "reusing backup $BACKUP_ROOT"
      return 0
    fi
  fi
  BACKUP_ROOT="$BACKUP_BASE/$STAMP"
  (( DRY_RUN )) || mkdir -p "$BACKUP_ROOT"
}

backup() {
  local file="$1"
  (( NO_BACKUP )) && return 0
  [[ -e "$file" ]] || return 0
  local dest="$BACKUP_ROOT/${file#$HOME/}"
  [[ -e "$dest" ]] && return 0
  (( DRY_RUN )) && { info "would back up $file"; return 0; }
  mkdir -p "$(dirname "$dest")"
  cp -a -- "$file" "$dest"
}

copy_file() {
  local src="$RICE_DIR/$1"
  local dest="$HOME/$2"
  [[ -f "$src" ]] || { warn "missing rice file: $src"; return 0; }
  (( DRY_RUN )) && { info "would install $dest"; return 0; }
  backup "$dest"
  mkdir -p "$(dirname "$dest")"
  cp -f -- "$src" "$dest"
}

install_launcher() {
  (( NO_LAUNCHER )) && { info "skipping launcher (--no-launcher)"; return 0; }

  local source_dir="$LAUNCHER_SRC"
  if [[ ! -f "$source_dir/Cargo.toml" ]]; then
    if [[ -f "$LAUNCHER_CACHE/Cargo.toml" ]]; then
      source_dir="$LAUNCHER_CACHE"
    elif command -v git >/dev/null 2>&1; then
      (( DRY_RUN )) && {
        info "would clone $LAUNCHER_REPO into $LAUNCHER_CACHE"
        info "would build and install nocturne-launcher into $BIN_DIR"
        return 0
      }
      info "fetching nocturne-launcher"
      rm -rf -- "$LAUNCHER_CACHE"
      if git clone --depth 1 "$LAUNCHER_REPO" "$LAUNCHER_CACHE"; then
        source_dir="$LAUNCHER_CACHE"
      else
        warn "could not fetch launcher; keeping any installed binary"
        return 0
      fi
    else
      warn "git is missing and no local launcher checkout was found"
      return 0
    fi
  fi

  if ! command -v cargo >/dev/null 2>&1; then
    warn "cargo is missing; keeping any installed launcher binary"
    return 0
  fi
  if ! command -v pkg-config >/dev/null 2>&1 || ! pkg-config --exists gtk+-3.0; then
    warn "GTK3 development files are missing; keeping any installed launcher binary"
    return 0
  fi

  (( DRY_RUN )) && {
    info "would build $source_dir and install nocturne-launcher into $BIN_DIR"
    return 0
  }

  info "building nocturne-launcher from $source_dir"
  if cargo build --release --manifest-path "$source_dir/Cargo.toml"; then
    mkdir -p "$BIN_DIR"
    install -m 755 "$source_dir/target/release/nocturne-launcher" "$BIN_DIR/nocturne-launcher"
    ok "installed Rust nocturne-launcher"
  else
    warn "launcher build failed; keeping any installed binary"
  fi
}

info "installing nocturne dots into $DATA_DIR"
(( DRY_RUN )) && info "dry run — no files will be changed"
prepare_backup

if (( DRY_RUN )); then
  info "would sync rice data to $DATA_DIR"
  info "would create CLI wrappers in $BIN_DIR"
else
  rm -rf -- "$DATA_DIR"
  mkdir -p "$DATA_DIR" "$BIN_DIR" "$STATE_DIR"
  cp -a -- "$RICE_DIR/." "$DATA_DIR/"
  for name in nocturne nocturne-status nocturne-info nocturne-palette nocturne-wallpaper nocturne-pulse; do
    ln -sfn -- "$DATA_DIR/scripts/$name.py" "$BIN_DIR/$name"
  done
  chmod +x "$DATA_DIR/scripts/"*.py
  ok "installed rice data and CLI wrappers"
fi

for path in \
  .config/instantwm/colors.toml \
  .config/waybar/colors.css \
  .config/kitty/current-theme.conf \
  .config/alacritty/nocturne.toml \
  .config/dunst/dunstrc \
  .config/rofi/nocturne.rasi \
  .config/fuzzel/nocturne.ini \
  .config/hypr/themes/nocturne.lua \
  .Xresources \
  .config/instant/settings.toml
do
  backup "$HOME/$path"
done

copy_file config/instantwm/config.toml .config/instantwm/config.toml
copy_file config/waybar/config.jsonc .config/waybar/config.jsonc
copy_file config/waybar/style.css .config/waybar/style.css
copy_file config/waybar/instantos.svg .config/waybar/instantos.svg
copy_file config/waybar/temperature.sh .config/waybar/temperature.sh
copy_file config/rofi/config.rasi .config/rofi/config.rasi
copy_file config/fuzzel/fuzzel.ini .config/fuzzel/fuzzel.ini
copy_file config/starship.toml .config/starship.toml
copy_file config/nocturne/config.json .config/nocturne/config.json
copy_file config/nocturne/launcher.json .config/nocturne/launcher.json

install_launcher

if (( ! DRY_RUN )); then
  daemon="$DATA_DIR/scripts/nocturne-status.py"
  launcher_bin="$BIN_DIR/nocturne-launcher"
  if [[ ! -x "$launcher_bin" ]] && command -v fuzzel >/dev/null 2>&1; then
    launcher_bin="$(command -v fuzzel)"
  fi
  sed -i "s|^exec_once = \[\]|exec_once = [\"$daemon\"]|" "$CONFIG_HOME/instantwm/config.toml"
  sed -i "s|@LAUNCHER_BIN@|$launcher_bin|g" "$CONFIG_HOME/instantwm/config.toml"

  if [[ -f "$CONFIG_HOME/alacritty/alacritty.toml" ]] && grep -q 'general.import' "$CONFIG_HOME/alacritty/alacritty.toml"; then
    backup "$CONFIG_HOME/alacritty/alacritty.toml"
    sed -i -E 's#"~/\.config/alacritty/[^"]+\.toml"#"~/.config/alacritty/nocturne.toml"#' \
      "$CONFIG_HOME/alacritty/alacritty.toml"
  fi
  rm -f -- "$CONFIG_HOME/alacritty/nord.toml" "$CONFIG_HOME/rofi/nord.rasi" \
    "$CONFIG_HOME/fuzzel/nord.ini" "$CONFIG_HOME/hypr/themes/nord.lua"

  chmod +x "$CONFIG_HOME/waybar/temperature.sh" 2>/dev/null || true
  python3 "$DATA_DIR/scripts/nocturne-palette.py" sync >/dev/null
  ok "rendered themed configs from the muted dark palette"
else
  info "would render themed configs from the muted dark palette"
fi

if (( NO_WALLPAPER )); then
  info "skipping wallpaper (--no-wallpaper)"
elif (( DRY_RUN )); then
  info "would generate and apply a color-graded wallpaper"
else
  if python3 "$DATA_DIR/scripts/nocturne-wallpaper.py" --variant "$(cat "$STATE_DIR/variant" 2>/dev/null || echo nord)" --set >/dev/null; then
    ok "applied color-graded wallpaper"
  else
    warn "wallpaper processing failed; falling back to the original"
    mkdir -p "$HOME/.local/share/instant/wallpaper"
    cp -f -- "$RICE_DIR/wallpaper.png" "$HOME/.local/share/instant/wallpaper/nocturne.png"
    if command -v ins >/dev/null 2>&1; then
      ins wallpaper set "$HOME/.local/share/instant/wallpaper/nocturne.png" >/dev/null 2>&1 || true
    fi
  fi
fi

if (( ! DRY_RUN )); then
  python3 "$DATA_DIR/scripts/nocturne.py" stop >/dev/null
  if command -v instantwmctl >/dev/null 2>&1; then
    instantwmctl reload >/dev/null 2>&1 && ok "reloaded instantWM" || true
  fi
  python3 "$DATA_DIR/scripts/nocturne.py" start
  if [[ -n "${DISPLAY:-}" ]] && command -v xrdb >/dev/null 2>&1; then
    xrdb -merge "$HOME/.Xresources" >/dev/null 2>&1 || true
  fi
fi

printf '\n'
if (( DRY_RUN )); then
  info "dry run complete — nothing was changed"
else
  ok "nocturne dots installed. Super+d opens nocturne-launcher."
  ok "run 'nocturne themes' and 'nocturne info' to control and inspect the rice"
  [[ ":$PATH:" != *":$BIN_DIR:"* ]] && info "add $BIN_DIR to PATH to use the nocturne commands" || true
  [[ -n "$BACKUP_ROOT" ]] && info "backups: $BACKUP_ROOT"
fi
