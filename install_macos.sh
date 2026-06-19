#!/bin/bash
# ============================================================
#  install_macos.sh
#  Installa pyrealsense2 su macOS Apple Silicon (M1/M2/M3)
#  Uso: bash install_macos.sh
# ============================================================

set -e
echo "========================================"
echo "  RealSense Setup - macOS Apple Silicon"
echo "========================================"

# Rileva versione Python
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}{sys.version_info.minor}')")
PY_DOT=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Python: $PY_DOT  (code: cp$PY_VER)"

# Verifica che siamo in un venv
if [ -z "$VIRTUAL_ENV" ]; then
    echo ""
    echo "ERRORE: Attiva prima il virtual environment:"
    echo "  source venv/bin/activate"
    exit 1
fi
echo "venv: $VIRTUAL_ENV"

# Step 1: rimuovi versioni precedenti
echo ""
echo "[1] Rimozione versioni precedenti..."
pip uninstall -y pyrealsense2 pyrealsense2-macosx pyrealsense2-mac 2>/dev/null || true

# Step 2: installa dal repository cansik (wheel precompilate per arm64)
echo ""
echo "[2] Installazione pyrealsense2 per Apple Silicon..."
echo "    (wheel precompilate da cansik/pyrealsense2-macosx)"

pip install pyrealsense2 \
    -f https://github.com/cansik/pyrealsense2-macosx/releases \
    --no-cache-dir

# Step 3: verifica import
echo ""
echo "[3] Verifica importazione..."
python3 -c "
import pyrealsense2 as rs
print(f'    OK: pyrealsense2 {rs.__version__}')
print(f'    Path: {rs.__file__}')
"

# Step 4: verifica camera
echo ""
echo "[4] Verifica camera..."
python3 -c "
import pyrealsense2 as rs
ctx = rs.context()
dl = ctx.query_devices()
n = dl.size()
print(f'    Dispositivi trovati: {n}')
for i in range(n):
    d = dl[i]
    print(f'    [{i}] {d.get_info(rs.camera_info.name)} - S/N: {d.get_info(rs.camera_info.serial_number)}')
if n == 0:
    print('    (Nessuna camera rilevata - controlla il cavo USB)')
"

echo ""
echo "========================================"
echo "  Installazione completata!"
echo "  Avvia: python main.py"
echo "========================================"
