"""
Tracker MediaPipe Pose
Supporta: BlazePose (Lite, Full, Heavy)
"""
import os
import time
import numpy as np
import cv2
from .base_tracker import BaseTracker, PoseResult, Keypoint

try:
    import mediapipe as mp
    MEDIAPIPE_AVAILABLE = True
except ImportError:
    MEDIAPIPE_AVAILABLE = False


MEDIAPIPE_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26),
    (25, 27), (26, 28), (27, 29), (28, 30), (29, 31), (30, 32),
    (15, 17), (15, 19), (15, 21), (16, 18), (16, 20), (16, 22),
]

KEYPOINT_NAMES = [
    "nose", "left_eye_inner", "left_eye", "left_eye_outer",
    "right_eye_inner", "right_eye", "right_eye_outer",
    "left_ear", "right_ear", "mouth_left", "mouth_right",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_pinky", "right_pinky",
    "left_index", "right_index", "left_thumb", "right_thumb",
    "left_hip", "right_hip", "left_knee", "right_knee",
    "left_ankle", "right_ankle", "left_heel", "right_heel",
    "left_foot_index", "right_foot_index",
]


class MediaPipeTracker(BaseTracker):
    """
    Tracker di pose usando MediaPipe BlazePose.
    Modelli: 'lite', 'full', 'heavy'
    """

    MODEL_COMPLEXITY = {"lite": 0, "full": 1, "heavy": 2}

    def __init__(self, model: str = "full", min_confidence: float = 0.5):
        super().__init__()
        self.model_type = model.lower()
        self.min_confidence = min_confidence
        self._pose = None
        self._mp_pose = None
        self._mp_drawing = None
        self._mp_drawing_styles = None
        self._api = None
        self._timestamp_ms = 0

    def initialize(self) -> bool:
        if not MEDIAPIPE_AVAILABLE:
            print("[ERROR] MediaPipe non installato: pip install mediapipe")
            return False
        try:
            if hasattr(mp, "solutions"):
                return self._initialize_solutions()
            return self._initialize_tasks()
        except Exception as e:
            print(f"[ERROR] MediaPipe init: {e}")
            return False

    def _initialize_solutions(self) -> bool:
        self._mp_pose = mp.solutions.pose
        self._mp_drawing = mp.solutions.drawing_utils
        self._mp_drawing_styles = mp.solutions.drawing_styles
        complexity = self.MODEL_COMPLEXITY.get(self.model_type, 1)
        self._pose = self._mp_pose.Pose(
            static_image_mode=False,
            model_complexity=complexity,
            smooth_landmarks=True,
            enable_segmentation=False,
            min_detection_confidence=self.min_confidence,
            min_tracking_confidence=self.min_confidence,
        )
        self._api = "solutions"
        self._initialized = True
        print(f"[OK] MediaPipe Pose inizializzato ({self.model_type}, solutions)")
        return True

    def _initialize_tasks(self) -> bool:
        try:
            from mediapipe.tasks.python import BaseOptions, vision

            model_path = self._find_task_model()
            if not model_path:
                print("[ERROR] MediaPipe Tasks: modello pose .task mancante")
                print("        Atteso: assets/pose_landmarker_full.task")
                print("        Oppure imposta MP_POSE_MODEL=/percorso/modello.task")
                return False

            complexity = self.MODEL_COMPLEXITY.get(self.model_type, 1)
            options = vision.PoseLandmarkerOptions(
                base_options=BaseOptions(
                    model_asset_path=model_path,
                    delegate=BaseOptions.Delegate.CPU,
                ),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=self.min_confidence,
                min_pose_presence_confidence=self.min_confidence,
                min_tracking_confidence=self.min_confidence,
                output_segmentation_masks=False,
            )
            self._pose = vision.PoseLandmarker.create_from_options(options)
            self._mp_pose = vision.PoseLandmarksConnections
            self._api = "tasks"
            self._timestamp_ms = int(time.time() * 1000)
            self._initialized = True
            print(f"[OK] MediaPipe Pose inizializzato ({self.model_type}, tasks)")
            return True
        except Exception as e:
            print(f"[ERROR] MediaPipe Tasks init: {e}")
            return False

    def _find_task_model(self) -> str:
        env_path = os.environ.get("MP_POSE_MODEL")
        if env_path and os.path.exists(env_path):
            return env_path

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        assets = os.path.join(root, "assets")
        names = [
            f"pose_landmarker_{self.model_type}.task",
            "pose_landmarker_full.task",
            "pose_landmarker_lite.task",
            "pose_landmarker_heavy.task",
        ]
        for name in names:
            path = os.path.join(assets, name)
            if os.path.exists(path):
                return path
        return ""

    def process(self, frame: np.ndarray,
                depth_frame: np.ndarray = None) -> list:
        if not self._initialized or self._pose is None:
            return []
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        if self._api == "tasks":
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            self._timestamp_ms += 33
            mp_results = self._pose.detect_for_video(image, self._timestamp_ms)
            landmarks = mp_results.pose_landmarks[0] if mp_results.pose_landmarks else None
        else:
            rgb.flags.writeable = False
            mp_results = self._pose.process(rgb)
            rgb.flags.writeable = True
            landmarks = mp_results.pose_landmarks.landmark if mp_results.pose_landmarks else None

        if not landmarks:
            return []

        h, w = frame.shape[:2]
        keypoints = []
        for i, lm in enumerate(landmarks):
            px, py = int(lm.x * w), int(lm.y * h)
            # Profondità da depth frame se disponibile
            depth_val = 0.0
            if depth_frame is not None and 0 <= py < depth_frame.shape[0] and 0 <= px < depth_frame.shape[1]:
                depth_val = float(depth_frame[py, px]) * self.depth_scale
            confidence = getattr(lm, "visibility", None)
            if confidence is None:
                confidence = getattr(lm, "presence", 1.0)
            keypoints.append(Keypoint(
                name=KEYPOINT_NAMES[i] if i < len(KEYPOINT_NAMES) else f"kp_{i}",
                x=float(px), y=float(py),
                z=depth_val,
                confidence=float(confidence),
            ))

        pose = PoseResult(
            keypoints=keypoints,
            confidence=float(np.mean([k.confidence for k in keypoints])),
            tracker_name="MediaPipe",
        )
        if self._api == "solutions":
            pose._mp_landmarks = mp_results.pose_landmarks
        return [pose]

    def draw(self, frame: np.ndarray, results: list) -> np.ndarray:
        if not results:
            return frame
        annotated = frame.copy()
        for pose in results:
            if self._api == "solutions" and hasattr(pose, "_mp_landmarks") and self._mp_pose:
                self._mp_drawing.draw_landmarks(
                    annotated,
                    pose._mp_landmarks,
                    self._mp_pose.POSE_CONNECTIONS,
                    landmark_drawing_spec=self._mp_drawing_styles.get_default_pose_landmarks_style(),
                )
            else:
                # Fallback disegno manuale
                h, w = annotated.shape[:2]
                for kp in pose.keypoints:
                    if kp.confidence > 0.3:
                        cv2.circle(annotated, (int(kp.x), int(kp.y)), 4,
                                   (0, 255, 100), -1)
                for a_idx, b_idx in MEDIAPIPE_CONNECTIONS:
                    if a_idx < len(pose.keypoints) and b_idx < len(pose.keypoints):
                        a, b = pose.keypoints[a_idx], pose.keypoints[b_idx]
                        if a.confidence > 0.3 and b.confidence > 0.3:
                            cv2.line(annotated, (int(a.x), int(a.y)),
                                     (int(b.x), int(b.y)), (0, 200, 80), 2)
        return annotated

    def release(self):
        if self._pose:
            self._pose.close()
            self._pose = None
        self._initialized = False
