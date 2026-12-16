#!/usr/bin/env python3
"""List candidate profiles offline; probe only one explicitly selected profile.

Process isolation cannot protect the operating system from a USB kernel panic.
Hardware tests are suspended pending investigation of the 2026-11-13 restart.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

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



def candidate_profiles():
    """Preserve the original scan numbering without opening any devices."""
    return [(*color, *depth) for color in color_options for depth in depth_options]


def test_combo(cw, ch, cfmt, cfps, dw, dh, dfps, timeout=20):
    """Open one profile once. This does not protect against kernel faults."""
    script = f"""
import json
import pyrealsense2 as rs
pipe = rs.pipeline()
started = False
try:
    cfg = rs.config()
    cfg.enable_stream(rs.stream.color, {cw}, {ch}, rs.format.{cfmt}, {cfps})
    cfg.enable_stream(rs.stream.depth, {dw}, {dh}, rs.format.z16, {dfps})
    pipe.start(cfg)
    started = True
    frames = pipe.wait_for_frames(timeout_ms=5000)
    ok = bool(frames.get_color_frame()) and bool(frames.get_depth_frame())
    print(json.dumps({{"ok": ok, "error": "" if ok else "Incomplete RGB-D frames"}}), flush=True)
finally:
    if started:
        pipe.stop()
"""
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-u", "-c", script],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"TIMEOUT after {timeout}s; no further profiles attempted"
    except OSError as exc:
        return False, str(exc)
    if result.returncode != 0:
        return False, f"Probe exit {result.returncode}: {result.stderr.strip()}"
    for line in reversed(result.stdout.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("ok"), bool):
            return data["ok"], data.get("error", "")
    return False, "Probe returned no valid result"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List candidates without USB access")
    parser.add_argument("--profile", type=int, help="Probe exactly one candidate number (1 to 100)")
    parser.add_argument("--save", action="store_true", help="Save the selected profile only if it delivers frames")
    args = parser.parse_args(argv)
    profiles = candidate_profiles()
    if args.profile is not None and not 1 <= args.profile <= len(profiles):
        parser.error(f"--profile must be between 1 and {len(profiles)}")
    if args.save and args.profile is None:
        parser.error("--save requires --profile")
    if args.list and args.profile is not None:
        parser.error("--list and --profile cannot be combined")
    if args.list:
        for index, (cw, ch, fmt, cfps, dw, dh, dfps) in enumerate(profiles, 1):
            print(f"{index}: color {cw}x{ch} {fmt}@{cfps}; depth {dw}x{dh}@{dfps}")
        return 0
    if args.profile is None:
        print("Automatic scanning disabled after a reported macOS USB kernel panic.")
        print("No SDK import or USB access performed. --list shows candidates offline.")
        print("Do not resume hardware probing until the restart has been investigated.")
        return 0

    selected = profiles[args.profile - 1]
    cw, ch, fmt, cfps, dw, dh, dfps = selected
    config = {"color": {"w": cw, "h": ch, "fmt": fmt, "fps": cfps},
              "depth": {"w": dw, "h": dh, "fps": dfps}}
    record = {"profile_number": args.profile, **config,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "status": "started", "python": sys.executable}
    root = Path(__file__).resolve().parent
    # Flush the selected profile before touching USB, so a restart leaves evidence.
    log_path = root / "profile_probe_history.jsonl"
    with log_path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
        log.flush()
        import os
        os.fsync(log.fileno())
    print(f"Probing only profile {args.profile}: {config}", flush=True)
    try:
        ok, error = test_combo(*selected)
    except KeyboardInterrupt:
        ok, error = False, "Interrupted"
    record.update(status="passed" if ok else "failed", error=error,
                  finished_at=datetime.now(timezone.utc).isoformat())
    with log_path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    if not ok:
        print(f"Probe failed: {error}. No automatic retry.")
        return 1
    print("The selected profile delivered frames; this is not a stability test.")
    if args.save:
        path = root / "discovered_config.json"
        path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        print(f"Saved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
