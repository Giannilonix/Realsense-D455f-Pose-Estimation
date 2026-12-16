#!/usr/bin/env python3
"""Show offline diagnostic guidance; enumerate USB devices only on request."""
import argparse
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enumerate", action="store_true", help="Explicitly access the SDK to enumerate devices, without streaming")
    args = parser.parse_args(argv)
    print(f"Python: {sys.executable}")
    if not args.enumerate:
        print("Hardware diagnostics suspended after a reported macOS USB kernel panic.")
        print("No SDK import or USB access performed. Automatic stream probing was removed.")
        return 0
    from core.camera import CameraProbeError, _probe_subprocess
    try:
        devices = _probe_subprocess()
    except CameraProbeError as exc:
        print(f"Enumeration failed: {exc}")
        return 1
    print(f"Devices: {len(devices)}")
    for device in devices:
        print(device)
    return 0 if devices else 1


if __name__ == "__main__":
    raise SystemExit(main())
