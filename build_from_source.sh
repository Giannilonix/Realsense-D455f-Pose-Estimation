#!/bin/bash
# ============================================================
#  build_from_source.sh
#  Compila pyrealsense2 da sorgente realsenseai/librealsense
#  per macOS Apple Silicon con Python 3.13
#
#  Uso: bash build_from_source.sh
#  Tempo stimato: 15-30 minuti
# ============================================================
set -e

echo "=============================================="
echo "  Build pyrealsense2 da sorgente - arm64"
echo "=============================================="

# Verifica dipendenze
echo ""
echo "[1] Verifica dipendenze..."
for cmd in cmake git brew python3; do
    if command -v $cmd &>/dev/null; then
        echo "    ✓ $cmd"
    else
        echo "    ✗ $cmd non trovato"
        [ "$cmd" = "cmake" ] && brew install cmake
    fi
done

BREW_PREFIX=$(brew --prefix)
PYTHON_BIN=$(which python3)
PYTHON_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PYTHON_TAG=$(python3 -c "import sys; print(f'cp{sys.version_info.major}{sys.version_info.minor}')")
echo "    Python: $PYTHON_BIN ($PYTHON_VER)"

# Disinstalla versioni esistenti
echo ""
echo "[2] Rimozione binding precedenti..."
pip uninstall -y pyrealsense2 pyrealsense2-macosx 2>/dev/null || true

# Installa dipendenze build
echo ""
echo "[3] Installazione dipendenze build..."
brew install cmake libusb pkg-config 2>/dev/null || true
pip install pybind11 numpy setuptools wheel

# Clone repo
echo ""
echo "[4] Clone realsenseai/librealsense v2.57.7..."
BUILD_DIR="$HOME/librealsense_build"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

git clone --depth 1 --branch v2.57.7 \
    https://github.com/realsenseai/librealsense.git \
    librealsense
cd librealsense

# Configurazione CMake per arm64 + Python bindings
echo ""
echo "[5] Configurazione CMake..."
mkdir -p build && cd build

PYBIND11_DIR=$(python3 -c "import pybind11; print(pybind11.get_cmake_dir())")

cmake .. \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_OSX_ARCHITECTURES=arm64 \
    -DBUILD_PYTHON_BINDINGS=ON \
    -DPYTHON_EXECUTABLE="$PYTHON_BIN" \
    -Dpybind11_DIR="$PYBIND11_DIR" \
    -DBUILD_EXAMPLES=OFF \
    -DBUILD_GRAPHICAL_EXAMPLES=OFF \
    -DBUILD_TOOLS=OFF \
    -DFORCE_RSUSB_BACKEND=ON \
    -DLIBUSB_1_INCLUDE_DIR="$BREW_PREFIX/include/libusb-1.0" \
    -DLIBUSB_1_LIBRARY="$BREW_PREFIX/lib/libusb-1.0.dylib" \
    -DCMAKE_PREFIX_PATH="$BREW_PREFIX" \
    -DCMAKE_INSTALL_PREFIX="$BUILD_DIR/install"

echo ""
echo "[6] Compilazione ($(sysctl -n hw.ncpu) core)..."
make -j$(sysctl -n hw.ncpu) pyrealsense2

echo ""
echo "[7] Installazione nel Python attivo..."
SITE_PACKAGES=$(python3 -c "import site; print(site.getsitepackages()[0])")
echo "    Target: $SITE_PACKAGES"

# Copia il .so compilato
find . -name "pyrealsense2*.so" | while read f; do
    cp "$f" "$SITE_PACKAGES/"
    echo "    Copiato: $(basename $f) → $SITE_PACKAGES"
done

# Copia anche pyrealsense2.pyi se esiste
find ../wrappers/python -name "*.pyi" | while read f; do
    cp "$f" "$SITE_PACKAGES/" 2>/dev/null || true
done

echo ""
echo "[8] Verifica..."
python3 -c "
import pyrealsense2 as rs
print('    ✓ pyrealsense2 importato:', rs.__file__)
ctx = rs.context()
dl = ctx.query_devices()
print('    ✓ Dispositivi:', dl.size())
"

echo ""
echo "=============================================="
echo "  Build completato!"
echo "  Avvia: sudo $PYTHON_BIN main.py"
echo "=============================================="
