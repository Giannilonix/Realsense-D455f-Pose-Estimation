"""
Pannello UI per calibrazione camera.
"""
import cv2
import numpy as np
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel,
    QPushButton, QSpinBox, QDoubleSpinBox, QFileDialog,
    QTextEdit, QProgressBar, QComboBox
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot
from calibration.calibrator import CameraCalibrator


class CalibrationPanel(QWidget):
    """Pannello per calibrazione intrinseca camera con checkerboard."""

    calibration_done = pyqtSignal(dict)  # emette i parametri calibrazione

    def __init__(self, parent=None):
        super().__init__(parent)
        self._calibrator = CameraCalibrator()
        self._current_frame = None
        self._auto_capture = False
        self._auto_timer = QTimer()
        self._auto_timer.timeout.connect(self._auto_capture_tick)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # --- Configurazione pattern ---
        group_pattern = QGroupBox("Configurazione Pattern")
        pattern_layout = QHBoxLayout(group_pattern)

        pattern_layout.addWidget(QLabel("Colonne:"))
        self._sb_cols = QSpinBox()
        self._sb_cols.setRange(3, 20)
        self._sb_cols.setValue(9)
        pattern_layout.addWidget(self._sb_cols)

        pattern_layout.addWidget(QLabel("Righe:"))
        self._sb_rows = QSpinBox()
        self._sb_rows.setRange(3, 20)
        self._sb_rows.setValue(6)
        pattern_layout.addWidget(self._sb_rows)

        pattern_layout.addWidget(QLabel("Quadrato (mm):"))
        self._sb_square = QDoubleSpinBox()
        self._sb_square.setRange(5.0, 200.0)
        self._sb_square.setValue(25.0)
        self._sb_square.setSingleStep(1.0)
        pattern_layout.addWidget(self._sb_square)
        layout.addWidget(group_pattern)

        # --- Controlli acquisizione ---
        group_acq = QGroupBox("Acquisizione Frame")
        acq_layout = QVBoxLayout(group_acq)

        btn_row = QHBoxLayout()
        self._btn_capture = QPushButton("📸 Cattura Frame")
        self._btn_capture.setObjectName("btn_primary")
        self._btn_capture.clicked.connect(self._capture_frame)
        btn_row.addWidget(self._btn_capture)

        self._btn_auto = QPushButton("⏱ Auto (2s)")
        self._btn_auto.setCheckable(True)
        self._btn_auto.clicked.connect(self._toggle_auto)
        btn_row.addWidget(self._btn_auto)

        self._btn_reset = QPushButton("🗑 Reset")
        self._btn_reset.clicked.connect(self._reset_calibration)
        btn_row.addWidget(self._btn_reset)
        acq_layout.addLayout(btn_row)

        self._progress = QProgressBar()
        self._progress.setRange(0, 20)
        self._progress.setValue(0)
        self._progress.setFormat("Frame acquisiti: %v/20")
        self._progress.setStyleSheet("""
            QProgressBar {
                background: #2a2a2a; border-radius: 4px; height: 20px; text-align: center;
            }
            QProgressBar::chunk { background: #01696f; border-radius: 4px; }
        """)
        acq_layout.addWidget(self._progress)
        layout.addWidget(group_acq)

        # --- Calibrazione ---
        group_calib = QGroupBox("Calibrazione")
        calib_layout = QVBoxLayout(group_calib)

        btn_calib_row = QHBoxLayout()
        self._btn_calibrate = QPushButton("🔬 Esegui Calibrazione")
        self._btn_calibrate.setObjectName("btn_primary")
        self._btn_calibrate.clicked.connect(self._run_calibration)
        self._btn_calibrate.setEnabled(False)
        btn_calib_row.addWidget(self._btn_calibrate)

        self._btn_save = QPushButton("💾 Salva")
        self._btn_save.clicked.connect(self._save_calibration)
        self._btn_save.setEnabled(False)
        btn_calib_row.addWidget(self._btn_save)

        self._btn_load = QPushButton("📂 Carica")
        self._btn_load.clicked.connect(self._load_calibration)
        btn_calib_row.addWidget(self._btn_load)
        calib_layout.addLayout(btn_calib_row)

        self._lbl_rms = QLabel("RMS Error: —")
        self._lbl_rms.setObjectName("label_value")
        calib_layout.addWidget(self._lbl_rms)
        layout.addWidget(group_calib)

        # --- Output risultati ---
        group_results = QGroupBox("Parametri Camera")
        results_layout = QVBoxLayout(group_results)
        self._txt_results = QTextEdit()
        self._txt_results.setReadOnly(True)
        self._txt_results.setMaximumHeight(160)
        self._txt_results.setStyleSheet("""
            QTextEdit {
                background: #141414; color: #a0cfa0;
                border: 1px solid #2a2a2a; border-radius: 4px;
                font-family: 'Courier New', monospace; font-size: 12px;
            }
        """)
        self._txt_results.setPlaceholderText("I risultati della calibrazione appariranno qui...")
        results_layout.addWidget(self._txt_results)
        layout.addWidget(group_results)

        layout.addStretch()

    def set_current_frame(self, frame: np.ndarray):
        """Chiamato dal thread principale per aggiornare il frame corrente."""
        self._current_frame = frame

    def get_detection_overlay(self, frame: np.ndarray) -> np.ndarray:
        """Ritorna il frame con overlay del pattern rilevato."""
        if frame is None:
            return frame
        self._update_pattern_config()
        _, _, annotated = self._calibrator.detect_pattern(frame)
        return annotated

    def _update_pattern_config(self):
        cols = self._sb_cols.value()
        rows = self._sb_rows.value()
        sq = self._sb_square.value()
        if (self._calibrator.board_cols != cols or
                self._calibrator.board_rows != rows or
                abs(self._calibrator.square_size * 1000 - sq) > 0.01):
            self._calibrator = CameraCalibrator(cols, rows, sq)

    @pyqtSlot()
    def _capture_frame(self):
        if self._current_frame is None:
            return
        self._update_pattern_config()
        ok = self._calibrator.capture_frame(self._current_frame)
        n = self._calibrator.num_captured
        self._progress.setValue(min(n, 20))
        if ok:
            self._btn_calibrate.setEnabled(n >= 6)
        self._log(f"Frame {n} {'acquisito ✓' if ok else 'scartato (pattern non trovato)'}")

    @pyqtSlot()
    def _toggle_auto(self, checked: bool):
        if checked:
            self._auto_timer.start(2000)
            self._btn_auto.setText("⏹ Stop Auto")
        else:
            self._auto_timer.stop()
            self._btn_auto.setText("⏱ Auto (2s)")

    def _auto_capture_tick(self):
        self._capture_frame()
        if self._calibrator.num_captured >= 20:
            self._btn_auto.setChecked(False)
            self._toggle_auto(False)

    @pyqtSlot()
    def _reset_calibration(self):
        self._calibrator.reset()
        self._progress.setValue(0)
        self._btn_calibrate.setEnabled(False)
        self._btn_save.setEnabled(False)
        self._txt_results.clear()
        self._lbl_rms.setText("RMS Error: —")
        self._log("Calibrazione resettata")

    @pyqtSlot()
    def _run_calibration(self):
        result = self._calibrator.calibrate()
        if result.is_valid():
            self._lbl_rms.setText(f"RMS Error: {result.rms_error:.4f} px")
            self._btn_save.setEnabled(True)
            self._display_results(result)
            self.calibration_done.emit(result.to_dict())
        else:
            self._log("❌ Calibrazione fallita - servono più frame")

    def _display_results(self, result):
        if result.camera_matrix is not None:
            m = result.camera_matrix
            txt = f"Camera Matrix:\n"
            txt += f"  fx={m[0,0]:.2f}  fy={m[1,1]:.2f}\n"
            txt += f"  cx={m[0,2]:.2f}  cy={m[1,2]:.2f}\n\n"
            txt += f"Distorsione: {[f'{v:.4f}' for v in result.dist_coeffs.flatten()[:5]]}\n"
            txt += f"RMS: {result.rms_error:.4f} px\n"
            txt += f"Immagini usate: {result.num_images}"
            self._txt_results.setText(txt)

    @pyqtSlot()
    def _save_calibration(self):
        path = self._calibrator.save()
        self._log(f"✓ Salvato: {path}")

    @pyqtSlot()
    def _load_calibration(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Carica Calibrazione", "", "JSON (*.json)"
        )
        if path:
            ok = self._calibrator.load(path)
            if ok and self._calibrator.result.is_valid():
                self._display_results(self._calibrator.result)
                self._lbl_rms.setText(
                    f"RMS Error: {self._calibrator.result.rms_error:.4f} px"
                )
                self._btn_save.setEnabled(True)
                self.calibration_done.emit(self._calibrator.result.to_dict())
                self._log(f"✓ Calibrazione caricata da: {path}")

    def _log(self, msg: str):
        current = self._txt_results.toPlainText()
        lines = current.split("\n")
        if len(lines) > 30:
            lines = lines[-25:]
        self._txt_results.setPlainText("\n".join(lines) + f"\n[LOG] {msg}")
