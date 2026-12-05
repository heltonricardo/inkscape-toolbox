#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HOME/.local/bin/inkscape-autotheme"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/inkscape-autotheme.service"

if [[ "${1:-}" == "--uninstall" ]]; then
    systemctl --user disable --now inkscape-autotheme.service 2>/dev/null || true
    rm -f "$BIN" "$UNIT" "$HOME/.config/inkscape-autotheme.conf"
    systemctl --user daemon-reload
    echo "Autotheme removed."
    exit 0
fi

command -v gdbus >/dev/null || { echo "gdbus not found (install libglib2.0-bin / glib2)."; exit 1; }
command -v systemctl >/dev/null || { echo "systemd not found."; exit 1; }

mkdir -p "$HOME/.local/bin" "$UNIT_DIR"
install -m 755 "$HERE/inkscape-autotheme" "$BIN"
install -m 644 "$HERE/inkscape-autotheme.service" "$UNIT"
rm -f "$HOME/.config/inkscape-autotheme.conf"

systemctl --user daemon-reload
systemctl --user enable --now inkscape-autotheme.service
systemctl --user restart inkscape-autotheme.service
echo "Autotheme installed and running."
