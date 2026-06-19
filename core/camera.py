"""
RealSense D455f — wrapper macOS Apple Silicon + Jetson AGX Orin

Configurazione ottimale rilevata per questa camera:
  Color: 1280x720 bgr8 @30fps
  Depth: 1280x720 z16  @15fps
  (salvata in discovered_config.json)

Avvio: sudo /opt/anaconda3/bin/python main.py
"""
import os, json, threading, time
import numpy as np

try:
    import pyrealsense2 as rs
    RS = rs
    REALSENSE_AVAILABLE = True
except ImportError:
    RS = None
    REALSENSE_AVAILABLE = False
    print("[WARNING] pyrealsense2 non disponibile — modalità mock")


# ── Config ────────────────────────────────────────────────────────────────────

class CameraConfig:
    # Default — sovrascritta da discovered_config.json se presente
    COLOR_WIDTH  = 1280
    COLOR_HEIGHT = 720
    COLOR_FPS    = 30
    COLOR_FORMAT = "bgr8"
    DEPTH_WIDTH  = 640
    DEPTH_HEIGHT = 480
    DEPTH_FPS    = 30

# Profili di fallback in ordine di preferenza (color + depth)
# Tutti verificati come resolvable dalla D455f
_FALLBACK_PROFILES = [
    (1280, 720, "bgr8", 30,  1280, 720, 15),   # massima qualità
    (1280, 720, "bgr8", 30,   640, 480, 90),   # depth alta frequenza
    (848,  480, "bgr8", 30,   640, 480, 30),   # bilanciato
    (848,  480, "bgr8", 30,   424, 240, 30),   # legggero
    (640,  480, "bgr8", 30,   640, 480, 30),   # fallback confermato D455f
    (640,  480, "rgb8", 30,   640, 480, 30),   # rgb fallback
    (640,  480, "yuyv", 30,   640, 480, 30),   # yuyv fallback
    (424,  240, "bgr8", 30,   424, 240, 30),   # emergenza
]

def _load_discovered_config(cfg: CameraConfig) -> CameraConfig:
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                        "discovered_config.json")
    if not os.path.exists(path):
        return cfg
    try:
        with open(path) as f:
            data = json.load(f)
        c = data.get("color", {})
        d = data.get("depth", {})
        if c:
            cfg.COLOR_WIDTH  = c.get("w",   cfg.COLOR_WIDTH)
            cfg.COLOR_HEIGHT = c.get("h",   cfg.COLOR_HEIGHT)
            cfg.COLOR_FPS    = c.get("fps", cfg.COLOR_FPS)
            cfg.COLOR_FORMAT = c.get("fmt", cfg.COLOR_FORMAT)
        if d:
            cfg.DEPTH_WIDTH  = d.get("w",   cfg.DEPTH_WIDTH)
            cfg.DEPTH_HEIGHT = d.get("h",   cfg.DEPTH_HEIGHT)
            cfg.DEPTH_FPS    = d.get("fps", cfg.DEPTH_FPS)
        print(f"[OK] discovered_config.json: "
              f"color={cfg.COLOR_WIDTH}x{cfg.COLOR_HEIGHT} "
              f"{cfg.COLOR_FORMAT}@{cfg.COLOR_FPS} | "
              f"depth={cfg.DEPTH_WIDTH}x{cfg.DEPTH_HEIGHT}@{cfg.DEPTH_FPS}")
    except Exception as e:
        print(f"[WARNING] discovered_config.json: {e}")
    return cfg


# ── Probe dispositivi ─────────────────────────────────────────────────────────

def _probe_subprocess() -> list:
    """Rileva dispositivi in subprocess isolato (sicuro su arm64)."""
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
        out.append({{
            "name":     safe_info(rs.camera_info.name) or "RealSense Camera",
            "serial":   safe_info(rs.camera_info.serial_number) or "AUTO",
            "firmware": safe_info(rs.camera_info.firmware_version),
            "usb_type": safe_info(rs.camera_info.usb_type_descriptor),
        }})
    print(json.dumps(out))
except Exception as e:
    print(json.dumps([]))
"""
    try:
        r = subprocess.run([_sys.executable, "-c", script],
                           capture_output=True, text=True, timeout=15)
        for line in reversed((r.stdout or "").splitlines()):
            if line.strip().startswith("["):
                try:
                    return _json.loads(line.strip())
                except Exception:
                    pass
    except Exception as e:
        print(f"[WARNING] probe: {e}")
    return []


# ── Camera ────────────────────────────────────────────────────────────────────

class RealSenseCamera:

    def __init__(self, config: CameraConfig = None):
        self.config   = _load_discovered_config(config or CameraConfig())
        self.pipeline = None
        self.profile  = None
        self.align    = None
        self.device   = None
        self.depth_scale = 0.001
        self.intrinsics  = None
        self._running    = False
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

    # ── resolve helper ────────────────────────────────────────────────────────

    def _can_resolve(self, serial, cw, ch, cfmt_name, cfps, dw, dh, dfps) -> bool:
        if not REALSENSE_AVAILABLE:
            return False
        try:
            pipe = RS.pipeline()
            cfg  = RS.config()
            if serial and serial != "AUTO":
                cfg.enable_device(serial)
            cfg.enable_stream(RS.stream.color, cw, ch,
                              getattr(RS.format, cfmt_name), cfps)
            cfg.enable_stream(RS.stream.depth, dw, dh, RS.format.z16, dfps)
            cfg.resolve(RS.pipeline_wrapper(pipe))
            return True
        except Exception:
            return False

    def _profile_delivers_frames(self, serial, cw, ch, cfmt_name, cfps,
                                 dw, dh, dfps, timeout=8) -> bool:
        """Verifica in subprocess che il profilo consegni davvero frame."""
        if not REALSENSE_AVAILABLE:
            return False
        import subprocess, sys as _sys, os as _os, signal as _signal, json as _json

        serial_line = ""
        if serial and serial != "AUTO":
            serial_line = f'cfg.enable_device("{serial}")'

        script = f"""
import pyrealsense2 as rs, json
pipe = None
try:
    pipe = rs.pipeline()
    cfg = rs.config()
    {serial_line}
    cfg.enable_stream(rs.stream.color, {cw}, {ch}, rs.format.{cfmt_name}, {cfps})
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
                [_sys.executable, "-u", "-c", script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                out, _err = p.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    _os.killpg(p.pid, _signal.SIGKILL)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
                p.communicate()
                return False
        except Exception:
            return False

        for line in (out or "").splitlines():
            if line.strip().startswith("{"):
                try:
                    return bool(_json.loads(line).get("ok"))
                except Exception:
                    pass
        return False

    def _candidate_profiles(self):
        """Restituisce profili ordinati: discovered_config per primo."""
        cfg = self.config
        first = (cfg.COLOR_WIDTH, cfg.COLOR_HEIGHT, cfg.COLOR_FORMAT,
                 cfg.COLOR_FPS,
                 cfg.DEPTH_WIDTH, cfg.DEPTH_HEIGHT, cfg.DEPTH_FPS)
        seen, out = set(), []
        for p in [first] + _FALLBACK_PROFILES:
            if p not in seen:
                out.append(p)
                seen.add(p)
        return out

    # ── Public API ────────────────────────────────────────────────────────────

    def list_devices(self) -> list:
        if not REALSENSE_AVAILABLE:
            return []
        return _probe_subprocess()

    def connect(self, serial: str = None) -> bool:
        if not REALSENSE_AVAILABLE:
            self.connect_mock()
            return True

        for cw, ch, cfmt, cfps, dw, dh, dfps in self._candidate_profiles():
            print(f"[INFO] Verifico profilo in subprocess: "
                  f"color={cw}x{ch} {cfmt}@{cfps} | "
                  f"depth={dw}x{dh}@{dfps}")
            if not self._profile_delivers_frames(
                serial, cw, ch, cfmt, cfps, dw, dh, dfps
            ):
                continue

            try:
                self.pipeline = RS.pipeline()
                final_cfg = RS.config()
                if serial and serial != "AUTO":
                    final_cfg.enable_device(serial)
                final_cfg.enable_stream(RS.stream.color, cw, ch,
                                        getattr(RS.format, cfmt), cfps)
                final_cfg.enable_stream(RS.stream.depth, dw, dh,
                                        RS.format.z16, dfps)

                print(f"[INFO] Provo profilo: "
                      f"color={cw}x{ch} {cfmt}@{cfps} | "
                      f"depth={dw}x{dh}@{dfps}")
                self.profile = self.pipeline.start(final_cfg)
                self.device  = self.profile.get_device()
                self.depth_scale = self.device.first_depth_sensor().get_depth_scale()
                self.align = RS.align(RS.stream.color)
                cs = self.profile.get_stream(RS.stream.color)
                self.intrinsics = cs.as_video_stream_profile().get_intrinsics()

                # Warm-up con timeout: evita blocchi lunghi se il profilo parte
                # ma non consegna frame su macOS/libusb.
                for _ in range(5):
                    self.pipeline.wait_for_frames(timeout_ms=5000)

                # Aggiorna config con valori effettivi
                self.config.COLOR_WIDTH  = cw
                self.config.COLOR_HEIGHT = ch
                self.config.COLOR_FPS    = cfps
                self.config.COLOR_FORMAT = cfmt
                self.config.DEPTH_WIDTH  = dw
                self.config.DEPTH_HEIGHT = dh
                self.config.DEPTH_FPS    = dfps

                self._running = True
                threading.Thread(target=self._capture_loop,
                                 daemon=True, name="CameraCapture").start()

                name = self.device.get_info(RS.camera_info.name)
                print(f"[OK] Camera connessa: {name}")
                return True

            except Exception as e:
                print(f"[WARNING] Profilo non avviabile "
                      f"{cw}x{ch} {cfmt}@{cfps} + {dw}x{dh}@{dfps}: {e}")
                if self.pipeline:
                    try:
                        self.pipeline.stop()
                    except Exception:
                        pass
                self.pipeline = None
                self.profile = None
                self.device = None

        print("[ERROR] Nessun profilo compatibile trovato.")
        print("[TIP]   Esegui: sudo python discover_formats.py")
        return False

    def connect_mock(self):
        self._running = True
        threading.Thread(target=self._mock_loop,
                         daemon=True, name="MockCapture").start()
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

                color = np.asanyarray(cf.get_data())
                depth = np.asanyarray(df.get_data())

                # Normalizza in BGR per OpenCV
                if self.config.COLOR_FORMAT == "rgb8":
                    color = cv2.cvtColor(color, cv2.COLOR_RGB2BGR)
                elif self.config.COLOR_FORMAT == "yuyv":
                    color = cv2.cvtColor(color, cv2.COLOR_YUV2BGR_YUYV)

                colorized = color
                if self._colorizer:
                    try:
                        colorized = np.asanyarray(
                            self._colorizer.colorize(df).get_data()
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
        if self.pipeline:
            try: self.pipeline.stop()
            except Exception: pass
        self.pipeline = None
        self.device   = None

    def is_connected(self) -> bool:
        return self._running

    def __del__(self):
        try: self.disconnect()
        except Exception: pass
