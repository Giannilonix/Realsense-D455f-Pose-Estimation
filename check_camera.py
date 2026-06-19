#!/usr/bin/env python3
"""
Diagnostica RealSense D455f - macOS Apple Silicon
Usa subprocess isolati per ogni test pericoloso.

Uso: sudo /opt/anaconda3/bin/python check_camera.py
"""
import sys, subprocess, json, os, signal

PY = sys.executable

def run_probe(script, timeout=15, label=""):
    try:
        p = subprocess.Popen(
            [PY, "-u", "-c", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            out, err = p.communicate(timeout=timeout)
            return (out or "").strip(), (err or "").strip(), p.returncode
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
            out, err = p.communicate()
            return (out or "").strip(), "TIMEOUT", -1
    except subprocess.TimeoutExpired:
        return "", "TIMEOUT", -1
    except Exception as e:
        return "", str(e), -1

print("=" * 58)
print("  RealSense D455f - Diagnostica macOS")
print(f"  Python: {PY}")
print("=" * 58)

# 1. Import
print("\n[1] Import pyrealsense2...")
out, err, rc = run_probe("import pyrealsense2 as rs; print('OK')")
if "OK" in out:
    print("    ✓ Import OK")
else:
    print(f"    ✗ Fallito: {err}")
    sys.exit(1)

# 2. Conta dispositivi
print("\n[2] Conteggio dispositivi...")
out, err, rc = run_probe("""
import pyrealsense2 as rs, json
ctx = rs.context()
dl = ctx.query_devices()
print(json.dumps({"n": dl.size()}))
""")
n = 0
for line in out.splitlines():
    if line.strip().startswith("{"):
        try: n = json.loads(line)["n"]
        except: pass
print(f"    Dispositivi rilevati: {n}")
if n == 0:
    print("    ✗ Nessuna camera trovata")
    sys.exit(1)
print("    ✓ Camera rilevata")

# 3. Rileva risoluzioni/formati supportati
print("\n[3] Rilevamento formati supportati dalla D455f...")
candidate_profiles = [
    (1280, 720, "bgr8", 30, 1280, 720, 15),
    (1280, 720, "bgr8", 15, 1280, 720, 15),
    (1280, 720, "bgr8", 30, 640, 480, 30),
    (1280, 720, "rgb8", 30, 640, 480, 30),
    (848, 480, "bgr8", 30, 848, 480, 30),
    (848, 480, "bgr8", 30, 640, 480, 30),
    (848, 480, "rgb8", 30, 640, 480, 30),
    (640, 480, "bgr8", 30, 640, 480, 30),
    (640, 480, "rgb8", 30, 640, 480, 30),
    (640, 480, "yuyv", 30, 640, 480, 30),
    (424, 240, "bgr8", 30, 424, 240, 30),
]

working_formats = []
last_error = ""
for idx, (cw, ch, cfmt, cfps, dw, dh, dfps) in enumerate(candidate_profiles, start=1):
    label = (f"color {cw}x{ch} {cfmt}@{cfps} + "
             f"depth {dw}x{dh} z16@{dfps}")
    print(f"    [{idx}/{len(candidate_profiles)}] Provo {label} ... ",
          end="", flush=True)
    script = f"""
import pyrealsense2 as rs, json, sys
pipe = None
try:
    pipe = rs.pipeline()
    cfg = rs.config()
    cfg.enable_stream(rs.stream.color, {cw}, {ch}, rs.format.{cfmt}, {cfps})
    cfg.enable_stream(rs.stream.depth, {dw}, {dh}, rs.format.z16, {dfps})
    pipe.start(cfg)
    ok = False
    for _ in range(5):
        frames = pipe.wait_for_frames(timeout_ms=3000)
        ok = bool(frames.get_color_frame()) and bool(frames.get_depth_frame())
        if ok:
            break
    pipe.stop()
    print(json.dumps({{"ok": ok}}))
except Exception as e:
    try:
        if pipe:
            pipe.stop()
    except Exception:
        pass
    print(json.dumps({{"ok": False, "error": str(e)}}))
"""
    out, err, rc = run_probe(script, timeout=8)
    result = {}
    for line in out.splitlines():
        if line.strip().startswith("{"):
            try:
                result = json.loads(line)
            except Exception:
                pass
    if result.get("ok"):
        working_formats.append({
            "w": cw, "h": ch, "fmt": cfmt, "fps": cfps,
            "dw": dw, "dh": dh, "dfps": dfps,
        })
        print("OK")
    else:
        last_error = result.get("error") or err or last_error
        if err == "TIMEOUT":
            print("TIMEOUT")
        elif last_error:
            print(f"NO ({last_error[:80]})")
        else:
            print("NO")

if working_formats:
    print("    Formati funzionanti:")
    for f in working_formats:
        print(f"      ✓ color {f['w']}x{f['h']} {f['fmt']} @{f['fps']}fps"
              f" + depth {f['dw']}x{f['dh']} z16 @{f['dfps']}fps")
    best = working_formats[0]
else:
    print("    ✗ Nessun formato funzionante trovato")
    print(f"    Errore: {last_error[:300]}")
    sys.exit(1)

# 4. Test acquisizione frame con il formato migliore
print(f"\n[4] Test acquisizione con color {best['w']}x{best['h']} "
      f"{best['fmt']} + depth {best['dw']}x{best['dh']}...")
fmt_str = best['fmt']

out2, err2, rc2 = run_probe(f"""
import pyrealsense2 as rs, json, numpy as np
pipe = rs.pipeline()
cfg  = rs.config()
cfg.enable_stream(rs.stream.color, {best['w']}, {best['h']}, rs.format.{fmt_str}, {best['fps']})
cfg.enable_stream(rs.stream.depth, {best['dw']}, {best['dh']}, rs.format.z16, {best['dfps']})
prof = pipe.start(cfg)
dev  = prof.get_device()
result = {{
    "name":   dev.get_info(rs.camera_info.name),
    "serial": dev.get_info(rs.camera_info.serial_number),
    "fw":     dev.get_info(rs.camera_info.firmware_version),
}}
for _ in range(3):
    frames = pipe.wait_for_frames(timeout_ms=5000)
result["color"] = bool(frames.get_color_frame())
result["depth"] = bool(frames.get_depth_frame())
cf = frames.get_color_frame()
if cf:
    arr = np.asanyarray(cf.get_data())
    result["shape"] = list(arr.shape)
pipe.stop()
print(json.dumps(result))
""", timeout=20)

for line in out2.splitlines():
    if line.strip().startswith("{"):
        try:
            d = json.loads(line)
            print(f"    ✓ Camera:  {d.get('name','?')}")
            print(f"    ✓ Serial:  {d.get('serial','?')}")
            print(f"    ✓ FW:      {d.get('fw','?')}")
            print(f"    ✓ Color:   {'OK' if d.get('color') else 'NO'} {d.get('shape','')}")
            print(f"    ✓ Depth:   {'OK' if d.get('depth') else 'NO'}")
            if d.get("color") and d.get("depth"):
                print("\n  ✅ Camera FUNZIONANTE!")
                print(f"  Formato: color {best['w']}x{best['h']} {fmt_str}"
                      f" + depth {best['dw']}x{best['dh']} z16")
                cfg_data = {
                    "color": {
                        "w": best["w"],
                        "h": best["h"],
                        "fmt": fmt_str,
                        "fps": best["fps"],
                    },
                    "depth": {
                        "w": best["dw"],
                        "h": best["dh"],
                        "fps": best["dfps"],
                    },
                    "source": "check_camera.py",
                }
                with open("discovered_config.json", "w") as f:
                    json.dump(cfg_data, f, indent=2)
                print("  Salvato: discovered_config.json")
                print(f"\n  Avvia l'app:")
                print(f"  sudo {PY} main.py")
        except Exception:
            pass

if rc2 != 0:
    print(f"    ✗ {err2[:300]}")

print("\n" + "=" * 58)
