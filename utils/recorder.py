"""
Registrazione video: colore, profondità, metadati
Supporta formato .mp4 (colore) + .npy (depth) + .json (metadati)
Opzionale: bag file nativo RealSense
"""
import cv2
import numpy as np
import json
import os
import time
import threading
from datetime import datetime
from collections import deque


class RecordingSession:
    """Stato di una sessione di registrazione."""
    def __init__(self, output_dir: str, name: str):
        self.output_dir = output_dir
        self.name = name
        self.start_time = None
        self.end_time = None
        self.frame_count = 0
        self.fps = 30
        self.files = {}


class VideoRecorder:
    """
    Registra stream colore e profondità su disco.
    Thread-safe, buffer asincrono per evitare drop frame.
    """

    def __init__(self, output_dir: str = None):
        self.output_dir = output_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "recordings"
        )
        os.makedirs(self.output_dir, exist_ok=True)

        self._session: RecordingSession = None
        self._is_recording = False
        self._color_writer: cv2.VideoWriter = None
        self._depth_buffer = []
        self._metadata = []

        self._write_queue = deque()
        self._write_thread = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def start(self, session_name: str = None, fps: int = 30,
               frame_size: tuple = (1280, 720)) -> str:
        """
        Avvia una nuova sessione di registrazione.
        Returns: path della directory di sessione.
        """
        if self._is_recording:
            print("[WARNING] Registrazione già attiva")
            return ""

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = session_name or f"session_{ts}"
        session_dir = os.path.join(self.output_dir, name)
        os.makedirs(session_dir, exist_ok=True)

        self._session = RecordingSession(session_dir, name)
        self._session.fps = fps
        self._session.start_time = datetime.now().isoformat()

        # Video colore
        color_path = os.path.join(session_dir, "color.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._color_writer = cv2.VideoWriter(
            color_path, fourcc, fps, frame_size
        )
        if not self._color_writer.isOpened():
            self._color_writer.release()
            self._color_writer = None
            print(f"[ERROR] Cannot open video writer: {color_path}")
            return ""
        self._session.files["color_video"] = color_path

        # Prepare depth & metadata accumulators
        self._depth_buffer = []
        self._metadata = []

        self._is_recording = True
        self._write_queue.clear()

        # Thread scrittura asincrona
        self._write_thread = threading.Thread(
            target=self._write_loop, daemon=True, name="RecorderWriter"
        )
        self._write_thread.start()

        print(f"[OK] Registrazione avviata: {session_dir}")
        return session_dir

    def write_frame(self, frames: dict):
        """
        Accoda un set di frame per la scrittura.
        Non-blocking: il frame viene scritto in background.
        """
        if not self._is_recording:
            return
        # Clone dei dati per evitare race condition
        item = {
            "color": frames.get("color", None),
            "depth": frames.get("depth", None),
            "timestamp": frames.get("timestamp", time.time() * 1000),
        }
        if item["color"] is not None:
            item["color"] = item["color"].copy()
        if item["depth"] is not None:
            item["depth"] = item["depth"].copy()

        with self._lock:
            self._write_queue.append(item)

    def _write_loop(self):
        """Thread background per scrittura frame."""
        while self._is_recording or len(self._write_queue) > 0:
            if len(self._write_queue) == 0:
                time.sleep(0.001)
                continue

            with self._lock:
                item = self._write_queue.popleft()

            # Scrivi colore
            if item["color"] is not None and self._color_writer:
                self._color_writer.write(item["color"])

            # Accumula depth
            if item["depth"] is not None:
                self._depth_buffer.append(item["depth"])

            # Metadati
            self._metadata.append({
                "frame": self._session.frame_count,
                "timestamp_ms": item["timestamp"],
            })
            self._session.frame_count += 1

    def stop(self) -> dict:
        """
        Ferma la registrazione e salva tutti i file.
        Returns: dizionario con i path dei file salvati.
        """
        if not self._is_recording:
            return {}

        self._is_recording = False

        # Attendi flush buffer
        if self._write_thread and self._write_thread.is_alive():
            self._write_thread.join()

        # Chiudi video writer
        if self._color_writer:
            self._color_writer.release()
            self._color_writer = None

        # Salva depth stack
        if self._depth_buffer:
            depth_path = os.path.join(self._session.output_dir, "depth.npy")
            depth_array = np.stack(self._depth_buffer, axis=0)
            np.save(depth_path, depth_array)
            self._session.files["depth_array"] = depth_path
            print(f"[OK] Depth salvato: {depth_path} shape={depth_array.shape}")

        # Salva metadati
        self._session.end_time = datetime.now().isoformat()
        meta = {
            "session_name": self._session.name,
            "start_time": self._session.start_time,
            "end_time": self._session.end_time,
            "frame_count": self._session.frame_count,
            "fps": self._session.fps,
            "files": self._session.files,
            "frames": self._metadata,
        }
        meta_path = os.path.join(self._session.output_dir, "metadata.json")
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)
        self._session.files["metadata"] = meta_path

        duration = self._session.frame_count / max(self._session.fps, 1)
        print(f"[OK] Registrazione terminata: {self._session.frame_count} frame, "
              f"{duration:.1f}s → {self._session.output_dir}")

        return self._session.files.copy()

    def get_elapsed(self) -> float:
        """Ritorna i secondi trascorsi dall'inizio della registrazione."""
        if not self._is_recording or not self._session:
            return 0.0
        return self._session.frame_count / max(self._session.fps, 1)

    def get_frame_count(self) -> int:
        if not self._session:
            return 0
        return self._session.frame_count

    def list_sessions(self) -> list:
        """Lista tutte le sessioni di registrazione salvate."""
        sessions = []
        for d in os.listdir(self.output_dir):
            meta_path = os.path.join(self.output_dir, d, "metadata.json")
            if os.path.exists(meta_path):
                try:
                    with open(meta_path) as f:
                        meta = json.load(f)
                    sessions.append(meta)
                except Exception:
                    pass
        return sorted(sessions, key=lambda x: x.get("start_time", ""), reverse=True)
