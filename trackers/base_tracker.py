"""Interfaccia base per tutti i tracker di pose."""
import numpy as np
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Keypoint:
    name: str
    x: float  # pixel x
    y: float  # pixel y
    z: float = 0.0  # profondità (se disponibile)
    confidence: float = 0.0


@dataclass
class PoseResult:
    keypoints: List[Keypoint] = field(default_factory=list)
    bounding_box: Optional[tuple] = None  # (x, y, w, h)
    confidence: float = 0.0
    tracker_name: str = ""


class BaseTracker(ABC):
    """Interfaccia astratta per tracker di pose."""

    def __init__(self):
        self._enabled = False
        self._initialized = False
        self.depth_scale = 0.001  # Metres per raw depth unit; set from the camera.

    @abstractmethod
    def initialize(self) -> bool:
        """Inizializza il modello. Returns True se successo."""
        pass

    @abstractmethod
    def process(self, frame: np.ndarray,
                depth_frame: np.ndarray = None) -> List[PoseResult]:
        """
        Elabora un frame e ritorna lista di pose rilevate.
        """
        pass

    @abstractmethod
    def draw(self, frame: np.ndarray,
             results: List[PoseResult]) -> np.ndarray:
        """Disegna le pose sull'immagine e ritorna il frame annotato."""
        pass

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def release(self):
        """Rilascia risorse del modello."""
        pass
