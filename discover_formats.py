#!/usr/bin/env python3
"""
Scopre le combinazioni COLOR+DEPTH simultanee supportate dalla D455f.
Testa ogni coppia color+depth in subprocess separati, cosi' un profilo
bloccato non manda in timeout tutta la diagnostica.

Uso: sudo /opt/anaconda3/bin/python discover_formats.py
"""
import sys, subprocess, json, os, signal

PY = sys.executable

color_options = [
    (1280, 720, "bgr8", 15),
    (1280, 720, "bgr8", 30),
    (848,  480, "bgr8", 30),
    (848,  480, "bgr8", 60),
    (640,  480, "bgr8", 30),
    (640,  480, "bgr8", 60),
    (848,  480, "rgb8", 30),
    (640,  480, "rgb8", 30),
    (640,  480, "yuyv", 30),
    (424,  240, "bgr8", 30),
]
depth_options = [
    (1280, 720,  15),
    (848,  480,  30),
    (848,  480,  60),
    (848,  480,  90),
    (640,  480,  30),
    (640,  480,  60),
    (640,  480,  90),
    (424,  240,  30),
    (424,  240,  90),
    (256,  144,  90),
]

print("=" * 65)
print("  RealSense D455f - Combinazioni COLOR+DEPTH simultanee")
print("  Test ~100 combinazioni, attendi 2-3 minuti...")
print("=" * 65)

def test_combo(cw, ch, cfmt, cfps, dw, dh, dfps, timeout=12):
    script = f"""
import pyrealsense2 as rs, json
pipe = None
try:
    pipe = rs.pipeline()
    cfg  = rs.config()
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
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
            p.communicate()
            return False, "TIMEOUT"
    except Exception as e:
        return False, str(e)

    for line in (out or "").splitlines():
        if line.strip().startswith("{"):
            try:
                data = json.loads(line)
                return bool(data.get("ok")), data.get("error", "")
            except Exception:
                pass
    return False, (err or "").strip()

try:
    working = []
    total = len(color_options) * len(depth_options)
    idx = 0
    for cw, ch, cfmt, cfps in color_options:
        for dw, dh, dfps in depth_options:
            idx += 1
            print(
                f"\r  [{idx}/{total}] color {cw}x{ch} {cfmt}@{cfps}"
                f" + depth {dw}x{dh}@{dfps} ... ",
                end="",
                flush=True,
            )
            ok, err = test_combo(cw, ch, cfmt, cfps, dw, dh, dfps, timeout=8)
            if ok:
                combo = {"cw": cw, "ch": ch, "cfmt": cfmt, "cfps": cfps,
                         "dw": dw, "dh": dh, "dfps": dfps}
                working.append(combo)
                print(
                    f"\r  OK: color {cw}x{ch} {cfmt} @{cfps}"
                    f" + depth {dw}x{dh} @{dfps}          "
                )

    print("\n" + "=" * 65)
    if not working:
        print("  ✗ Nessuna combinazione funzionante trovata")
        sys.exit(1)

    print(f"  ✅ {len(working)} combinazioni funzionanti!\n")
    print(f"  {'COLOR':20}  {'DEPTH':20}")
    print(f"  {'-'*20}  {'-'*20}")
    for c in working:
        print(f"  {c['cw']}x{c['ch']} {c['cfmt']} @{c['cfps']:2}fps  "
              f"  {c['dw']}x{c['dh']} Z16 @{c['dfps']:2}fps")

    # Scegli la migliore: risoluzione colore > fps colore > risoluzione depth.
    def score(c):
        return (c['cw']*c['ch'], c['cfps'], c['dw']*c['dh'], c['dfps'])

    best = max(working, key=score)

    print("\n" + "=" * 65)
    print("  CONFIGURAZIONE OTTIMALE:")
    print(f"    Color: {best['cw']}x{best['ch']} {best['cfmt']} @{best['cfps']}fps")
    print(f"    Depth: {best['dw']}x{best['dh']} Z16 @{best['dfps']}fps")

    cfg_data = {
        "color": {"w": best['cw'], "h": best['ch'],
                  "fmt": best['cfmt'], "fps": best['cfps']},
        "depth": {"w": best['dw'], "h": best['dh'], "fps": best['dfps']},
        "all_combos": working
    }
    with open("discovered_config.json", "w") as f:
        json.dump(cfg_data, f, indent=2)

    print(f"\n  Salvato in: discovered_config.json")
    print(f"  Avvia: sudo {PY} main.py")
    print("=" * 65)

except KeyboardInterrupt:
    print("\n  Interrotto")
except Exception as e:
    print(f"\n  ✗ Errore: {e}")
