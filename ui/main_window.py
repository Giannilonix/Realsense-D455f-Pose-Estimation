"""
Finestra principale applicazione RealSense D455f
"""
import cv2
import numpy as np
import time
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QTabWidget, QGroupBox, QLabel, QPushButton,
    QComboBox, QStatusBar, QAction, QMenuBar, QToolBar,
    QSizePolicy, QFrame, QGridLayout
)
from PyQt5.QtCore import Qt, QTimer, pyqtSlot, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QIcon

from core.camera import RealSenseCamera, CameraConfig
from ui.video_widget import VideoWidget
from ui.avatar_widget import AvatarWidget
from ui.calibration_panel import CalibrationPanel
from ui.tracking_panel import TrackingPanel
from utils.recorder import VideoRecorder


class FrameProcessor(QThread):
    """Thread separato per elaborazione frame (tracker pose)."""
    frame_ready = pyqtSignal(np.ndarray, np.ndarray, object)  # color, depth, results

    def __init__(self, camera: RealSenseCamera, parent=None):
        super().__init__(parent)
        self._camera = camera
        self._tracker_manager = None
        self._running = False
        self._show_depth_values = True
        self._show_keypoint_names = False

    def set_tracker_manager(self, manager):
        self._tracker_manager = manager

    def run(self):
        self._running = True
        while self._running:
            frames = self._camera.get_frames()
            color = frames.get("color")
            depth = frames.get("depth")
            colorized = frames.get("colorized_depth")

            if color is None:
                time.sleep(0.01)
                continue

            annotated = color.copy()

            # Applica tracker se attivi
            results = {}
            if self._tracker_manager and self._tracker_manager.get_active_trackers():
                results = self._tracker_manager.process_frame(color, depth)
                annotated = self._tracker_manager.draw_all(annotated)

                # Overlay profondità sui keypoint
                if self._show_depth_values and depth is not None:
                    self._draw_depth_values(annotated, results, depth)

                if self._show_keypoint_names:
                    self._draw_keypoint_names(annotated, results)

            self.frame_ready.emit(
                annotated,
                colorized if colorized is not None else color,
                results,
            )
            time.sleep(0.001)

    def _draw_depth_values(self, frame, results, depth):
        for tracker_name, pose_list in results.items():
            for pose in pose_list:
                for kp in pose.keypoints:
                    if kp.confidence > 0.3 and kp.z > 0:
                        x, y = int(kp.x), int(kp.y)
                        cv2.putText(frame, f"{kp.z:.2f}m",
                                    (x + 5, y - 5), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.35, (255, 220, 0), 1)

    def _draw_keypoint_names(self, frame, results):
        for tracker_name, pose_list in results.items():
            for pose in pose_list:
                for kp in pose.keypoints:
                    if kp.confidence > 0.3:
                        cv2.putText(frame, kp.name.split("_")[0],
                                    (int(kp.x) + 5, int(kp.y) + 5),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.3,
                                    (200, 200, 200), 1)

    def stop(self):
        self._running = False
        self.wait(2000)




class ScanThread(QThread):
    """Thread separato per scan dispositivi.
    Usa pipeline.start() invece di dl[i] per evitare segfault su arm64."""
    devices_found = pyqtSignal(list)

    def run(self):
        from core.camera import _probe_subprocess
        try:
            devices = _probe_subprocess()
            self.devices_found.emit(devices)
        except Exception as e:
            print(f"[WARNING] ScanThread: {e}")
            self.devices_found.emit([])


class ConnectThread(QThread):
    """Thread separato per connessione camera - evita freeze UI su macOS."""
    connect_result = pyqtSignal(bool)

    def __init__(self, camera, serial, parent=None):
        super().__init__(parent)
        self._camera = camera
        self._serial = serial

    def run(self):
        if self._serial is None:
            self._camera.connect_mock()
            self.connect_result.emit(True)
        else:
            ok = self._camera.connect(serial=self._serial)
            self.connect_result.emit(ok)

class MainWindow(QMainWindow):
    """Finestra principale dell'applicazione."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RealSense D455f Studio")
        self.setMinimumSize(1280, 800)
        self.resize(1440, 900)

        self._camera = RealSenseCamera()
        self._recorder = VideoRecorder()
        self._frame_processor = None
        self._display_timer = QTimer()
        self._display_timer.timeout.connect(self._update_display)
        self._fps_counter = 0
        self._fps_timer = time.time()
        self._current_fps = 0.0
        self._calib_panel = None
        self._tracking_panel = None
        self._show_calibration_overlay = False
        self._scan_thread = None
        self._connect_thread = None
        self._latest_display_color = None
        self._latest_display_depth = None
        self._latest_tracker_results = {}

        self._setup_ui()
        self._setup_menu()
        self._setup_status_bar()

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setStyleSheet("QSplitter::handle { background: #2a2a2a; }")

        # ===== AREA SINISTRA: Video =====
        left_panel = QWidget()
        left_panel.setMinimumWidth(700)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setSpacing(6)
        left_layout.setContentsMargins(8, 8, 4, 8)

        # Header connection
        conn_bar = QHBoxLayout()
        self._cmb_device = QComboBox()
        self._cmb_device.setMinimumWidth(220)
        self._cmb_device.setPlaceholderText("Seleziona dispositivo...")
        conn_bar.addWidget(QLabel("Dispositivo:"))
        conn_bar.addWidget(self._cmb_device)

        self._btn_scan = QPushButton("🔍 Scan")
        self._btn_scan.clicked.connect(self._scan_devices)
        conn_bar.addWidget(self._btn_scan)

        self._btn_connect = QPushButton("🔗 Connetti")
        self._btn_connect.setObjectName("btn_primary")
        self._btn_connect.clicked.connect(self._connect_camera)
        conn_bar.addWidget(self._btn_connect)

        self._btn_disconnect = QPushButton("✂️ Disconnetti")
        self._btn_disconnect.clicked.connect(self._disconnect_camera)
        self._btn_disconnect.setEnabled(False)
        conn_bar.addWidget(self._btn_disconnect)

        conn_bar.addStretch()
        left_layout.addLayout(conn_bar)

        # View selector
        view_bar = QHBoxLayout()
        view_bar.addWidget(QLabel("Vista:"))
        self._cmb_view = QComboBox()
        self._cmb_view.addItems([
            "Colore",
            "Depth Colorizzato",
            "Doppio (Colore + Depth)",
            "Triplo (RGB + Depth + Avatar)",
        ])
        self._cmb_view.setCurrentIndex(3)
        self._cmb_view.currentIndexChanged.connect(self._update_view_layout)
        view_bar.addWidget(self._cmb_view)

        self._chk_calib_overlay = QPushButton("🎯 Overlay Calibrazione")
        self._chk_calib_overlay.setCheckable(True)
        self._chk_calib_overlay.clicked.connect(self._toggle_calib_overlay)
        view_bar.addWidget(self._chk_calib_overlay)

        view_bar.addStretch()

        # FPS label
        self._lbl_fps = QLabel("FPS: —")
        self._lbl_fps.setObjectName("label_value")
        view_bar.addWidget(self._lbl_fps)
        left_layout.addLayout(view_bar)

        # Video area
        video_frame = QFrame()
        video_frame.setStyleSheet("background: #0d0d0d; border-radius: 8px;")
        video_layout = QGridLayout(video_frame)
        video_layout.setSpacing(4)
        video_layout.setContentsMargins(4, 4, 4, 4)

        self._video_color = VideoWidget("Stream Colore")
        self._video_depth = VideoWidget("Stream Profondità")
        self._avatar_view = AvatarWidget("Avatar Landmark")
        video_layout.addWidget(self._video_color, 0, 0)
        video_layout.addWidget(self._video_depth, 0, 1)
        video_layout.addWidget(self._avatar_view, 0, 2)
        self._video_depth.hide()
        self._avatar_view.hide()

        left_layout.addWidget(video_frame, stretch=1)

        # --- Recording Bar ---
        rec_group = QGroupBox("Registrazione")
        rec_layout = QHBoxLayout(rec_group)

        self._btn_record = QPushButton("⏺ Avvia Registrazione")
        self._btn_record.setObjectName("btn_primary")
        self._btn_record.clicked.connect(self._toggle_recording)
        self._btn_record.setEnabled(False)
        rec_layout.addWidget(self._btn_record)

        self._lbl_rec_time = QLabel("00:00:00")
        self._lbl_rec_time.setObjectName("label_value")
        self._lbl_rec_time.setFont(QFont("Courier New", 14, QFont.Bold))
        rec_layout.addWidget(self._lbl_rec_time)

        self._lbl_rec_frames = QLabel("0 frame")
        rec_layout.addWidget(self._lbl_rec_frames)

        rec_layout.addStretch()
        self._lbl_rec_status = QLabel("● Inattivo")
        self._lbl_rec_status.setStyleSheet("color: #666;")
        rec_layout.addWidget(self._lbl_rec_status)
        left_layout.addWidget(rec_group)

        splitter.addWidget(left_panel)

        # ===== AREA DESTRA: Pannelli di controllo =====
        right_panel = QTabWidget()
        right_panel.setMinimumWidth(320)
        right_panel.setMaximumWidth(420)

        # Tab Calibrazione
        self._calib_panel = CalibrationPanel()
        self._calib_panel.calibration_done.connect(self._on_calibration_done)
        right_panel.addTab(self._calib_panel, "🔬 Calibrazione")

        # Tab Tracking
        self._tracking_panel = TrackingPanel()
        self._tracking_panel.tracker_changed.connect(self._on_tracker_changed)
        right_panel.addTab(self._tracking_panel, "🏃 Pose Tracking")

        # Tab Info Camera
        info_tab = self._build_camera_info_tab()
        right_panel.addTab(info_tab, "📷 Camera Info")

        splitter.addWidget(right_panel)
        splitter.setSizes([1000, 380])

        root.addWidget(splitter)
        self._update_view_layout(3)

    def _build_camera_info_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        self._lbl_cam_name = self._info_row(layout, "Modello:", "—")
        self._lbl_cam_serial = self._info_row(layout, "Seriale:", "—")
        self._lbl_cam_fw = self._info_row(layout, "Firmware:", "—")
        self._lbl_cam_usb = self._info_row(layout, "USB:", "—")
        self._lbl_cam_depth_scale = self._info_row(layout, "Depth Scale:", "—")

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #333;")
        layout.addWidget(sep)

        lbl = QLabel("Intrinseci Camera Colore")
        lbl.setStyleSheet("font-weight: bold; color: #888; margin-top: 8px;")
        layout.addWidget(lbl)
        self._lbl_fx = self._info_row(layout, "fx, fy:", "—")
        self._lbl_cx = self._info_row(layout, "cx, cy:", "—")
        self._lbl_res = self._info_row(layout, "Risoluzione:", "—")
        layout.addStretch()
        return widget

    def _info_row(self, layout, label, value):
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setFixedWidth(110)
        lbl.setStyleSheet("color: #888;")
        val = QLabel(value)
        val.setObjectName("label_value")
        val.setWordWrap(True)
        row.addWidget(lbl)
        row.addWidget(val)
        layout.addLayout(row)
        return val

    def _setup_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("File")
        act_quit = QAction("Esci", self)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        view_menu = menubar.addMenu("Vista")
        act_fullscreen = QAction("Fullscreen (F11)", self)
        act_fullscreen.setShortcut("F11")
        act_fullscreen.triggered.connect(self._toggle_fullscreen)
        view_menu.addAction(act_fullscreen)

    def _setup_status_bar(self):
        sb = self.statusBar()
        sb.showMessage("Pronto. Connetti una camera RealSense D455f.")

    # ===== Camera Management =====

    @pyqtSlot()
    def _scan_devices(self):
        self._btn_scan.setEnabled(False)
        self._btn_scan.setText("⏳")
        self._cmb_device.clear()
        self._cmb_device.addItem("Ricerca in corso...", userData=None)
        self.statusBar().showMessage("🔍 Ricerca dispositivi...")

        self._scan_thread = ScanThread()
        self._scan_thread.devices_found.connect(self._on_devices_found)
        self._scan_thread.start()

    @pyqtSlot(list)
    def _on_devices_found(self, devices):
        self._btn_scan.setEnabled(True)
        self._btn_scan.setText("🔍 Scan")
        self._cmb_device.clear()
        if devices:
            for d in devices:
                self._cmb_device.addItem(
                    f"{d['name']} [{d['serial']}]", userData=d['serial']
                )
            self.statusBar().showMessage(f"✓ {len(devices)} dispositivo/i trovato/i")
        else:
            self._cmb_device.addItem("▶ Modalità Mock (no hardware)", userData=None)
            self.statusBar().showMessage(
                "Nessuna camera. Usa Mock oppure: sudo /path/venv/bin/python main.py"
            )

    @pyqtSlot()
    def _connect_camera(self):
        serial = self._cmb_device.currentData()  # None = mock
        self._btn_connect.setEnabled(False)
        self._btn_connect.setText("⏳ Connessione...")
        self.statusBar().showMessage("Connessione in corso...")

        self._connect_thread = ConnectThread(self._camera, serial)
        self._connect_thread.connect_result.connect(self._on_connect_result)
        self._connect_thread.start()

    @pyqtSlot(bool)
    def _on_connect_result(self, ok):
        self._btn_connect.setText("🔗 Connetti")
        if ok:
            self._btn_connect.setEnabled(False)
            self._btn_disconnect.setEnabled(True)
            self._btn_record.setEnabled(True)
            self._update_camera_info()
            self._start_display_timer()
            self._start_frame_processor()
            self.statusBar().showMessage("✓ Camera connessa")
        else:
            self._btn_connect.setEnabled(True)
            self.statusBar().showMessage("❌ Connessione fallita")

    @pyqtSlot()
    def _disconnect_camera(self):
        self._stop_recording()
        self._stop_frame_processor()
        self._display_timer.stop()
        self._camera.disconnect()
        self._btn_connect.setEnabled(True)
        self._btn_disconnect.setEnabled(False)
        self._btn_record.setEnabled(False)
        self._video_color.clear_frame()
        self._video_depth.clear_frame()
        self._avatar_view.clear_pose()
        self._latest_display_color = None
        self._latest_display_depth = None
        self._latest_tracker_results = {}
        self.statusBar().showMessage("Camera disconnessa")

    def _update_camera_info(self):
        info = self._camera.get_device_info()
        self._lbl_cam_name.setText(info.get("name", "—"))
        self._lbl_cam_serial.setText(info.get("serial", "—"))
        self._lbl_cam_fw.setText(info.get("firmware", "—"))
        self._lbl_cam_usb.setText(info.get("usb_type", "—"))
        self._lbl_cam_depth_scale.setText(f"{self._camera.depth_scale:.6f} m/unit")

        intr = self._camera.get_intrinsics()
        if intr:
            self._lbl_fx.setText(f"{intr.get('fx', '—'):.2f}, {intr.get('fy', '—'):.2f}")
            self._lbl_cx.setText(f"{intr.get('cx', '—'):.2f}, {intr.get('cy', '—'):.2f}")
            self._lbl_res.setText(f"{intr.get('width', '—')}×{intr.get('height', '—')}")

    # ===== Display =====

    def _start_display_timer(self):
        self._display_timer.start(33)  # ~30 FPS display

    def _start_frame_processor(self):
        self._frame_processor = FrameProcessor(self._camera)
        self._frame_processor.set_tracker_manager(
            self._tracking_panel.get_manager()
        )
        self._frame_processor.frame_ready.connect(self._on_frame_processed)
        self._frame_processor.start()

    def _stop_frame_processor(self):
        if self._frame_processor:
            self._frame_processor.stop()
            self._frame_processor = None

    @pyqtSlot(np.ndarray, np.ndarray, object)
    def _on_frame_processed(self, color_annotated, depth_colorized, results):
        self._latest_display_color = color_annotated
        self._latest_display_depth = depth_colorized
        self._latest_tracker_results = results or {}
        if color_annotated is not None:
            self._avatar_view.update_pose_results(
                self._latest_tracker_results,
                color_annotated.shape,
            )

    @pyqtSlot()
    def _update_display(self):
        """Aggiornamento display principale (~30 FPS)."""
        frames = self._camera.get_frames()
        color = frames.get("color")
        depth_colorized = frames.get("colorized_depth")

        if color is None:
            return

        view_idx = self._cmb_view.currentIndex()

        # Overlay calibrazione
        display_color = self._latest_display_color
        if display_color is None:
            display_color = color
        if self._show_calibration_overlay and self._calib_panel:
            self._calib_panel.set_current_frame(color)
            display_color = self._calib_panel.get_detection_overlay(color)

        self._video_color.update_frame(display_color)
        display_depth = self._latest_display_depth
        if display_depth is None:
            display_depth = depth_colorized
        if display_depth is not None:
            self._video_depth.update_depth_colorized(display_depth)

        # FPS
        self._fps_counter += 1
        elapsed = time.time() - self._fps_timer
        if elapsed >= 1.0:
            self._current_fps = self._fps_counter / elapsed
            self._lbl_fps.setText(f"FPS: {self._current_fps:.1f}")
            self._fps_counter = 0
            self._fps_timer = time.time()

        # Registrazione
        if self._recorder.is_recording:
            self._recorder.write_frame(frames)
            elapsed_rec = self._recorder.get_elapsed()
            h = int(elapsed_rec // 3600)
            m = int((elapsed_rec % 3600) // 60)
            s = int(elapsed_rec % 60)
            self._lbl_rec_time.setText(f"{h:02d}:{m:02d}:{s:02d}")
            self._lbl_rec_frames.setText(f"{self._recorder.get_frame_count()} frame")

    @pyqtSlot(int)
    def _update_view_layout(self, index: int):
        """Aggiorna il layout video in base alla selezione."""
        if index == 0:  # Solo colore
            self._video_color.show()
            self._video_depth.hide()
            self._avatar_view.hide()
        elif index == 1:  # Solo depth
            self._video_color.hide()
            self._video_depth.show()
            self._avatar_view.hide()
        elif index == 2:  # Colore + depth
            self._video_color.show()
            self._video_depth.show()
            self._avatar_view.hide()
        else:  # RGB + depth + avatar
            self._video_color.show()
            self._video_depth.show()
            self._avatar_view.show()

    @pyqtSlot(bool)
    def _toggle_calib_overlay(self, checked: bool):
        self._show_calibration_overlay = checked

    # ===== Recording =====

    @pyqtSlot()
    def _toggle_recording(self):
        if not self._recorder.is_recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        session_dir = self._recorder.start(fps=30)
        if session_dir:
            self._btn_record.setText("⏹ Stop Registrazione")
            self._btn_record.setObjectName("btn_danger")
            self._btn_record.setStyleSheet("")  # Forza re-apply
            self._lbl_rec_status.setText("● REC")
            self._lbl_rec_status.setStyleSheet("color: #ff4444; font-weight: bold;")
            self.statusBar().showMessage(f"Registrazione avviata: {session_dir}")

    def _stop_recording(self):
        if not self._recorder.is_recording:
            return
        files = self._recorder.stop()
        self._btn_record.setText("⏺ Avvia Registrazione")
        self._btn_record.setObjectName("btn_primary")
        self._btn_record.setStyleSheet("")
        self._lbl_rec_status.setText("● Inattivo")
        self._lbl_rec_status.setStyleSheet("color: #666;")
        self._lbl_rec_time.setText("00:00:00")
        self._lbl_rec_frames.setText("0 frame")
        if files:
            self.statusBar().showMessage(
                f"✓ Registrazione salvata: {files.get('color_video', '')}"
            )

    # ===== Callbacks =====

    @pyqtSlot(dict)
    def _on_calibration_done(self, params: dict):
        rms = params.get("rms_error", "—")
        self.statusBar().showMessage(f"✓ Calibrazione completata - RMS: {rms:.4f} px")

    @pyqtSlot(object)
    def _on_tracker_changed(self, manager):
        if self._frame_processor:
            self._frame_processor.set_tracker_manager(manager)
        active = manager.get_active_trackers()
        if active:
            self.statusBar().showMessage(f"Tracker attivi: {', '.join(active)}")
        else:
            self.statusBar().showMessage("Nessun tracker attivo")

    # ===== Utils =====

    @pyqtSlot()
    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def closeEvent(self, event):
        self._stop_recording()
        self._stop_frame_processor()
        self._display_timer.stop()
        if self._tracking_panel:
            self._tracking_panel.get_manager().release_all()
        self._camera.disconnect()
        event.accept()
