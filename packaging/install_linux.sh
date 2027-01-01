#!/usr/bin/env bash
# Install toolanim on Linux from this folder (a clone of the repository or an unpacked release):
#
#     bash packaging/install_linux.sh
#
# Makes a Python virtual environment in .venv with the tested package versions, a "toolanim" command in
# ~/.local/bin and an entry in the applications menu. To update: git pull (or unpack the new release over this
# folder) and run this script again. To uninstall: bash packaging/install_linux.sh --uninstall
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/256x256/apps"

if [ "${1:-}" = "--uninstall" ]; then
    rm -f "$BIN/toolanim" "$APPS/toolanim.desktop" "$ICONS/toolanim.png"
    rm -rf "$ROOT/.venv"
    echo "toolanim removed (your scenes and settings are kept)."
    exit 0
fi

# Python 3.11 or newer (3.13 is the tested one)
PY=""
for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
        PY="$(command -v "$c")"; break
    fi
done
if [ -z "$PY" ]; then
    echo "toolanim needs Python 3.11 or newer (3.13 recommended)."
    echo "  Ubuntu/Debian: sudo apt install python3 python3-venv     Fedora: sudo dnf install python3"
    exit 1
fi
if ! "$PY" -c 'import venv, ensurepip' >/dev/null 2>&1; then
    echo "Python's venv module is missing.  Ubuntu/Debian: sudo apt install python3-venv"
    exit 1
fi
echo "Using $("$PY" --version) at $PY"

if [ ! -x "$ROOT/.venv/bin/python" ]; then
    "$PY" -m venv "$ROOT/.venv"
fi
"$ROOT/.venv/bin/python" -m pip install --upgrade pip
"$ROOT/.venv/bin/python" -m pip install -r "$ROOT/requirements.txt"

# The Rust module (native/): from the release package, or built here when Rust is installed, or downloaded from the
# release of this version. Without it toolanim works the same, only slower.
VPY="$ROOT/.venv/bin/python"
native_ok() { "$VPY" "$ROOT/tests/test_native.py" --need >/dev/null 2>&1; }
native_from() { "$VPY" -m pip install --quiet --force-reinstall --no-deps "$1" >/dev/null 2>&1 && native_ok; }
install_native() {
    local whl ver
    for whl in "$ROOT"/native/wheels/*.whl; do
        if [ -f "$whl" ] && native_from "$whl"; then return 0; fi
    done
    if command -v cargo >/dev/null 2>&1 && native_from "$ROOT/native"; then return 0; fi
    ver="$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$ROOT/ritmo/__init__.py")"
    whl="toolanim_native-$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/native/pyproject.toml")-cp311-abi3-manylinux2014_$(uname -m).manylinux_2_17_$(uname -m).whl"
    native_from "https://github.com/gnzlf/ritmo/releases/download/v$ver/$whl"
}
echo "Installing the Rust module..."
if install_native; then
    echo "Rust module: on"
else
    "$VPY" -m pip uninstall --quiet -y toolanim_native >/dev/null 2>&1 || true
    echo "Rust module: not available here, toolanim uses its Python code (slower)."
    echo "  To build it: install Rust (https://rustup.rs) and run this script again."
fi

mkdir -p "$BIN" "$APPS" "$ICONS"
cat > "$BIN/toolanim" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$ROOT/.venv/bin/python" -m ritmo "\$@"
EOF
chmod +x "$BIN/toolanim"

( cd "$ROOT" && QT_QPA_PLATFORM=offscreen "$ROOT/.venv/bin/python" -c "
import sys; sys.path.insert(0, 'packaging'); import build
p = sys.argv[1]; build.make_icon(p[:-4] + '.ico'); import os; os.remove(p[:-4] + '.ico')" "$ICONS/toolanim.png" ) || true

cat > "$APPS/toolanim.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=toolanim
Comment=3D character animation
Exec=$BIN/toolanim %f
Icon=toolanim
Terminal=false
Categories=Graphics;3DGraphics;
MimeType=application/x-toolanim;
EOF
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

# Qt's window system plugin needs a few system libraries that some distributions leave out
if command -v ldconfig >/dev/null 2>&1 && ! ldconfig -p | grep libxcb-cursor >/dev/null; then
    echo
    echo "Note: if toolanim does not open, install Qt's system libraries:"
    echo "  Ubuntu/Debian: sudo apt install libxcb-cursor0 libgl1 libegl1"
    echo "  Fedora:        sudo dnf install xcb-util-cursor mesa-libGL mesa-libEGL"
fi

echo
echo "toolanim is installed. Open it from the applications menu, or run: toolanim"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "(add $BIN to your PATH to use the toolanim command)";; esac
