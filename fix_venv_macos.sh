#!/bin/bash
# ============================================================
#  fix_venv_macos.sh
#  Collega il binding pyrealsense2 di Homebrew al venv
#  Uso: bash fix_venv_macos.sh
# ============================================================
set -e

BREW_PREFIX=$(brew --prefix)
echo "Homebrew prefix: $BREW_PREFIX"
echo ""

# 1. Disinstalla pyrealsense2-macosx dal venv (conflitto)
echo "[1] Rimozione pyrealsense2-macosx dal venv..."
pip uninstall -y pyrealsense2-macosx pyrealsense2 2>/dev/null || true

# 2. Trova il binding Python di Homebrew
echo ""
echo "[2] Ricerca binding Python di librealsense in Homebrew..."

RS_PY_DIR=""
# Cerca in tutti i possibili percorsi site-packages Homebrew
for py_ver in 3.13 3.12 3.11 3.10 3.9; do
    candidate="$BREW_PREFIX/lib/python${py_ver}/site-packages"
    if [ -d "$candidate" ]; then
        if find "$candidate" -name "pyrealsense2*" -maxdepth 2 | grep -q .; then
            RS_PY_DIR="$candidate"
            echo "    Trovato in: $RS_PY_DIR"
            break
        fi
    fi
done

# Cerca anche in Homebrew Cellar
if [ -z "$RS_PY_DIR" ]; then
    RS_PY_DIR=$(find "$BREW_PREFIX/Cellar/librealsense" -name "pyrealsense2" -type d 2>/dev/null | head -1)
    if [ -n "$RS_PY_DIR" ]; then
        RS_PY_DIR=$(dirname "$RS_PY_DIR")
        echo "    Trovato in Cellar: $RS_PY_DIR"
    fi
fi

if [ -z "$RS_PY_DIR" ]; then
    echo ""
    echo "NOTA: Homebrew non include il binding Python di default."
    echo "Compilazione da sorgente con binding Python..."
    echo ""
    echo "[3] Compilazione pyrealsense2 da sorgente Homebrew..."
    
    # Trova la directory sorgente/include di librealsense
    RS_INCLUDE="$BREW_PREFIX/include/librealsense2"
    RS_LIB="$BREW_PREFIX/lib/librealsense2.dylib"
    
    if [ ! -f "$RS_LIB" ]; then
        echo "ERRORE: librealsense non trovata in $RS_LIB"
        echo "Prova: brew reinstall librealsense"
        exit 1
    fi
    
    echo "    librealsense trovata: $RS_LIB"
    echo ""
    echo "    Installazione pyrealsense2 da PyPI con linking a Homebrew..."
    
    # Imposta variabili per il compilatore
    export LDFLAGS="-L$BREW_PREFIX/lib"
    export CPPFLAGS="-I$BREW_PREFIX/include"
    export PKG_CONFIG_PATH="$BREW_PREFIX/lib/pkgconfig"
    
    # Prova installazione diretta
    pip install pyrealsense2 --no-binary pyrealsense2 2>/dev/null || \
    pip install pyrealsense2 || \
    echo "WARN: pip install fallito, prova manuale sotto"
else
    echo ""
    echo "[3] Creazione .pth file nel venv per il binding Homebrew..."
    
    # Trova site-packages del venv attivo
    VENV_SITE=$(python3 -c "import site; print(site.getsitepackages()[0])")
    echo "    venv site-packages: $VENV_SITE"
    
    # Crea link simbolici
    for f in "$RS_PY_DIR"/pyrealsense2*; do
        ln -sf "$f" "$VENV_SITE/$(basename $f)" 2>/dev/null && \
        echo "    Linked: $(basename $f)" || true
    done
    
    # Alternativa: aggiungi .pth
    echo "$RS_PY_DIR" > "$VENV_SITE/realsense_homebrew.pth"
    echo "    .pth creato: $VENV_SITE/realsense_homebrew.pth"
fi

# 4. Test finale
echo ""
echo "[4] Verifica import..."
python3 -c "
import pyrealsense2 as rs
print('    ✓ pyrealsense2 importato:', rs.__file__)
try:
    print('    ✓ Versione:', rs.__version__)
except: pass
try:
    ctx = rs.context()
    dl = ctx.query_devices()
    n = dl.size()
    print(f'    ✓ Dispositivi trovati: {n}')
    for i in range(n):
        d = dl[i]
        print(f'      [{i}] {d.get_info(rs.camera_info.name)} - {d.get_info(rs.camera_info.serial_number)}')
except Exception as e:
    print(f'    ✗ Errore context: {e}')
" 2>&1

echo ""
echo "=== Fix completato. Avvia: python main.py ==="
