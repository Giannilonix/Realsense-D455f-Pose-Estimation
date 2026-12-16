"""RealSense RGB-D capture with explicit simulation and isolated SDK probes."""
import os, json, threading, time
import subprocess
import sys
import numpy as np
from core.profiles import available_profiles, config_profile, apply_profile

REALSENSE_IMPORT_ERROR = ""
try:
    import pyrealsense2 as rs
    RS = rs
    REALSENSE_AVAILABLE = True
except (ImportError, OSError) as exc:
    RS = None
    REALSENSE_AVAILABLE = False
    REALSENSE_IMPORT_ERROR = str(exc)
    print(f"[WARNING] pyrealsense2 unavailable: {exc}")


# ── Config ────────────────────────────────────────────────────────────────────

class CameraConfig:
    # Last user-confirmed working resolution; validated against device metadata.
    COLOR_WIDTH  = 640
    COLOR_HEIGHT = 480
    COLOR_FPS    = 30
    COLOR_FORMAT = "bgr8"
    DEPTH_WIDTH  = 640
    DEPTH_HEIGHT = 480
    DEPTH_FPS    = 30

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                           "discovered_config.json")


def _load_discovered_config(cfg: CameraConfig) -> CameraConfig:
    if not os.path.exists(CONFIG_PATH):
        return cfg
    try:
        with open(CONFIG_PATH) as f:
            data = json.load(f)
        c, d = data["color"], data["depth"]
        values = (c["w"], c["h"], c["fps"], d["w"], d["h"], d["fps"])
        if any(type(v) is not int or v <= 0 for v in values):
            raise ValueError("Dimensions and FPS must be positive integers")
        if c["fmt"] not in ("bgr8", "rgb8", "yuyv"):
            raise ValueError("Unsupported color format")
        apply_profile(cfg, (c["w"], c["h"], c["fmt"], c["fps"],
                            d["w"], d["h"], d["fps"]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[WARNING] discovered_config.json: {exc}")
    return cfg


def _save_discovered_config(cfg):
    """Persist only after receiving frames; atomically replace the old preference."""
    import tempfile
    cw, ch, fmt, cfps, dw, dh, dfps = config_profile(cfg)
    data = {"color": {"w": cw, "h": ch, "fmt": fmt, "fps": cfps},
            "depth": {"w": dw, "h": dh, "fps": dfps},
            "source": "Explicit selection; RGB and depth frames received"}
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=os.path.dirname(CONFIG_PATH),
                                         delete=False) as f:
            tmp = f.name
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, CONFIG_PATH)
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def _color_frame_to_bgr(frame) -> np.ndarray:
    """Decode the frame's declared format into an owned uint8 BGR image."""
    import cv2

    data = np.asanyarray(frame.get_data())
    fmt = str(frame.get_profile().format()).removeprefix("format.")
    height, width = frame.get_height(), frame.get_width()
    detail = (f"format={fmt}, shape={data.shape}, dtype={data.dtype}, "
              f"size={width}x{height}, strides={data.strides}")
    if height <= 0 or width <= 0:
        raise ValueError(f"Invalid color frame dimensions: {detail}")
    if fmt in ("bgr8", "rgb8"):
        if data.dtype != np.uint8 or data.shape != (height, width, 3):
            raise ValueError(f"Invalid RGB/BGR frame layout: {detail}")
        if fmt == "rgb8":
            return cv2.cvtColor(data, cv2.COLOR_RGB2BGR)
        return data.copy()
    if fmt == "yuyv":
        # SDK 2.57.7 exposes packed YUYV as (H, W) uint16. Reinterpret
        # the bytes, rather than casting pixel values and losing chroma.
        word_layout = data.dtype == np.uint16 and data.shape == (height, width)
        byte_layout = data.dtype == np.uint8 and data.shape in (
            (height, width, 2), (height, width * 2)
        )
        if width % 2 or not (word_layout or byte_layout):
            raise ValueError(f"Invalid packed YUYV frame layout: {detail}")
        packed = np.ascontiguousarray(data).view(np.uint8).reshape(height, width, 2)
        return cv2.cvtColor(packed, cv2.COLOR_YUV2BGR_YUYV)
    raise ValueError(f"Unsupported color frame: {detail}")


# ── Probe dispositivi ─────────────────────────────────────────────────────────

class CameraProbeError(RuntimeError):
    """The isolated SDK probe failed, rather than finding no devices."""


def _probe_subprocess() -> list:
    """Read device and stream metadata in a child process, without trial streaming.

    Process isolation does not protect against USB driver kernel faults.
    """
    import subprocess, sys as _sys, json as _json

    script = f"""
import pyrealsense2 as rs, json, sys
try:
    ctx = rs.context()
    devices = ctx.query_devices()
    if devices.size() == 0:
        print(json.dumps([])); sys.exit(0)
    out = []
    for i in range(devices.size()):
        dev = devices[i]
        def safe_info(field):
            try:
                return dev.get_info(field) if dev.supports(field) else ""
            except Exception:
                return ""
        profiles = []
        profile_error = ""
        try:
            for sensor in dev.query_sensors():
                for profile in sensor.get_stream_profiles():
                    if profile.stream_type() not in (rs.stream.color, rs.stream.depth):
                        continue
                    video = profile.as_video_stream_profile()
                    profiles.append({{"stream": str(profile.stream_type()).split(".")[-1],
                                     "w": video.width(), "h": video.height(),
                                     "fmt": str(profile.format()).split(".")[-1],
                                     "fps": profile.fps()}})
        except Exception as exc:
            profile_error = str(exc)
        out.append({{
            "name":     safe_info(rs.camera_info.name) or "RealSense Camera",
            "serial":   safe_info(rs.camera_info.serial_number) or "AUTO",
            "firmware": safe_info(rs.camera_info.firmware_version),
            "usb_type": safe_info(rs.camera_info.usb_type_descriptor),
            "profiles": profiles,
            "profile_error": profile_error,
        }})
    print(json.dumps(out))
except Exception as e:
    print(json.dumps({{"error": str(e)}}))
    sys.exit(1)
"""
    try:
        r = subprocess.run([_sys.executable, "-c", script],
                           capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CameraProbeError(f"RealSense probe failed: {exc}") from exc
    result = None
    for line in reversed((r.stdout or "").splitlines()):
        try:
            result = _json.loads(line)
            break
        except ValueError:
            continue
    if r.returncode != 0 or isinstance(result, dict):
        detail = result.get("error", "") if isinstance(result, dict) else ""
        detail = detail or (r.stderr or "").strip() or "SDK process exited unexpectedly"
        raise CameraProbeError(f"RealSense probe exit {r.returncode}: {detail}")
    if not isinstance(result, list) or any(
        not isinstance(item, dict) or not item.get("serial") or not item.get("name")
        for item in result
    ):
        raise CameraProbeError("RealSense probe returned invalid device data")
    return result


# ── Camera ────────────────────────────────────────────────────────────────────

class RealSenseCamera:

    def __init__(self, config: CameraConfig = None):
        self.config = config if config is not None else _load_discovered_config(CameraConfig())
        self._devices = []
        self.last_warning = ""
        self.pipeline = None
        self.profile  = None
        self.align    = None
        self.device   = None
        self.depth_scale = 0.001
        self.intrinsics  = None
        self._running    = False
        self._capture_thread = None
        self.last_error = ""
        self._lock       = threading.Lock()
        self._latest_frames = {
            "color": None, "depth": None,
            "colorized_depth": None,
            "ir_left": None, "ir_right": None,
            "timestamp": None,
        }
        self._frame_callbacks = []
        self._colorizer = None

        if REALSENSE_AVAILABLE:
            try:
                self._colorizer = RS.colorizer()
                self._colorizer.set_option(RS.option.color_scheme, 0)
            except Exception:
                pass

    # ── Public API ────────────────────────────────────────────────────────────

    def list_devices(self) -> list:
        self._devices = []
        self.last_error = ""
        if not REALSENSE_AVAILABLE:
            self.last_error = f"pyrealsense2 unavailable in {sys.executable}: {REALSENSE_IMPORT_ERROR}"
            return []
        try:
            devices = _probe_subprocess()
        except CameraProbeError as exc:
            self.last_error = str(exc)
            if sys.platform == "darwin" and (
                "power state" in self.last_error or "ACCESS" in self.last_error
            ):
                self.last_error += (
                    " macOS denied USB access. Close other camera apps and run "
                    "the same Python interpreter with sudo from a terminal."
                )
            return []
        if not devices:
            self.last_error = (
                f"No RealSense devices visible to {sys.executable}. "
                "Check USB access, cable, other camera applications and SDK installation."
            )
        self._devices = devices
        return devices

    def connect(self, serial: str = None) -> bool:
        if self._running:
            self.last_error = "Disconnect the current camera before connecting again"
            return False
        self.last_error = ""
        if not REALSENSE_AVAILABLE:
            self.last_error = f"pyrealsense2 unavailable in {sys.executable}: {REALSENSE_IMPORT_ERROR}"
            return False

        self.last_warning = ""
        devices = self._devices or self.list_devices()
        if not devices:
            return False
        device = next((d for d in devices if d["serial"] == serial), None) if serial else devices[0]
        if device is None:
            self.last_error = "Selected device is unavailable; detect the camera again"
            return False
        try:
            selected = config_profile(self.config)
            if selected not in available_profiles(device):
                raise ValueError("Selected profile is unavailable for this camera and USB link")
        except ValueError as exc:
            self.last_error = str(exc)
            return False
        cw, ch, cfmt, cfps, dw, dh, dfps = selected
        try:
            self.pipeline = RS.pipeline()
            final_cfg = RS.config()
            if device["serial"] != "AUTO":
                final_cfg.enable_device(device["serial"])
            final_cfg.enable_stream(RS.stream.color, cw, ch, getattr(RS.format, cfmt), cfps)
            final_cfg.enable_stream(RS.stream.depth, dw, dh, RS.format.z16, dfps)
            print(f"[INFO] Selected profile: color={cw}x{ch} {cfmt}@{cfps} | "
                  f"depth={dw}x{dh}@{dfps}")
            self.profile = self.pipeline.start(final_cfg)
            self.device = self.profile.get_device()
            self.depth_scale = self.device.first_depth_sensor().get_depth_scale()
            self.align = RS.align(RS.stream.color)
            cs = self.profile.get_stream(RS.stream.color)
            self.intrinsics = cs.as_video_stream_profile().get_intrinsics()
            # A single start, with bounded warm-up. Never retry another profile.
            received = False
            for _ in range(5):
                frames = self.pipeline.wait_for_frames(timeout_ms=5000)
                if frames.get_color_frame() and frames.get_depth_frame():
                    received = True
                    break
            if not received:
                raise RuntimeError("Selected profile did not deliver both RGB and depth frames")
            name = self.device.get_info(RS.camera_info.name)
            self._running = True
            self._capture_thread = threading.Thread(
                target=self._capture_loop, daemon=True, name="CameraCapture"
            )
            self._capture_thread.start()
        except Exception as exc:
            self._running = False
            self.last_error = f"Selected profile could not start: {exc}. No other profile was attempted."
            if self.pipeline:
                try:
                    self.pipeline.stop()
                except Exception:
                    pass
            self.pipeline = self.profile = self.device = self.align = self.intrinsics = None
            print(f"[ERROR] {self.last_error}")
            return False
        try:
            _save_discovered_config(self.config)
        except OSError as exc:
            self.last_warning = f"Connected, but could not save the selected profile: {exc}"
            print(f"[WARNING] {self.last_warning}")
        print(f"[OK] Camera connessa: {name}")
        return True

    def connect_mock(self):
        if self._running:
            return
        self.last_error = ""
        self.depth_scale = 0.001
        self._running = True
        self._capture_thread = threading.Thread(
            target=self._mock_loop, daemon=True, name="MockCapture"
        )
        self._capture_thread.start()
        print("[MOCK] Modalità simulazione attiva")

    # ── Capture loop ──────────────────────────────────────────────────────────

    def _capture_loop(self):
        import cv2
        while self._running:
            try:
                frames  = self.pipeline.wait_for_frames(timeout_ms=5000)
                aligned = self.align.process(frames)

                cf = aligned.get_color_frame()
                df = aligned.get_depth_frame()
                if not cf or not df:
                    continue

                color = _color_frame_to_bgr(cf)
                depth = np.asanyarray(df.get_data()).copy()

                colorized = color
                if self._colorizer:
                    try:
                        colorized = cv2.cvtColor(
                            np.asanyarray(self._colorizer.colorize(df).get_data()),
                            cv2.COLOR_RGB2BGR,
                        )
                    except Exception:
                        pass

                with self._lock:
                    self._latest_frames = {
                        "color": color,
                        "depth": depth,
                        "colorized_depth": colorized,
                        "ir_left": None,
                        "ir_right": None,
                        "timestamp": frames.get_timestamp(),
                    }

                for cb in self._frame_callbacks:
                    try:
                        cb(self._latest_frames.copy())
                    except Exception:
                        pass

            except Exception as e:
                if self._running:
                    self.last_error = f"Frame processing failed: {e}"
                    print(f"[ERROR] Frame: {e}")
                    time.sleep(0.1)

    def _mock_loop(self):
        import cv2
        n = 0
        while self._running:
            h, w = 720, 1280
            color = np.full((h, w, 3), 22, dtype=np.uint8)
            for x in range(0, w, 80):
                cv2.line(color, (x, 0), (x, h), (35, 35, 35), 1)
            for y in range(0, h, 80):
                cv2.line(color, (0, y), (w, y), (35, 35, 35), 1)
            cv2.putText(color, "MOCK MODE",
                        (w//2-110, h//2-20),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 180, 160), 2)
            cv2.putText(color, "Connetti D455f e premi Scan",
                        (w//2-190, h//2+20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 80, 80), 1)
            cv2.putText(color, f"frame {n}",
                        (10, h-10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (50, 50, 50), 1)
            depth = np.random.randint(500, 3000, (h, w), dtype=np.uint16)
            g  = np.linspace(0, 255, w, dtype=np.uint8)
            dc = np.zeros((h, w, 3), dtype=np.uint8)
            dc[:, :, 0] = g[np.newaxis, :]
            dc[:, :, 1] = 80

            with self._lock:
                self._latest_frames = {
                    "color": color, "depth": depth,
                    "colorized_depth": dc,
                    "ir_left": None, "ir_right": None,
                    "timestamp": time.time() * 1000,
                }
            for cb in self._frame_callbacks:
                try: cb(self._latest_frames.copy())
                except Exception: pass
            n += 1
            time.sleep(1.0 / 30)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def get_frames(self) -> dict:
        with self._lock:
            return self._latest_frames.copy()

    def add_frame_callback(self, cb):
        self._frame_callbacks.append(cb)

    def remove_frame_callback(self, cb):
        if cb in self._frame_callbacks:
            self._frame_callbacks.remove(cb)

    def get_intrinsics(self) -> dict:
        if self.intrinsics is None:
            return {}
        try:
            return {
                "fx": self.intrinsics.fx,
                "fy": self.intrinsics.fy,
                "cx": self.intrinsics.ppx,
                "cy": self.intrinsics.ppy,
                "width":  self.intrinsics.width,
                "height": self.intrinsics.height,
                "distortion": list(self.intrinsics.coeffs),
                "model": str(self.intrinsics.model),
            }
        except Exception:
            return {}

    def get_device_info(self) -> dict:
        if self.device is None:
            return {"name": "Mock", "serial": "000000",
                    "firmware": "N/A", "usb_type": "—"}
        try:
            return {
                "name":     self.device.get_info(RS.camera_info.name),
                "serial":   self.device.get_info(RS.camera_info.serial_number),
                "firmware": self.device.get_info(RS.camera_info.firmware_version),
                "usb_type": self.device.get_info(RS.camera_info.usb_type_descriptor),
            }
        except Exception:
            return {}

    def set_option(self, sensor_type: str, option_name: str, value: float):
        if self.device is None:
            return
        try:
            sensor = (self.device.query_sensors()[1]
                      if sensor_type == "color"
                      else self.device.first_depth_sensor())
            opt = getattr(RS.option, option_name, None)
            if opt and sensor.supports(opt):
                sensor.set_option(opt, value)
        except Exception as e:
            print(f"[WARNING] set_option: {e}")

    def disconnect(self):
        self._running = False
        if self._capture_thread and self._capture_thread is not threading.current_thread():
            self._capture_thread.join()
        self._capture_thread = None
        if self.pipeline:
            try: self.pipeline.stop()
            except Exception: pass
        self.pipeline = None
        self.device   = None
        self.profile = None
        self.align = None
        self.intrinsics = None
        with self._lock:
            self._latest_frames = dict.fromkeys(self._latest_frames)

    def is_connected(self) -> bool:
        return self._running

    def __del__(self):
        try: self.disconnect()
        except Exception: pass
