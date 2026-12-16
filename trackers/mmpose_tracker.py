"""
Tracker MMPose (OpenMMLab)
Usa MMPoseInferencer per una API semplificata
"""
import numpy as np
import cv2
from .base_tracker import BaseTracker, PoseResult, Keypoint

try:
    from mmpose.apis import MMPoseInferencer
    MMPOSE_AVAILABLE = True
except ImportError:
    MMPOSE_AVAILABLE = False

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


class MMPoseTracker(BaseTracker):
    """
    Tracker di pose tramite MMPoseInferencer.
    Modelli disponibili: 'human', 'hand', 'face', 'wholebody'
    Per Jetson Orin: usa device='cuda:0'
    """

    def __init__(self, model: str = "human", device: str = "cpu",
                 min_confidence: float = 0.3):
        super().__init__()
        self.model_type = model
        self.device = device
        self.min_confidence = min_confidence
        self._inferencer = None

    def initialize(self) -> bool:
        if not MMPOSE_AVAILABLE:
            print("[ERROR] MMPose non installato.")
            print("  pip install mmpose mmcv mmdet")
            return False
        try:
            print(f"[INFO] Caricamento MMPose ({self.model_type}) su {self.device}...")
            self._inferencer = MMPoseInferencer(
                pose2d=self.model_type,
                device=self.device,
            )
            self._initialized = True
            print(f"[OK] MMPose inizializzato: {self.model_type}")
            return True
        except Exception as e:
            print(f"[ERROR] MMPose init: {e}")
            return False

    def process(self, frame: np.ndarray,
                depth_frame: np.ndarray = None) -> list:
        if not self._initialized or self._inferencer is None:
            return []
        try:
            h, w = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            gen = self._inferencer(rgb, return_vis=False, show=False)
            result_dict = next(gen)

            predictions = result_dict.get("predictions", [])
            if not predictions:
                return []

            results = []
            for person in predictions[0]:
                kps = person.get("keypoints", [])
                scores = person.get("keypoint_scores", [])
                if not kps:
                    continue
                keypoints = []
                for i, (kp, score) in enumerate(zip(kps, scores)):
                    px, py = float(kp[0]), float(kp[1])
                    depth_val = 0.0
                    iy, ix = int(py), int(px)
                    if depth_frame is not None and 0 <= iy < depth_frame.shape[0] and 0 <= ix < depth_frame.shape[1]:
                        depth_val = float(depth_frame[iy, ix]) * self.depth_scale
                    keypoints.append(Keypoint(
                        name=COCO_KEYPOINTS[i] if i < len(COCO_KEYPOINTS) else f"kp_{i}",
                        x=px, y=py, z=depth_val, confidence=float(score),
                    ))
                bbox = person.get("bbox", None)
                bb = tuple(bbox[0][:4]) if bbox is not None else None
                pose = PoseResult(
                    keypoints=keypoints,
                    bounding_box=bb,
                    confidence=float(np.mean(scores)) if scores else 0.0,
                    tracker_name="MMPose",
                )
                results.append(pose)
            return results

        except Exception as e:
            print(f"[ERROR] MMPose process: {e}")
            return []

    def draw(self, frame: np.ndarray, results: list) -> np.ndarray:
        annotated = frame.copy()
        colors = [(0, 120, 255), (0, 200, 100), (200, 50, 255)]
        for i, pose in enumerate(results):
            color = colors[i % len(colors)]
            if pose.bounding_box:
                x, y, x2, y2 = [int(v) for v in pose.bounding_box]
                cv2.rectangle(annotated, (x, y), (x2, y2), color, 2)

            for kp in pose.keypoints:
                if kp.confidence > self.min_confidence:
                    cv2.circle(annotated, (int(kp.x), int(kp.y)), 5, color, -1)

            for a_idx, b_idx in COCO_CONNECTIONS:
                if a_idx < len(pose.keypoints) and b_idx < len(pose.keypoints):
                    a, b = pose.keypoints[a_idx], pose.keypoints[b_idx]
                    if a.confidence > self.min_confidence and b.confidence > self.min_confidence:
                        cv2.line(annotated, (int(a.x), int(a.y)),
                                 (int(b.x), int(b.y)), color, 2)
        return annotated

    def release(self):
        self._inferencer = None
        self._initialized = False
