"""
Pannello UI per selezione e controllo dei tracker di pose.
"""
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel,
    QPushButton, QCheckBox, QComboBox, QSlider, QSpinBox,
    QTextEdit, QScrollArea
)
from PyQt5.QtCore import Qt, pyqtSignal, pyqtSlot
from trackers.tracker_manager import TrackerManager
from trackers.mediapipe_tracker import MediaPipeTracker, MEDIAPIPE_AVAILABLE
from trackers.posenet_tracker import PoseNetTracker, TF_AVAILABLE
from trackers.mmpose_tracker import MMPoseTracker, MMPOSE_AVAILABLE


class TrackingPanel(QWidget):
    """Pannello configurazione e attivazione tracker di pose."""

    tracker_changed = pyqtSignal(TrackerManager)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = TrackerManager()
        self._active_trackers = {}
        self._setup_ui()

    def get_manager(self) -> TrackerManager:
        return self._manager

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # --- MediaPipe ---
        group_mp = QGroupBox("MediaPipe BlazePose")
        mp_layout = QVBoxLayout(group_mp)

        self._chk_mp = QCheckBox("Abilita MediaPipe")
        self._chk_mp.setEnabled(MEDIAPIPE_AVAILABLE)
        if not MEDIAPIPE_AVAILABLE:
            self._chk_mp.setText("MediaPipe (non installato)")
        self._chk_mp.toggled.connect(lambda c: self._toggle_tracker("mediapipe", c))
        mp_layout.addWidget(self._chk_mp)

        mp_model_row = QHBoxLayout()
        mp_model_row.addWidget(QLabel("Modello:"))
        self._cmb_mp_model = QComboBox()
        self._cmb_mp_model.addItems(["lite", "full", "heavy"])
        self._cmb_mp_model.setCurrentIndex(1)
        mp_model_row.addWidget(self._cmb_mp_model)
        mp_layout.addLayout(mp_model_row)
        layout.addWidget(group_mp)

        # --- MoveNet/PoseNet ---
        group_pn = QGroupBox("MoveNet / PoseNet (TensorFlow)")
        pn_layout = QVBoxLayout(group_pn)

        self._chk_pn = QCheckBox("Abilita MoveNet")
        self._chk_pn.setEnabled(TF_AVAILABLE)
        if not TF_AVAILABLE:
            self._chk_pn.setText("MoveNet (TF non installato)")
        self._chk_pn.toggled.connect(lambda c: self._toggle_tracker("posenet", c))
        pn_layout.addWidget(self._chk_pn)

        pn_model_row = QHBoxLayout()
        pn_model_row.addWidget(QLabel("Variante:"))
        self._cmb_pn_model = QComboBox()
        self._cmb_pn_model.addItems(["lightning", "thunder"])
        pn_model_row.addWidget(self._cmb_pn_model)
        pn_layout.addLayout(pn_model_row)
        layout.addWidget(group_pn)

        # --- MMPose ---
        group_mm = QGroupBox("MMPose (OpenMMLab)")
        mm_layout = QVBoxLayout(group_mm)

        self._chk_mm = QCheckBox("Abilita MMPose")
        self._chk_mm.setEnabled(MMPOSE_AVAILABLE)
        if not MMPOSE_AVAILABLE:
            self._chk_mm.setText("MMPose (non installato)")
        self._chk_mm.toggled.connect(lambda c: self._toggle_tracker("mmpose", c))
        mm_layout.addWidget(self._chk_mm)

        mm_row = QHBoxLayout()
        mm_row.addWidget(QLabel("Modello:"))
        self._cmb_mm_model = QComboBox()
        self._cmb_mm_model.addItems(["human", "wholebody", "hand", "face"])
        mm_row.addWidget(self._cmb_mm_model)

        mm_row.addWidget(QLabel("Device:"))
        self._cmb_mm_device = QComboBox()
        self._cmb_mm_device.addItems(["cpu", "cuda:0"])
        mm_row.addWidget(self._cmb_mm_device)
        mm_layout.addLayout(mm_row)
        layout.addWidget(group_mm)

        # --- Opzioni comuni ---
        group_opts = QGroupBox("Opzioni Rendering")
        opts_layout = QVBoxLayout(group_opts)

        conf_row = QHBoxLayout()
        conf_row.addWidget(QLabel("Min Confidence:"))
        self._slider_conf = QSlider(Qt.Horizontal)
        self._slider_conf.setRange(10, 90)
        self._slider_conf.setValue(30)
        self._lbl_conf = QLabel("0.30")
        self._slider_conf.valueChanged.connect(
            lambda v: self._lbl_conf.setText(f"{v/100:.2f}")
        )
        conf_row.addWidget(self._slider_conf)
        conf_row.addWidget(self._lbl_conf)
        opts_layout.addLayout(conf_row)

        self._chk_depth_annot = QCheckBox("Mostra profondità keypoint")
        self._chk_depth_annot.setChecked(True)
        opts_layout.addWidget(self._chk_depth_annot)

        self._chk_show_names = QCheckBox("Mostra nomi keypoint")
        opts_layout.addWidget(self._chk_show_names)
        layout.addWidget(group_opts)

        # --- Log status ---
        group_log = QGroupBox("Status Tracker")
        log_layout = QVBoxLayout(group_log)
        self._txt_log = QTextEdit()
        self._txt_log.setReadOnly(True)
        self._txt_log.setMaximumHeight(100)
        self._txt_log.setStyleSheet("""
            QTextEdit {
                background: #141414; color: #80c080;
                border: 1px solid #2a2a2a; border-radius: 4px;
                font-family: 'Courier New', monospace; font-size: 11px;
            }
        """)
        log_layout.addWidget(self._txt_log)
        layout.addWidget(group_log)

        self._btn_release = QPushButton("🔌 Rilascia tutti i tracker")
        self._btn_release.setObjectName("btn_danger")
        self._btn_release.clicked.connect(self._release_all)
        layout.addWidget(self._btn_release)

        layout.addStretch()

    @pyqtSlot(str, bool)
    def _toggle_tracker(self, tracker_name: str, enabled: bool):
        if enabled:
            self._init_tracker(tracker_name)
        else:
            self._manager.remove_tracker(tracker_name)
            self._log(f"⏹ {tracker_name} disabilitato")
            self.tracker_changed.emit(self._manager)

    def _init_tracker(self, name: str):
        self._log(f"⏳ Inizializzazione {name}...")

        if name == "mediapipe":
            model = self._cmb_mp_model.currentText()
            conf = self._slider_conf.value() / 100.0
            tracker = MediaPipeTracker(model=model, min_confidence=conf)

        elif name == "posenet":
            model = self._cmb_pn_model.currentText()
            conf = self._slider_conf.value() / 100.0
            tracker = PoseNetTracker(model=model, min_confidence=conf)

        elif name == "mmpose":
            model = self._cmb_mm_model.currentText()
            device = self._cmb_mm_device.currentText()
            conf = self._slider_conf.value() / 100.0
            tracker = MMPoseTracker(model=model, device=device, min_confidence=conf)
        else:
            return

        ok = self._manager.add_tracker(name, tracker)
        if ok:
            self._log(f"✓ {name} attivo")
        else:
            self._log(f"❌ {name} fallito - controlla i log")
            # Deseleziona il checkbox
            chk_map = {
                "mediapipe": self._chk_mp,
                "posenet": self._chk_pn,
                "mmpose": self._chk_mm,
            }
            chk = chk_map.get(name)
            if chk:
                chk.blockSignals(True)
                chk.setChecked(False)
                chk.blockSignals(False)

        self.tracker_changed.emit(self._manager)

    @pyqtSlot()
    def _release_all(self):
        self._manager.release_all()
        for chk in [self._chk_mp, self._chk_pn, self._chk_mm]:
            chk.blockSignals(True)
            chk.setChecked(False)
            chk.blockSignals(False)
        self._log("Tutti i tracker rilasciati")
        self.tracker_changed.emit(self._manager)

    def _log(self, msg: str):
        self._txt_log.append(msg)

    def get_show_depth(self) -> bool:
        return self._chk_depth_annot.isChecked()

    def get_show_names(self) -> bool:
        return self._chk_show_names.isChecked()
