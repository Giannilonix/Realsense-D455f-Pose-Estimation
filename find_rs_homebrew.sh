#!/bin/bash
echo "=== Ricerca pyrealsense2 da Homebrew ==="

# Percorso Homebrew su Apple Silicon
BREW_PREFIX=$(brew --prefix)
echo "Homebrew prefix: $BREW_PREFIX"

echo ""
echo "--- File .so/.dylib di realsense2 ---"
find "$BREW_PREFIX" -name "*realsense*" 2>/dev/null | grep -v "\.git"

echo ""
echo "--- Binding Python ---"
find "$BREW_PREFIX" -name "pyrealsense2*" 2>/dev/null
find /usr/local -name "pyrealsense2*" 2>/dev/null

echo ""
echo "--- Site-packages Python ---"
python3 -c "import site; print('\n'.join(site.getsitepackages()))"

echo ""
echo "--- Versione Python attuale ---"
which python3
python3 --version

echo ""
echo "--- pyrealsense2 attualmente importato ---"
python3 -c "import pyrealsense2 as rs; print('Path:', rs.__file__); print('Version:', rs.__version__)" 2>&1 || echo "Non importabile"
