"""
Widget avatar 2D guidato dai landmark di pose.
"""
from PyQt5.QtCore import Qt, QPointF
from PyQt5.QtGui import QColor, QPainter, QPen, QBrush, QFont
from PyQt5.QtWidgets import QWidget, QSizePolicy


class AvatarWidget(QWidget):
    """Disegna un avatar stilizzato usando i keypoint del tracker."""

    BONES = [
        ("left_shoulder", "right_shoulder"),
        ("left_shoulder", "left_elbow"),
        ("left_elbow", "left_wrist"),
        ("right_shoulder", "right_elbow"),
        ("right_elbow", "right_wrist"),
        ("left_shoulder", "left_hip"),
        ("right_shoulder", "right_hip"),
        ("left_hip", "right_hip"),
        ("left_hip", "left_knee"),
        ("left_knee", "left_ankle"),
        ("right_hip", "right_knee"),
        ("right_knee", "right_ankle"),
        ("nose", "left_shoulder"),
        ("nose", "right_shoulder"),
    ]

    def __init__(self, label: str = "Avatar", parent=None):
        super().__init__(parent)
        self._label = label
        self._points = {}
        self._frame_size = None
        self.setMinimumSize(280, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("""
            background-color: #0a0a0a;
            border: 1px solid #2a2a2a;
            border-radius: 6px;
        """)

    def update_pose_results(self, results: dict, frame_shape=None):
        pose = None
        for poses in (results or {}).values():
            if poses:
                pose = poses[0]
                break

        self._frame_size = None
        self._points = {}
        if frame_shape is not None and len(frame_shape) >= 2:
            self._frame_size = (frame_shape[1], frame_shape[0])

        if pose:
            for kp in pose.keypoints:
                if kp.confidence > 0.25:
                    self._points[kp.name] = (kp.x, kp.y, kp.z, kp.confidence)
        self.update()

    def clear_pose(self):
        self._points = {}
        self._frame_size = None
        self.update()

    def _map_point(self, name: str):
        if name not in self._points or not self._frame_size:
            return None
        x, y, _z, _conf = self._points[name]
        fw, fh = self._frame_size
        if fw <= 0 or fh <= 0:
            return None

        margin = 28
        w = max(1, self.width() - margin * 2)
        h = max(1, self.height() - margin * 2)
        scale = min(w / fw, h / fh)
        off_x = (self.width() - fw * scale) * 0.5
        off_y = (self.height() - fh * scale) * 0.5
        return QPointF(off_x + x * scale, off_y + y * scale)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0a0a0a"))

        painter.setPen(QPen(QColor("#3a3a3a"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        painter.setFont(QFont("Arial", 11, QFont.Bold))
        painter.setPen(QColor("#a0a0a0"))
        painter.drawText(12, 22, self._label)

        if not self._points:
            painter.setFont(QFont("Arial", 12))
            painter.setPen(QColor("#555"))
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "In attesa landmark\nabilita MediaPipe")
            return

        bone_pen = QPen(QColor("#00d1b2"), 5, Qt.SolidLine, Qt.RoundCap)
        joint_pen = QPen(QColor("#071a18"), 2)
        joint_brush = QBrush(QColor("#f2fffb"))
        head_brush = QBrush(QColor("#ffd166"))

        painter.setPen(bone_pen)
        for a, b in self.BONES:
            pa = self._map_point(a)
            pb = self._map_point(b)
            if pa and pb:
                painter.drawLine(pa, pb)

        for name in self._points:
            p = self._map_point(name)
            if not p:
                continue
            radius = 7 if name == "nose" else 5
            painter.setPen(joint_pen)
            painter.setBrush(head_brush if name == "nose" else joint_brush)
            painter.drawEllipse(p, radius, radius)
