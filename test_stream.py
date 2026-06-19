#!/usr/bin/env python3
"""
Test streaming minimale senza GUI.
Verifica che color + depth arrivino correttamente prima di avviare main.py.

Uso: sudo /opt/anaconda3/bin/python test_stream.py
     Premi Ctrl+C per uscire.
"""
import sys, os, time, json
sys.path.insert(0, os.path.dirname(__file__))

from core.camera import RealSenseCamera, CameraConfig

cam = RealSenseCamera()

print("Connessione camera...")
ok = cam.connect()
if not ok:
    print("✗ Connessione fallita")
    sys.exit(1)

print(f"\n✅ Camera connessa!")
info = cam.get_device_info()
for k, v in info.items():
    print(f"   {k}: {v}")

print(f"\n   Color : {cam.config.COLOR_WIDTH}x{cam.config.COLOR_HEIGHT}"
      f" {cam.config.COLOR_FORMAT} @{cam.config.COLOR_FPS}fps")
print(f"   Depth : {cam.config.DEPTH_WIDTH}x{cam.config.DEPTH_HEIGHT}"
      f" @{cam.config.DEPTH_FPS}fps")
print(f"   Depth scale: {cam.depth_scale:.4f} m/unit")
intr = cam.get_intrinsics()
if intr:
    print(f"   fx={intr['fx']:.1f}  fy={intr['fy']:.1f}  "
          f"cx={intr['cx']:.1f}  cy={intr['cy']:.1f}")

print("\nStreaming in corso (10 secondi)...")
t0 = time.time()
n_frames = 0
last_print = t0

try:
    while time.time() - t0 < 10:
        f = cam.get_frames()
        if f["color"] is not None and f["depth"] is not None:
            n_frames += 1
            now = time.time()
            if now - last_print >= 1.0:
                fps = n_frames / (now - t0)
                depth_center = f["depth"][
                    f["depth"].shape[0]//2,
                    f["depth"].shape[1]//2
                ]
                dist_m = depth_center * cam.depth_scale
                print(f"   frame={n_frames:4d}  fps={fps:.1f}"
                      f"  depth_center={dist_m:.2f}m"
                      f"  color_shape={f['color'].shape}")
                last_print = now
        time.sleep(0.005)

except KeyboardInterrupt:
    pass

elapsed = time.time() - t0
avg_fps = n_frames / elapsed if elapsed > 0 else 0
print(f"\n✅ Test completato: {n_frames} frame in {elapsed:.1f}s ({avg_fps:.1f} fps)")
cam.disconnect()
