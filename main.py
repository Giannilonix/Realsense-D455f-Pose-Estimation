#!/usr/bin/env python3
"""
RealSense D455f Application
Streaming, Calibration, Recording, Body Tracking
Compatible: macOS M2 + Jetson AGX Orin 64GB
"""

import sys
import os

# Aggiungi la directory del progetto al path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("RealSense D455f Studio")
    app.setOrganizationName("Research Lab")
    app.setStyle("Fusion")

    # Stylesheet globale scuro
    app.setStyleSheet("""
        QMainWindow, QWidget {
            background-color: #1a1a1a;
            color: #e0e0e0;
            font-size: 13px;
        }
        QPushButton {
            background-color: #2d2d2d;
            color: #e0e0e0;
            border: 1px solid #444;
            border-radius: 6px;
            padding: 6px 16px;
            min-height: 30px;
        }
        QPushButton:hover { background-color: #3a3a3a; border-color: #01696f; }
        QPushButton:pressed { background-color: #01696f; }
        QPushButton:disabled { color: #666; background-color: #222; }
        QPushButton#btn_primary {
            background-color: #01696f;
            color: white;
            font-weight: bold;
            border-color: #01696f;
        }
        QPushButton#btn_primary:hover { background-color: #0c4e54; }
        QPushButton#btn_danger {
            background-color: #8b2252;
            color: white;
            border-color: #8b2252;
        }
        QPushButton#btn_danger:hover { background-color: #6d1a3f; }
        QGroupBox {
            border: 1px solid #3a3a3a;
            border-radius: 8px;
            margin-top: 12px;
            padding-top: 8px;
            font-weight: bold;
            color: #a0a0a0;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 4px;
        }
        QLabel { color: #c0c0c0; }
        QLabel#label_value { color: #01696f; font-weight: bold; }
        QComboBox {
            background-color: #2d2d2d;
            border: 1px solid #444;
            border-radius: 4px;
            padding: 4px 8px;
            color: #e0e0e0;
            min-height: 28px;
        }
        QComboBox:hover { border-color: #01696f; }
        QComboBox::drop-down { border: none; }
        QComboBox QAbstractItemView {
            background-color: #2d2d2d;
            border: 1px solid #444;
            selection-background-color: #01696f;
        }
        QSlider::groove:horizontal {
            height: 4px;
            background: #3a3a3a;
            border-radius: 2px;
        }
        QSlider::handle:horizontal {
            background: #01696f;
            width: 14px;
            height: 14px;
            margin: -5px 0;
            border-radius: 7px;
        }
        QSlider::sub-page:horizontal { background: #01696f; border-radius: 2px; }
        QCheckBox { color: #c0c0c0; spacing: 6px; }
        QCheckBox::indicator {
            width: 16px; height: 16px;
            border: 1px solid #555;
            border-radius: 3px;
            background: #2d2d2d;
        }
        QCheckBox::indicator:checked {
            background: #01696f;
            border-color: #01696f;
        }
        QTabWidget::pane {
            border: 1px solid #3a3a3a;
            border-radius: 4px;
        }
        QTabBar::tab {
            background: #252525;
            color: #888;
            padding: 8px 18px;
            border-bottom: 2px solid transparent;
        }
        QTabBar::tab:selected { color: #01696f; border-bottom: 2px solid #01696f; }
        QTabBar::tab:hover { color: #c0c0c0; }
        QStatusBar { color: #888; background: #141414; border-top: 1px solid #2a2a2a; }
        QScrollBar:vertical {
            background: #1a1a1a; width: 8px; border-radius: 4px;
        }
        QScrollBar::handle:vertical { background: #3a3a3a; border-radius: 4px; min-height: 20px; }
        QScrollBar::handle:vertical:hover { background: #01696f; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QLineEdit {
            background: #2d2d2d;
            border: 1px solid #444;
            border-radius: 4px;
            padding: 4px 8px;
            color: #e0e0e0;
        }
        QLineEdit:focus { border-color: #01696f; }
    """)

    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
