# RealSense D455f Studio

A Python/PyQt5 desktop app for streaming, calibration, recording and body tracking
with the Intel RealSense D455f depth camera. Runs on macOS Apple Silicon and on
NVIDIA Jetson AGX Orin.

![Pipeline](assets/realsense-d455f-pipeline.png)

## Current status (13 November 2026)

The app has been confirmed working after a full close/reopen, with RGB and depth
at 640×480, 30 FPS, BGR8 color and MediaPipe Full. The profile saved in
`discovered_config.json` is loaded directly at startup.

Bulk profile scanning stays **disabled**: an earlier scan caused a kernel panic with
`IOUSBHostFamily` in the stack. The root cause is still unknown, and the observed
behavior is not a long-run stability test. A subprocess does not isolate the kernel.
See the [incident context](../project_context/CONTEXT.md).

## Project structure

```
realsense_app/
├── main.py                    ← Entry point (GUI)
├── requirements.txt           ← macOS Apple Silicon
├── requirements_orin.txt      ← Jetson AGX Orin
├── install_macos.sh           ← macOS install script
├── build_from_source.sh       ← Build pyrealsense2 from source (fallback)
├── check_camera.py            ← Offline hardware diagnostics
├── discover_formats.py        ← Single-profile manual probe
├── test_stream.py             ← Minimal stream test
├── core/camera.py             ← RealSense driver wrapper
├── core/profiles.py           ← Datasheet catalog + SDK profile filter
├── calibration/calibrator.py  ← Checkerboard calibration
├── trackers/                  ← MediaPipe, MoveNet, MMPose
├── ui/                        ← PyQt5 interface
├── utils/recorder.py          ← Video recording
└── tests/                     ← Hardware-free unit tests
```

## Installation

### macOS Apple Silicon (M1/M2/M3)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# RealSense SDK binding, if not already available:
python -m pip install pyrealsense2-macosx
# No compatible wheel? Build from source:
bash build_from_source.sh
```

### Jetson AGX Orin

```bash
sudo apt-get install -y python3-pyrealsense2 python3-pyqt5
pip install -r requirements_orin.txt
python main.py   # no sudo needed on Linux
```

## Tutorial: first session

1. **Check your interpreter.** Use the same Python for install, diagnostics and GUI:
   ```bash
   python -c "import sys, pyrealsense2; print(sys.executable); print(pyrealsense2.__file__)"
   ```
2. **Plug in the camera** with a USB 3 cable directly into the Mac (avoid hubs),
   and close any other app that uses it.
3. **Test the stream:**
   ```bash
   python test_stream.py
   ```
   It exits with an error if the camera does not connect or does not produce frames.
   On a USB access error on macOS, run it with `sudo` (see *Troubleshooting*).
4. **Launch the GUI:**
   ```bash
   python main.py
   ```
5. **Connect.** The device scan (**🔍 Scan**) runs at startup. In the bar below
   the device, pick the **Colore** (color) and **Depth (Z16)** profiles — resolution,
   color format and FPS — then press **🔗 Connetti** (Connect). Start with the
   default: RGB + depth 640×480 @ 30 FPS. To change profile, press
   **✂️ Disconnetti** (Disconnect) first. The last working pair is saved
   automatically to `discovered_config.json`.
6. **Calibrate** (tab **🔬 Calibrazione**). Show a checkerboard to the camera and
   capture frames with **📸 Cattura Frame** (or **⏱ Auto (2s)** for automatic
   capture every 2 s), moving the board to different positions and angles. Then
   press **🔬 Esegui Calibrazione** (Run calibration) and **💾 Salva** (Save).
   Results go to `calibration/saved/`; reload them later with **📂 Carica** (Load).
   **🎯 Overlay Calibrazione** shows the result on the live view.
7. **Track poses** (tab **🏃 Pose Tracking**). Choose a tracker and model
   (MediaPipe Full is the tested setup). **🔌 Rilascia tutti i tracker** frees
   all loaded models.
8. **Record.** Press **⏺ Avvia Registrazione** (Start recording). Files go to
   `recordings/`. Keep sessions short: depth is kept in memory until the end.

## Video profile selection

The profile catalog in `core/profiles.py` comes from the D400 datasheet (March 2026),
tables 4-3, 4-6, 4-9 and 4-11, PDF pages 75 and 78–81 in the parent folder.
The scan reads only sensor metadata, without starting test streams. The UI filters
datasheet modes by what the SDK reports and by the detected USB type. On each
connection only the selected pair is opened, once; an error is shown without
trying other configurations.

- **USB 3:** every combination of documented modes exposed by the SDK. Full color
  resolution is 1280×800 (1280×720 appears as a calibration note in the USB 3 table
  and as a mode in the USB 2 table).
- **USB 2:** only the two simultaneous pairs with explicit FPS from table 4-11 —
  color 640×480 @ 30 + depth 640×480 @ 15, or color 424×240 @ 30 + depth 480×270 @ 60.
  This is a conservative subset, not every possibly usable USB 2 combination.
- If model, USB type or profiles cannot be read, hardware connection is blocked;
  the simulated (Mock) camera can still be chosen explicitly. Mock mode does not
  certify a hardware connection.

BGR8 and RGB8 are accepted only if exposed by the SDK, plus YUYV (the datasheet's
YUY2). Different FPS for RGB and depth are allowed but not hardware-synchronized.
Reported availability does not certify the stability of the cable, USB controller
or driver.

## Troubleshooting

```bash
# USB access error on macOS (libusb needs elevated privileges on macOS 12+):
APP_PYTHON="$(python -c 'import sys; print(sys.executable)')"
sudo "$APP_PYTHON" test_stream.py
sudo "$APP_PYTHON" main.py

# Offline information only (no driver import, no USB access):
python check_camera.py
python discover_formats.py --list
```

- `failed to set power state` or `RS2_USB_STATUS_ACCESS`: the device is visible on
  the USB bus but not accessible to the driver. Fix access before touching video
  profiles. See the [SDK macOS install guide](https://github.com/realsenseai/librealsense/blob/master/doc/installation_osx.md).
- The automatic 100-profile scan and the streaming attempts in `check_camera.py`
  were removed. `check_camera.py --enumerate` explicitly enumerates devices without
  streaming. `discover_formats.py --profile N` probes a single profile, never retries,
  and logs the attempt to `profile_probe_history.jsonl` before opening the camera;
  `--save` updates the app profile only after a successful probe. Its historical
  candidate list is not the filtered catalog shown in the UI.
- **Do not use these probing options for now**: they are not a fix for the kernel panic.

## Tests (no hardware)

```bash
QT_QPA_PLATFORM=offscreen python -B - <<'PYTEST'
import sys, unittest
sys.modules["pyrealsense2"] = None
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
PYTEST
```

The native driver import is blocked and SDK/USB calls are mocked. Tests use only the
app's dependencies and `unittest`.

## Supported trackers

| Tracker   | Models               | Platform            |
|-----------|----------------------|---------------------|
| MediaPipe | lite / full / heavy  | macOS + Orin (CPU)  |
| MoveNet   | lightning / thunder  | macOS (TF Metal)    |
| MMPose    | human / wholebody    | Orin (CUDA)         |

## macOS notes

- Available wheels depend on your Python and macOS versions: see the
  [binding project](https://github.com/cansik/pyrealsense2-macosx).
- Check which interpreter you use: Homebrew and Anaconda may ship different dependencies.
- Recording keeps depth in memory. Avoid long sessions until incremental writing
  is implemented.
