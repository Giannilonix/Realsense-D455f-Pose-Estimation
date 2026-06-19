"""
Modulo Calibrazione Camera
Supporta: checkerboard, calibrazione intrinseca, distorsione, depth alignment
"""
import cv2
import numpy as np
import json
import os
import time
from datetime import datetime


class CalibrationResult:
    """Contenitore risultati calibrazione."""
    def __init__(self):
        self.camera_matrix = None
        self.dist_coeffs = None
        self.rvecs = None
        self.tvecs = None
        self.rms_error = None
        self.image_size = None
        self.timestamp = None
        self.num_images = 0

    def is_valid(self):
        return self.camera_matrix is not None and self.rms_error is not None

    def to_dict(self):
        return {
            "camera_matrix": self.camera_matrix.tolist() if self.camera_matrix is not None else None,
            "dist_coeffs": self.dist_coeffs.tolist() if self.dist_coeffs is not None else None,
            "rms_error": float(self.rms_error) if self.rms_error is not None else None,
            "image_size": list(self.image_size) if self.image_size is not None else None,
            "timestamp": self.timestamp,
            "num_images": self.num_images,
        }

    @classmethod
    def from_dict(cls, d: dict):
        r = cls()
        if d.get("camera_matrix"):
            r.camera_matrix = np.array(d["camera_matrix"])
        if d.get("dist_coeffs"):
            r.dist_coeffs = np.array(d["dist_coeffs"])
        r.rms_error = d.get("rms_error")
        r.image_size = tuple(d["image_size"]) if d.get("image_size") else None
        r.timestamp = d.get("timestamp")
        r.num_images = d.get("num_images", 0)
        return r


class CameraCalibrator:
    """
    Calibrazione intrinseca camera con pattern checkerboard.
    Supporta acquisizione live o da immagini salvate.
    """

    def __init__(self, board_cols: int = 9, board_rows: int = 6,
                 square_size_mm: float = 25.0):
        self.board_cols = board_cols  # numero quadrati interni per colonna
        self.board_rows = board_rows  # numero quadrati interni per riga
        self.square_size = square_size_mm / 1000.0  # converti in metri

        self.board_size = (board_cols, board_rows)
        self._object_points_template = self._generate_object_points()

        self._collected_object_points = []
        self._collected_image_points = []
        self._captured_images = []

        self.result = CalibrationResult()
        self._calibration_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "calibration", "saved"
        )
        os.makedirs(self._calibration_dir, exist_ok=True)

    def _generate_object_points(self) -> np.ndarray:
        """Genera le coordinate 3D teoriche del pattern."""
        pts = np.zeros((self.board_cols * self.board_rows, 3), np.float32)
        pts[:, :2] = np.mgrid[
            0:self.board_cols, 0:self.board_rows
        ].T.reshape(-1, 2)
        pts *= self.square_size
        return pts

    def detect_pattern(self, frame: np.ndarray) -> tuple:
        """
        Tenta il rilevamento del pattern checkerboard su un frame.
        Returns: (success: bool, corners: np.ndarray | None, annotated_frame: np.ndarray)
        """
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        flags = (
            cv2.CALIB_CB_ADAPTIVE_THRESH
            | cv2.CALIB_CB_NORMALIZE_IMAGE
            | cv2.CALIB_CB_FAST_CHECK
        )
        ret, corners = cv2.findChessboardCorners(gray, self.board_size, flags)

        annotated = frame.copy()
        if ret:
            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
            corners = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
            cv2.drawChessboardCorners(annotated, self.board_size, corners, ret)

            # Overlay verde OK
            cv2.rectangle(annotated, (0, 0), (300, 50), (0, 120, 0), -1)
            cv2.putText(annotated, f"Pattern OK! Immagini: {len(self._collected_image_points)}",
                        (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        else:
            # Overlay rosso
            cv2.rectangle(annotated, (0, 0), (300, 50), (0, 0, 120), -1)
            cv2.putText(annotated, "Pattern non rilevato",
                        (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)

        return ret, corners, annotated

    def capture_frame(self, frame: np.ndarray) -> bool:
        """
        Cattura un frame con pattern valido per la calibrazione.
        Returns: True se aggiunto correttamente.
        """
        ret, corners, _ = self.detect_pattern(frame)
        if not ret:
            return False

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        self._collected_object_points.append(self._object_points_template)
        self._collected_image_points.append(corners)
        self._captured_images.append(frame.copy())
        print(f"[OK] Frame calibrazione aggiunto ({len(self._captured_images)} totali)")
        return True

    def calibrate(self) -> CalibrationResult:
        """
        Esegue la calibrazione con i frame raccolti.
        Minimo 10 frame consigliato.
        """
        n = len(self._collected_image_points)
        if n < 6:
            print(f"[ERROR] Troppo pochi frame: {n} (minimo 6)")
            return self.result

        h, w = self._captured_images[0].shape[:2]
        print(f"[INFO] Calibrando con {n} immagini ({w}x{h})...")

        flags = (
            cv2.CALIB_RATIONAL_MODEL
        )

        rms, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
            self._collected_object_points,
            self._collected_image_points,
            (w, h),
            None, None,
            flags=flags
        )

        self.result = CalibrationResult()
        self.result.camera_matrix = camera_matrix
        self.result.dist_coeffs = dist_coeffs
        self.result.rvecs = rvecs
        self.result.tvecs = tvecs
        self.result.rms_error = rms
        self.result.image_size = (w, h)
        self.result.timestamp = datetime.now().isoformat()
        self.result.num_images = n

        print(f"[OK] Calibrazione completata. RMS error: {rms:.4f}")
        return self.result

    def undistort_frame(self, frame: np.ndarray) -> np.ndarray:
        """Applica la correzione distorsione a un frame."""
        if not self.result.is_valid():
            return frame
        h, w = frame.shape[:2]
        new_mtx, roi = cv2.getOptimalNewCameraMatrix(
            self.result.camera_matrix, self.result.dist_coeffs,
            (w, h), 1, (w, h)
        )
        undistorted = cv2.undistort(
            frame, self.result.camera_matrix,
            self.result.dist_coeffs, None, new_mtx
        )
        x, y, rw, rh = roi
        if rw > 0 and rh > 0:
            undistorted = undistorted[y:y+rh, x:x+rw]
            undistorted = cv2.resize(undistorted, (w, h))
        return undistorted

    def save(self, filename: str = None) -> str:
        """Salva i risultati della calibrazione su file JSON."""
        if not self.result.is_valid():
            raise ValueError("Nessuna calibrazione valida da salvare")
        if filename is None:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"calibration_{ts}.json"
        path = os.path.join(self._calibration_dir, filename)
        with open(path, "w") as f:
            json.dump(self.result.to_dict(), f, indent=2)
        print(f"[OK] Calibrazione salvata: {path}")
        return path

    def load(self, path: str) -> bool:
        """Carica una calibrazione salvata."""
        try:
            with open(path) as f:
                data = json.load(f)
            self.result = CalibrationResult.from_dict(data)
            print(f"[OK] Calibrazione caricata: {path} (RMS={self.result.rms_error:.4f})")
            return True
        except Exception as e:
            print(f"[ERROR] Caricamento calibrazione: {e}")
            return False

    def list_saved(self) -> list:
        """Lista tutte le calibrazioni salvate."""
        files = []
        for f in os.listdir(self._calibration_dir):
            if f.endswith(".json"):
                files.append(os.path.join(self._calibration_dir, f))
        return sorted(files)

    def reset(self):
        """Resetta i dati di calibrazione raccolti."""
        self._collected_object_points.clear()
        self._collected_image_points.clear()
        self._captured_images.clear()
        print("[OK] Dati calibrazione resettati")

    @property
    def num_captured(self) -> int:
        return len(self._captured_images)
