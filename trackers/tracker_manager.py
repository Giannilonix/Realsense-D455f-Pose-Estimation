"""
Gestisce più tracker simultaneamente.
Ogni tracker viene eseguito in thread separato per performance.
"""
import threading
import numpy as np
import cv2
from typing import Dict, List
from .base_tracker import BaseTracker, PoseResult


class TrackerManager:
    """Esegue uno o più tracker in parallelo su ogni frame."""

    def __init__(self):
        self._trackers: Dict[str, BaseTracker] = {}
        self._results: Dict[str, List[PoseResult]] = {}
        self._lock = threading.Lock()

    def add_tracker(self, name: str, tracker: BaseTracker) -> bool:
        if tracker.initialize():
            self._trackers[name] = tracker
            self._results[name] = []
            return True
        return False

    def remove_tracker(self, name: str):
        if name in self._trackers:
            self._trackers[name].release()
            del self._trackers[name]
            del self._results[name]

    def process_frame(self, frame: np.ndarray,
                      depth_frame: np.ndarray = None) -> dict:
        """Esegue tutti i tracker attivi, in parallelo."""
        if not self._trackers:
            return {}

        all_results = {}
        threads = []

        def run_tracker(name, tracker):
            try:
                res = tracker.process(frame, depth_frame)
                all_results[name] = res
            except Exception as e:
                print(f"[ERROR] Tracker {name}: {e}")
                all_results[name] = []

        for name, tracker in list(self._trackers.items()):
            t = threading.Thread(target=run_tracker, args=(name, tracker),
                                 daemon=True)
            threads.append(t)
            t.start()

        for t in threads:
            t.join(timeout=0.5)  # Max 500ms per tracker

        with self._lock:
            self._results.update(all_results)

        return all_results.copy()

    def draw_all(self, frame: np.ndarray) -> np.ndarray:
        """Disegna i risultati di tutti i tracker sul frame."""
        annotated = frame.copy()
        with self._lock:
            for name, tracker in self._trackers.items():
                results = self._results.get(name, [])
                if results:
                    annotated = tracker.draw(annotated, results)
        return annotated

    def get_active_trackers(self) -> list:
        return list(self._trackers.keys())

    def release_all(self):
        for tracker in self._trackers.values():
            tracker.release()
        self._trackers.clear()
        self._results.clear()
