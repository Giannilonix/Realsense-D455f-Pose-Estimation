"""Catalogue and single-start connection regressions. No camera access."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import camera
from core.profiles import available_profiles, config_profile, DEFAULT_PROFILE, COLOR_USB3, DEPTH_USB3


def mode(stream, w=640, h=480, fps=30, fmt=None):
    return {"stream": stream, "w": w, "h": h, "fps": fps,
            "fmt": fmt or ("bgr8" if stream == "color" else "z16")}


def device(usb="3.2", profiles=None):
    return {"name": "Intel RealSense D455F", "serial": "fixture", "usb_type": usb,
            "profiles": profiles if profiles is not None else [mode("color"), mode("depth")]}


class CatalogueTests(unittest.TestCase):
    def test_filters_unsupported_geometry_fps_format_and_deduplicates(self):
        d = device(profiles=[mode("color"), mode("color"), mode("depth"),
                             mode("color", 1280, 720), mode("color", 848, 480, 90),
                             mode("color", fmt="rgba8"), mode("depth", 256, 144, 90),
                             mode("depth", fps=True), "invalid"])
        self.assertEqual(available_profiles(d), [DEFAULT_PROFILE])

    def test_rgb_800_and_depth_720_are_distinct(self):
        d = device(profiles=[mode("color", 1280, 800), mode("depth", 1280, 720)])
        self.assertEqual(available_profiles(d), [(1280, 800, "bgr8", 30, 1280, 720, 30)])

    def test_sdk_is_required_and_unknown_device_or_usb_is_rejected(self):
        for change in ({"profiles": []}, {"name": "Intel RealSense D435"},
                       {"usb_type": ""}, {"profile_error": "USB access denied"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                available_profiles(dict(device(), **change))

    def test_usb2_only_explicit_simultaneous_examples(self):
        d = device("2.1", [mode("color"), mode("color", 424, 240),
                           mode("depth"), mode("depth", fps=15), mode("depth", 480, 270, 60)])
        self.assertEqual(available_profiles(d), [
            (424, 240, "bgr8", 30, 480, 270, 60),
            (640, 480, "bgr8", 30, 640, 480, 15)])

    def test_usb3_independent_frame_rates_and_sdk_color_formats(self):
        for fmt in ("bgr8", "rgb8", "yuyv"):
            d = device(profiles=[mode("color", fmt=fmt), mode("depth", 848, 480, 90)])
            self.assertEqual(available_profiles(d), [(640, 480, fmt, 30, 848, 480, 90)])


class SingleStartTests(unittest.TestCase):
    def setUp(self):
        with patch.object(camera, "REALSENSE_AVAILABLE", False):
            self.cam = camera.RealSenseCamera(camera.CameraConfig())
        self.cam._devices = [device()]
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.sdk = Mock()
        self.sdk.pipeline.return_value.start.return_value.get_device.return_value.first_depth_sensor.return_value.get_depth_scale.return_value = 0.0001

    def tearDown(self):
        self.cam.disconnect()
        self.tmp.cleanup()

    def connect(self):
        with patch.object(camera, "REALSENSE_AVAILABLE", True), patch.object(camera, "RS", self.sdk), patch.object(camera, "CONFIG_PATH", str(self.path)), patch.object(self.cam, "_capture_loop"), patch("subprocess.run", side_effect=AssertionError("unexpected rescan")):
            return self.cam.connect("fixture")

    def test_success_starts_once_and_persists_actual_selection(self):
        self.assertTrue(self.connect())
        self.sdk.pipeline.assert_called_once()
        self.sdk.pipeline.return_value.start.assert_called_once()
        self.assertEqual(json.loads(self.path.read_text())["color"]["fps"], 30)
        self.assertEqual(self.cam.depth_scale, 0.0001)
        with patch.object(camera, "CONFIG_PATH", str(self.path)):
            cfg = camera._load_discovered_config(camera.CameraConfig())
        self.assertEqual(config_profile(cfg), DEFAULT_PROFILE)

    def test_invalid_selection_does_not_open_or_overwrite(self):
        self.cam.config.COLOR_WIDTH = 1280
        self.assertFalse(self.connect())
        self.sdk.pipeline.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_missing_frames_stops_once_and_preserves_saved_preference(self):
        self.path.write_text("existing preference")
        self.sdk.pipeline.return_value.wait_for_frames.return_value.get_depth_frame.return_value = None
        self.assertFalse(self.connect())
        self.sdk.pipeline.return_value.start.assert_called_once()
        self.sdk.pipeline.return_value.stop.assert_called_once()
        self.assertEqual(self.path.read_text(), "existing preference")

    def test_save_failure_does_not_drop_working_connection(self):
        with patch.object(camera, "_save_discovered_config", side_effect=PermissionError("read-only")):
            self.assertTrue(self.connect())
        self.assertTrue(self.cam.is_connected())
        self.assertIn("could not save", self.cam.last_warning)

    def test_malformed_preference_does_not_partially_mutate_config(self):
        for bad in ([], {"color": {"w": 1280}},
                    {"color": {"w": 1280, "h": 800, "fmt": "bgr8", "fps": True},
                     "depth": {"w": 640, "h": 480, "fps": 30}}):
            self.path.write_text(json.dumps(bad))
            with self.subTest(bad=bad), patch.object(camera, "CONFIG_PATH", str(self.path)):
                self.assertEqual(config_profile(camera._load_discovered_config(camera.CameraConfig())), DEFAULT_PROFILE)

    def test_metadata_probe_does_not_open_streams(self):
        # Execute the child script with a fake SDK to verify its actual API calls.
        sdk = Mock()
        dev = Mock()
        class Devices(list):
            def size(self):
                return len(self)
        sdk.context.return_value.query_devices.return_value = Devices([dev])
        dev.get_info.return_value = "fixture"
        profile = Mock()
        profile.stream_type.return_value = "stream.color"
        profile.format.return_value = "format.bgr8"
        profile.fps.return_value = 30
        profile.as_video_stream_profile.return_value.width.return_value = 640
        profile.as_video_stream_profile.return_value.height.return_value = 480
        sensor = Mock()
        sensor.get_stream_profiles.return_value = [profile]
        dev.query_sensors.return_value = [sensor]
        sdk.stream.color, sdk.stream.depth = "stream.color", "stream.depth"
        import contextlib
        import io
        import subprocess
        def run(args, **kwargs):
            output = io.StringIO()
            with patch.dict(sys.modules, {"pyrealsense2": sdk}), contextlib.redirect_stdout(output):
                exec(args[2], {})
            return subprocess.CompletedProcess(args, 0, output.getvalue(), "")
        with patch("subprocess.run", side_effect=run):
            result = camera._probe_subprocess()
        self.assertEqual(result[0]["profiles"], [mode("color")])
        sdk.pipeline.assert_not_called()
        sensor.open.assert_not_called()
        sensor.start.assert_not_called()


class ProfileGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ui.main_window import MainWindow
        with patch.object(camera, "REALSENSE_AVAILABLE", False), patch("ui.main_window.QTimer.singleShot"):
            self.window = MainWindow()
        self.window._camera.config = camera.CameraConfig()

    def tearDown(self):
        self.window.close()

    def test_saved_profile_is_selected_and_unavailable_modes_excluded(self):
        self.window._on_devices_found([device(profiles=[mode("color"), mode("depth"), mode("color", 1280, 720)])])
        self.assertEqual(self.window._cmb_color_profile.count(), 1)
        self.assertEqual(self.window._cmb_color_profile.currentData(), DEFAULT_PROFILE[:4])
        self.assertEqual(self.window._cmb_depth_profile.currentData(), DEFAULT_PROFILE[4:])
        self.assertTrue(self.window._btn_connect.isEnabled())

    def test_unknown_usb_prevents_connection_but_allows_explicit_mock(self):
        self.window._on_devices_found([device(usb="")])
        self.assertFalse(self.window._btn_connect.isEnabled())
        self.window._cmb_device.setCurrentIndex(1)
        self.assertTrue(self.window._btn_connect.isEnabled())
        self.assertFalse(self.window._cmb_color_profile.isEnabled())

    def test_usb2_depth_choices_follow_color_selection(self):
        self.window._on_devices_found([device("2.1", [mode("color"), mode("color", 424, 240),
                                    mode("depth", fps=15), mode("depth", 480, 270, 60)])])
        for i in range(self.window._cmb_color_resolution.count()):
            self.window._cmb_color_resolution.setCurrentIndex(i)
            self.assertEqual(self.window._cmb_depth_resolution.count(), 1)
            self.assertEqual(self.window._cmb_depth_profile.count(), 1)
            c = self.window._cmb_color_profile.currentData()
            d = self.window._cmb_depth_profile.currentData()
            self.assertIn(c + d, self.window._available_profiles)

    def test_selection_locked_while_connecting_and_restored_on_failure(self):
        self.window._on_devices_found([device()])
        with patch("ui.main_window.ConnectThread"):
            self.window._connect_camera()
        self.assertFalse(self.window._cmb_color_profile.isEnabled())
        self.assertFalse(self.window._cmb_depth_profile.isEnabled())
        self.window._connect_thread = None
        self.window._on_connect_result(False)
        self.assertTrue(self.window._cmb_color_profile.isEnabled())
        self.assertEqual(config_profile(self.window._camera.config), DEFAULT_PROFILE)

    def all_usb3_modes(self):
        return [mode(stream, w, h, fps) for stream, table in
                (("color", COLOR_USB3), ("depth", DEPTH_USB3))
                for (w, h), rates in table.items() for fps in rates]

    def test_resolution_selectors_offer_all_six_sizes_and_filter_fps(self):
        self.window._on_devices_found([device(profiles=self.all_usb3_modes())])
        for resolution, profile, expected in (
            (self.window._cmb_color_resolution, self.window._cmb_color_profile,
             {(1280, 800): 30, (848, 480): 60, (640, 480): 60,
              (640, 360): 90, (480, 270): 90, (424, 240): 90}),
            (self.window._cmb_depth_resolution, self.window._cmb_depth_profile,
             {(1280, 720): 30, (848, 480): 90, (640, 480): 90,
              (640, 360): 90, (480, 270): 90, (424, 240): 90}),
        ):
            self.assertEqual({resolution.itemData(i) for i in range(resolution.count())}, set(expected))
            for i in range(resolution.count()):
                resolution.setCurrentIndex(i)
                rates = [profile.itemData(j)[-1] for j in range(profile.count())]
                self.assertEqual(max(rates), expected[resolution.currentData()])
                self.assertEqual(rates, sorted(rates))
                self.assertEqual(profile.currentData()[-1], 30)

    def test_full_resolution_selection_reaches_connection_and_locks_all_fields(self):
        self.window._on_devices_found([device(profiles=self.all_usb3_modes())])
        for combo, target in ((self.window._cmb_color_resolution, (1280, 800)),
                              (self.window._cmb_depth_resolution, (1280, 720))):
            combo.setCurrentIndex(combo.findData(target))
        with patch("ui.main_window.ConnectThread") as worker:
            self.window._connect_camera()
            worker.assert_called_once_with(self.window._camera, "fixture", self.window)
            worker.return_value.start.assert_called_once()
        self.assertEqual(config_profile(self.window._camera.config),
                         (1280, 800, "bgr8", 30, 1280, 720, 30))
        self.assertTrue(all(not c.isEnabled() for c in self.window._profile_selectors))
        self.window._connect_thread = None
        self.window._on_connect_result(False)
        self.assertTrue(all(c.isEnabled() for c in self.window._profile_selectors))

    def test_saved_high_resolution_and_frame_rates_are_restored(self):
        camera.apply_profile(self.window._camera.config,
                             (848, 480, "bgr8", 60, 640, 480, 90))
        self.window._on_devices_found([device(profiles=self.all_usb3_modes())])
        self.assertEqual(self.window._cmb_color_resolution.currentData(), (848, 480))
        self.assertEqual(self.window._cmb_depth_resolution.currentData(), (640, 480))
        self.assertEqual(self.window._cmb_color_profile.currentData(), (848, 480, "bgr8", 60))
        self.assertEqual(self.window._cmb_depth_profile.currentData(), (640, 480, 90))


if __name__ == "__main__":
    unittest.main()
