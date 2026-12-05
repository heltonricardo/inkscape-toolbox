#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$ROOT/extensions"
ALL_NAMES=(connected_groups fill_holes smart_nesting)
LABELS=("Group Touching Objects" "Fill Holes + White Outline" "Smart Nesting")

NATIVE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/inkscape/extensions"
FLATPAK_DIR="$HOME/.var/app/org.inkscape.Inkscape/config/inkscape/extensions"
SNAP_DIR="$HOME/snap/inkscape/current/.config/inkscape/extensions"

UNINSTALL=0
LINK=0
THEME=0
INTERACTIVE=0
NAMES=("${ALL_NAMES[@]}")
TARGETS=()

usage() {
    cat <<'USAGE'
Usage: ./install.sh [options]

Run without options for an interactive menu.

  --native       target the native/AppImage Inkscape
  --flatpak      target the Flatpak Inkscape
  --snap         target the Snap Inkscape
  --theme        also install the auto dark/light theme service
  --link         symlink instead of copying
  --uninstall    remove instead of install
  -h, --help     show this help
USAGE
}

if [[ $# -eq 0 ]]; then
    INTERACTIVE=1
fi

for arg in "$@"; do
    case "$arg" in
        --native) TARGETS+=("$NATIVE_DIR") ;;
        --flatpak) TARGETS+=("$FLATPAK_DIR") ;;
        --snap) TARGETS+=("$SNAP_DIR") ;;
        --theme) THEME=1 ;;
        --link) LINK=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $arg"; usage; exit 1 ;;
    esac
done

if [[ $INTERACTIVE -eq 1 ]]; then
    echo "Inkscape Toolbox"
    echo
    echo "  1) Everything (3 extensions + auto theme)"
    for i in "${!LABELS[@]}"; do
        echo "  $((i + 2))) ${LABELS[$i]}"
    done
    echo "  5) Auto theme (dark/light sync)"
    echo "  6) Uninstall everything"
    echo
    read -rp "Choose one or more (e.g. 2,4) [1]: " ans < /dev/tty
    ans="${ans:-1}"
    ans="${ans//,/ }"
    NAMES=()
    for a in $ans; do
        case "$a" in
            1) NAMES=("${ALL_NAMES[@]}"); THEME=1 ;;
            2) NAMES+=("${ALL_NAMES[0]}") ;;
            3) NAMES+=("${ALL_NAMES[1]}") ;;
            4) NAMES+=("${ALL_NAMES[2]}") ;;
            5) THEME=1 ;;
            6) NAMES=("${ALL_NAMES[@]}"); THEME=1; UNINSTALL=1 ;;
            *) echo "Invalid choice: $a"; exit 1 ;;
        esac
    done
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
    if command -v inkscape >/dev/null 2>&1 || [[ -d "$HOME/.config/inkscape" ]]; then
        TARGETS+=("$NATIVE_DIR")
    fi
    if command -v flatpak >/dev/null 2>&1 && flatpak info org.inkscape.Inkscape >/dev/null 2>&1; then
        TARGETS+=("$FLATPAK_DIR")
    fi
    if command -v snap >/dev/null 2>&1 && snap list inkscape >/dev/null 2>&1; then
        TARGETS+=("$SNAP_DIR")
    fi
fi

if [[ ${#NAMES[@]} -gt 0 && ${#TARGETS[@]} -eq 0 ]]; then
    echo "No Inkscape installation detected. Use --native, --flatpak or --snap."
    exit 1
fi

install_to() {
    local dir="$1" n ext
    mkdir -p "$dir"
    for n in "${NAMES[@]}"; do
        for ext in inx py; do
            rm -f "$dir/$n.$ext"
            if [[ $LINK -eq 1 ]]; then
                ln -s "$SRC/$n.$ext" "$dir/$n.$ext"
            else
                install -m 644 "$SRC/$n.$ext" "$dir/$n.$ext"
            fi
        done
    done
    echo "Installed to $dir"
}

remove_from() {
    local dir="$1" n
    for n in "${NAMES[@]}"; do
        rm -f "$dir/$n.inx" "$dir/$n.py"
    done
    echo "Removed from $dir"
}

for t in "${TARGETS[@]}"; do
    if [[ $UNINSTALL -eq 1 ]]; then
        remove_from "$t"
    elif [[ ${#NAMES[@]} -gt 0 ]]; then
        install_to "$t"
    fi
done

if [[ $THEME -eq 1 ]]; then
    if [[ $UNINSTALL -eq 1 ]]; then
        bash "$ROOT/autotheme/install.sh" --uninstall
    else
        bash "$ROOT/autotheme/install.sh"
    fi
fi

if [[ $UNINSTALL -eq 0 && ${#NAMES[@]} -gt 0 ]]; then
    for t in "${TARGETS[@]}"; do
        if [[ "$t" == "$NATIVE_DIR" ]] && ! python3 -c "import numpy" >/dev/null 2>&1; then
            echo "Warning: python3-numpy is missing (required by Smart Nesting)."
            echo "  Debian/Ubuntu: sudo apt install python3-numpy python3-gi"
            echo "  Fedora:        sudo dnf install python3-numpy python3-gobject"
            echo "  Arch:          sudo pacman -S python-numpy python-gobject"
            break
        fi
    done
    echo "Restart Inkscape to load the extensions."
fi
