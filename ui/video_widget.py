"""
Widget per visualizzazione stream video (colore, depth, IR).
Usa QLabel + QImage per rendering efficiente.
"""
import cv2
import numpy as np
from PyQt5.QtWidgets import QLabel, QSizePolicy
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QImage, QPixmap


class VideoWidget(QLabel):
    """Widget che mostra un frame OpenCV (BGR numpy array)."""

    def __init__(self, label: str = "", parent=None):
        super().__init__(parent)
        self._label = label
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 240)
        self.setStyleSheet("""
            background-color: #0a0a0a;
            border: 1px solid #2a2a2a;
            border-radius: 6px;
            color: #555;
        """)
        self.setText(f"⏳ In attesa stream\n{label}")
        self._current_frame = None

    def update_frame(self, frame: np.ndarray):
        """Aggiorna il widget con un nuovo frame BGR."""
        if frame is None:
            return
        self._current_frame = frame

        h, w = frame.shape[:2]
        widget_w = self.width()
        widget_h = self.height()

        # Scala mantenendo aspect ratio
        scale = min(widget_w / w, widget_h / h)
        new_w = int(w * scale)
        new_h = int(h * scale)

        if new_w <= 0 or new_h <= 0:
            return

        resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)

        # BGR → RGB per Qt
        if len(resized.shape) == 3:
            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            qimg = QImage(rgb.data, new_w, new_h, 3 * new_w, QImage.Format_RGB888)
        else:
            # Grayscale
            qimg = QImage(resized.data, new_w, new_h, new_w, QImage.Format_Grayscale8)

        self.setPixmap(QPixmap.fromImage(qimg))

    def update_depth_colorized(self, depth_color: np.ndarray):
        """Aggiorna con frame depth colorizzato (già BGR)."""
        self.update_frame(depth_color)

    def clear_frame(self):
        self.clear()
        self._current_frame = None
        self.setText(f"⏳ In attesa stream\n{self._label}")
