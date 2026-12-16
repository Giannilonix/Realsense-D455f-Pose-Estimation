#!/usr/bin/env python3
"""Check real RGB-D acquisition without the GUI. Mock mode cannot pass this test."""
import time

from core.camera import RealSenseCamera


def main(duration=10):
    camera = RealSenseCamera()
    try:
        print("Connecting to RealSense...")
        if not camera.connect():
            print(f"Connection failed: {camera.last_error}")
            return 1
        print(f"Device: {camera.get_device_info()}")
        print(f"Depth scale: {camera.depth_scale} m/unit")
        start = time.monotonic()
        last_timestamp = None
        count = 0
        while time.monotonic() - start < duration:
            frames = camera.get_frames()
            timestamp = frames.get("timestamp")
            if (frames.get("color") is not None and frames.get("depth") is not None
                    and timestamp is not None and timestamp != last_timestamp):
                count += 1
                last_timestamp = timestamp
            time.sleep(0.005)
        elapsed = time.monotonic() - start
        print(f"Received {count} distinct frames in {elapsed:.1f}s ({count / elapsed:.1f} FPS)")
        if not count:
            print(f"No usable RGB-D frames: {camera.last_error or 'No complete frames received'}")
        return 0 if count else 1
    except KeyboardInterrupt:
        return 130
    finally:
        camera.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())
