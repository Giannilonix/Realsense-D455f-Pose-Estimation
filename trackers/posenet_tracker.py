"""
Tracker PoseNet via TensorFlow Hub o ONNX (MoveNet)
Usa MoveNet Thunder/Lightning come sostituto moderno di PoseNet
"""
import numpy as np
import cv2
from .base_tracker import BaseTracker, PoseResult, Keypoint

try:
    import tensorflow as tf
    import tensorflow_hub as hub
    TF_AVAILABLE = True
except ImportError:
    TF_AVAILABLE = False

COCO_KEYPOINTS = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
]

COCO_CONNECTIONS = [
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
]

MOVENET_THUNDER_URL = "https://tfhub.dev/google/movenet/singlepose/thunder/4"
MOVENET_LIGHTNING_URL = "https://tfhub.dev/google/movenet/singlepose/lightning/4"


class PoseNetTracker(BaseTracker):
    """
    Tracker PoseNet/MoveNet via TensorFlow Hub.
    Modelli: 'lightning' (veloce), 'thunder' (accurato)
    """

    INPUT_SIZE = {"lightning": 192, "thunder": 256}

    def __init__(self, model: str = "lightning", min_confidence: float = 0.3):
        super().__init__()
        self.model_type = model.lower()
        self.min_confidence = min_confidence
        self._model = None
        self._input_size = self.INPUT_SIZE.get(self.model_type, 192)

    def initialize(self) -> bool:
        if not TF_AVAILABLE:
            print("[ERROR] TensorFlow non installato.")
            print("  pip install tensorflow tensorflow-hub")
            return False
        try:
            url = (MOVENET_THUNDER_URL if self.model_type == "thunder"
                   else MOVENET_LIGHTNING_URL)
            print(f"[INFO] Caricamento MoveNet {self.model_type} da TFHub...")
            module = hub.load(url)
            self._model = module.signatures["serving_default"]
            self._initialized = True
            print(f"[OK] MoveNet/{self.model_type} inizializzato")
            return True
        except Exception as e:
            print(f"[ERROR] PoseNet/MoveNet init: {e}")
            return False

    def _preprocess(self, frame: np.ndarray) -> np.ndarray:
        img = cv2.resize(frame, (self._input_size, self._input_size))
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img = np.expand_dims(img, axis=0).astype(np.int32)
        return img

    def process(self, frame: np.ndarray,
                depth_frame: np.ndarray = None) -> list:
        if not self._initialized or self._model is None:
            return []
        try:
            import tensorflow as tf
            h, w = frame.shape[:2]
            inp = self._preprocess(frame)
            outputs = self._model(tf.constant(inp))
            keypoints_with_scores = outputs["output_0"].numpy()
            # Shape: [1, 1, 17, 3] → (y, x, confidence)
            kps = keypoints_with_scores[0, 0]

            keypoints = []
            for i, (ky, kx, conf) in enumerate(kps):
                px, py = int(kx * w), int(ky * h)
                depth_val = 0.0
                if depth_frame is not None and 0 <= py < depth_frame.shape[0] and 0 <= px < depth_frame.shape[1]:
                    depth_val = float(depth_frame[py, px]) * self.depth_scale
                keypoints.append(Keypoint(
                    name=COCO_KEYPOINTS[i] if i < len(COCO_KEYPOINTS) else f"kp_{i}",
                    x=float(px), y=float(py),
                    z=depth_val, confidence=float(conf),
                ))

            valid = [k for k in keypoints if k.confidence > self.min_confidence]
            if not valid:
                return []

            pose = PoseResult(
                keypoints=keypoints,
                confidence=float(np.mean([k.confidence for k in keypoints])),
                tracker_name=f"MoveNet/{self.model_type}",
            )
            return [pose]
        except Exception as e:
            print(f"[ERROR] PoseNet process: {e}")
            return []

    def draw(self, frame: np.ndarray, results: list) -> np.ndarray:
        annotated = frame.copy()
        for pose in results:
            for kp in pose.keypoints:
                if kp.confidence > self.min_confidence:
                    cv2.circle(annotated, (int(kp.x), int(kp.y)), 5,
                               (255, 140, 0), -1)
            for a_idx, b_idx in COCO_CONNECTIONS:
                if a_idx < len(pose.keypoints) and b_idx < len(pose.keypoints):
                    a, b = pose.keypoints[a_idx], pose.keypoints[b_idx]
                    if a.confidence > self.min_confidence and b.confidence > self.min_confidence:
                        cv2.line(annotated, (int(a.x), int(a.y)),
                                 (int(b.x), int(b.y)), (255, 165, 0), 2)
        return annotated

    def release(self):
        self._model = None
        self._initialized = False
