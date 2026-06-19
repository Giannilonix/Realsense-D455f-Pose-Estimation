# RealSense D455f Studio

Applicazione Python per streaming, calibrazione, registrazione e body tracking con Intel RealSense D455f.

## Struttura

```
realsense_app/
├── main.py                    ← Entry point
├── requirements.txt           ← macOS Apple Silicon
├── requirements_orin.txt      ← Jetson AGX Orin
├── check_camera.py            ← Diagnostica hardware
├── install_macos.sh           ← Script installazione macOS
├── core/camera.py             ← Driver RealSense
├── calibration/calibrator.py  ← Calibrazione checkerboard
├── trackers/                  ← MediaPipe, MoveNet, MMPose
├── ui/                        ← Interfaccia PyQt5
└── utils/recorder.py          ← Registrazione video
```

## Installazione macOS Apple Silicon (M1/M2/M3)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Avvio macOS

```bash
# IMPORTANTE: sudo richiesto per accesso USB camera su macOS Monterey+
sudo venv/bin/python main.py

# Oppure aggiungi al sudoers per evitare la password ogni volta
```

## Diagnostica camera

```bash
sudo python check_camera.py
```

## Installazione Jetson AGX Orin

```bash
sudo apt-get install -y python3-pyrealsense2 python3-pyqt5
pip install -r requirements_orin.txt
python main.py   # no sudo necessario su Linux
```

## Tracker supportati

| Tracker   | Modelli              | Piattaforma         |
|-----------|----------------------|---------------------|
| MediaPipe | lite / full / heavy  | macOS + Orin (CPU)  |
| MoveNet   | lightning / thunder  | macOS (TF Metal)    |
| MMPose    | human / wholebody    | Orin (CUDA)         |

## Note macOS

- `pyrealsense2-macosx` supporta Python 3.9–3.13 su arm64
- Il comando `sudo` è necessario per i permessi USB (macOS Monterey+)
- `realsense-viewer` (da `brew install librealsense`) per test hardware
# Realsense-D455f-Pose-Estimation
