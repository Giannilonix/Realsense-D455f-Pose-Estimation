"""Hardware-free regression checks for camera, GUI and data handling."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from core import camera
from trackers.base_tracker import BaseTracker
from trackers.tracker_manager import TrackerManager
from utils.recorder import VideoRecorder


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.colorizer = patch.object(camera, "REALSENSE_AVAILABLE", False)
        self.colorizer.start()
        self.cam = camera.RealSenseCamera()

    def tearDown(self):
        self.cam.disconnect()
        self.colorizer.stop()

    def test_missing_sdk_never_connects_mock_implicitly(self):
        self.assertFalse(self.cam.connect())
        self.assertFalse(self.cam.is_connected())
        self.assertIn("pyrealsense2", self.cam.last_error)

    def test_explicit_mock_disconnect_clears_frames_and_joins_worker(self):
        self.cam.connect_mock()
        deadline = time.monotonic() + 3
        while self.cam.get_frames()["color"] is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(self.cam.get_frames()["color"])
        worker = self.cam._capture_thread
        self.cam.connect_mock()
        self.assertIs(self.cam._capture_thread, worker)
        self.cam.disconnect()
        self.assertFalse(worker.is_alive())
        self.assertTrue(all(v is None for v in self.cam.get_frames().values()))
        self.cam.connect_mock()
        self.assertIsNot(self.cam._capture_thread, worker)

    def test_disconnected_camera_has_no_stale_calibration(self):
        self.cam.intrinsics = object()
        self.cam.profile = object()
        self.cam.disconnect()
        self.assertEqual(self.cam.get_intrinsics(), {})
        self.assertIsNone(self.cam.profile)

    def test_probe_empty_is_different_from_crash(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "[]\n", "")):
            self.assertEqual(camera._probe_subprocess(), [])
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], -11, "[]\n", "SDK crash")):
            with self.assertRaisesRegex(RuntimeError, "SDK crash"):
                camera._probe_subprocess()

    def test_probe_preserves_usb_error(self):
        result = subprocess.CompletedProcess([], 1, json.dumps({"error": "failed to set power state"}), "")
        with patch("subprocess.run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "failed to set power state"):
                camera._probe_subprocess()

    def test_probe_rejects_invalid_output(self):
        for output in ("", "SDK log", '["not a device"]'):
            with self.subTest(output=output), patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")):
                with self.assertRaises(RuntimeError):
                    camera._probe_subprocess()

    def test_probe_timeout_is_reported(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("probe", 15)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                camera._probe_subprocess()

    def test_probe_accepts_devices_after_sdk_logs(self):
        devices = [{"name": "D455f", "serial": "test-device"}]
        result = subprocess.CompletedProcess([], 0, "SDK log\n" + json.dumps(devices), "")
        with patch("subprocess.run", return_value=result):
            self.assertEqual(camera._probe_subprocess(), devices)

    def test_no_device_does_not_try_stream_profiles(self):
        with patch.object(camera, "REALSENSE_AVAILABLE", True), patch.object(camera, "_probe_subprocess", return_value=[]), patch.object(camera, "RS", Mock()) as sdk:
            self.assertFalse(self.cam.connect())
            sdk.pipeline.assert_not_called()
            self.assertIn("No RealSense", self.cam.last_error)

    def test_list_devices_reports_probe_error(self):
        result = subprocess.CompletedProcess([], 1, '{"error":"USB access denied"}', "")
        with patch.object(camera, "REALSENSE_AVAILABLE", True), patch("subprocess.run", return_value=result):
            self.assertEqual(self.cam.list_devices(), [])
            self.assertIn("USB access denied", self.cam.last_error)

    def test_capture_owns_arrays_and_converts_depth_preview_to_bgr(self):
        rgb = np.array([[[1, 2, 3]]], dtype=np.uint8)
        depth = np.array([[1000]], dtype=np.uint16)
        frames = Mock()
        frames.get_color_frame.return_value.get_data.return_value = rgb
        frames.get_color_frame.return_value.get_profile.return_value.format.return_value = "format.bgr8"
        frames.get_color_frame.return_value.get_width.return_value = 1
        frames.get_color_frame.return_value.get_height.return_value = 1
        frames.get_depth_frame.return_value.get_data.return_value = depth
        self.cam.pipeline = Mock()
        self.cam.pipeline.wait_for_frames.return_value = frames
        self.cam.align = Mock()
        self.cam.align.process.return_value = frames
        self.cam._colorizer = Mock()
        self.cam._colorizer.colorize.return_value.get_data.return_value = rgb
        self.cam._running = True
        self.cam.add_frame_callback(lambda _: setattr(self.cam, "_running", False))
        self.cam._capture_loop()
        result = self.cam.get_frames()
        rgb[:] = 0
        depth[:] = 0
        np.testing.assert_array_equal(result["color"], [[[1, 2, 3]]])
        np.testing.assert_array_equal(result["colorized_depth"], [[[3, 2, 1]]])
        np.testing.assert_array_equal(result["depth"], [[1000]])

    def test_connection_releases_failed_profile_without_retry(self):
        sdk = Mock()
        sdk.pipeline.return_value.start.side_effect = RuntimeError("profile rejected")
        self.cam.config = camera.CameraConfig()
        self.cam._devices = [{"name": "D455f", "serial": "test-device", "usb_type": "3.2",
                              "profiles": [
                                  {"stream": "color", "w": 640, "h": 480, "fps": 30, "fmt": "bgr8"},
                                  {"stream": "depth", "w": 640, "h": 480, "fps": 30, "fmt": "z16"}]}]
        with patch.object(camera, "REALSENSE_AVAILABLE", True), patch.object(camera, "RS", sdk), patch("subprocess.run") as probe:
            self.assertFalse(self.cam.connect("test-device"))
            sdk.pipeline.assert_called_once()
            sdk.pipeline.return_value.start.assert_called_once()
            sdk.pipeline.return_value.stop.assert_called_once()
            probe.assert_not_called()
            self.assertIsNone(self.cam.pipeline)
            self.assertIn("No other profile was attempted", self.cam.last_error)
            self.assertEqual(self.cam.config.COLOR_WIDTH, 640)

    def test_capture_publishes_yuyv_frame_from_sdk_uint16_buffer(self):
        packed = np.array([[[16, 128], [235, 128]]], np.uint8)
        frames = Mock()
        cf = frames.get_color_frame.return_value
        cf.get_data.return_value = packed.view(np.uint16).reshape(1, 2)
        cf.get_profile.return_value.format.return_value = "format.yuyv"
        cf.get_width.return_value = 2
        cf.get_height.return_value = 1
        frames.get_depth_frame.return_value.get_data.return_value = np.ones((1, 2), np.uint16)
        self.cam.config.COLOR_FORMAT = "yuyv"
        self.cam.pipeline = Mock()
        self.cam.pipeline.wait_for_frames.return_value = frames
        self.cam.align = Mock()
        self.cam.align.process.return_value = frames
        self.cam._running = True
        stop = lambda *_: setattr(self.cam, "_running", False)
        self.cam.add_frame_callback(stop)
        with patch("core.camera.time.sleep", side_effect=stop):
            self.cam._capture_loop()
        result = self.cam.get_frames()["color"]
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(result, [[[0, 0, 0], [255, 255, 255]]])


class ColorConversionTests(unittest.TestCase):
    def frame(self, data, fmt="yuyv", width=2, height=2):
        frame = Mock()
        frame.get_data.return_value = data
        frame.get_profile.return_value.format.return_value = f"format.{fmt}"
        frame.get_width.return_value = width
        frame.get_height.return_value = height
        return frame

    def test_sdk_uint16_yuyv_preserves_packed_bytes(self):
        import cv2
        packed = np.array([[[16, 128], [235, 128]],
                           [[81, 90], [145, 240]]], dtype=np.uint8)
        sdk_array = packed.view(np.uint16).reshape(2, 2)
        expected = cv2.cvtColor(packed, cv2.COLOR_YUV2BGR_YUYV)
        actual = camera._color_frame_to_bgr(self.frame(sdk_array))
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(actual.dtype, np.uint8)
        self.assertEqual(actual.shape, (2, 2, 3))

    def test_yuyv_accepts_byte_layouts_and_padded_rows(self):
        packed = np.array([[[16, 128], [235, 128]],
                           [[81, 90], [145, 240]]], dtype=np.uint8)
        padded = np.zeros((2, 8), np.uint8)
        padded[:, :4] = packed.reshape(2, 4)
        layouts = (packed, packed.reshape(2, 4),
                   padded[:, :4].view(np.uint16))
        import cv2
        expected = cv2.cvtColor(packed, cv2.COLOR_YUV2BGR_YUYV)
        for data in layouts:
            with self.subTest(shape=data.shape, strides=data.strides):
                np.testing.assert_array_equal(
                    camera._color_frame_to_bgr(self.frame(data)), expected
                )

    def test_actual_frame_format_controls_rgb_conversion(self):
        data = np.array([[[1, 2, 3], [4, 5, 6]]], np.uint8)
        for fmt, expected in (("bgr8", data), ("rgb8", data[:, :, ::-1])):
            with self.subTest(fmt=fmt):
                result = camera._color_frame_to_bgr(self.frame(data, fmt, 2, 1))
                np.testing.assert_array_equal(result, expected)
                self.assertFalse(np.shares_memory(result, data))

    def test_invalid_layouts_fail_with_frame_metadata(self):
        cases = [
            (np.zeros((2, 2), np.uint8), "yuyv", 2),
            (np.zeros((2, 2), np.float32), "yuyv", 2),
            (np.zeros((2, 3), np.uint16), "yuyv", 3),
            (np.zeros((2, 2), np.uint16), "bgr8", 2),
            (np.zeros((2, 2), np.uint8), "y8", 2),
        ]
        for data, fmt, width in cases:
            with self.subTest(fmt=fmt, dtype=data.dtype, width=width):
                with self.assertRaisesRegex(ValueError, "format=.*shape=.*dtype="):
                    camera._color_frame_to_bgr(self.frame(data, fmt, width))


class FakeTracker(BaseTracker):
    def initialize(self):
        return True

    def process(self, frame, depth_frame=None):
        return [float(depth_frame[0, 0]) * self.depth_scale]

    def draw(self, frame, results):
        return frame


class TrackerTests(unittest.TestCase):
    def test_each_tracker_uses_configured_depth_units(self):
        from trackers.mediapipe_tracker import MediaPipeTracker
        from trackers.mmpose_tracker import MMPoseTracker
        from trackers.posenet_tracker import PoseNetTracker
        color = np.zeros((4, 4, 3), np.uint8)
        depth = np.full((4, 4), 1000, np.uint16)
        mediapipe = MediaPipeTracker()
        mediapipe._api = "solutions"
        mediapipe._pose = Mock()
        mediapipe._pose.process.return_value = SimpleNamespace(
            pose_landmarks=SimpleNamespace(landmark=[SimpleNamespace(x=0.5, y=0.5, visibility=1.0)])
        )
        mmpose = MMPoseTracker()
        mmpose._inferencer = lambda *args, **kwargs: iter([{
            "predictions": [[{"keypoints": [[2, 2]], "keypoint_scores": [1.0]}]]
        }])
        movenet = PoseNetTracker()
        tensor = Mock()
        tensor.numpy.return_value = np.array([[[[0.5, 0.5, 1.0]]]])
        movenet._model = lambda *args: {"output_0": tensor}
        with patch.dict(sys.modules, {"tensorflow": Mock()}):
            for tracker in (mediapipe, mmpose, movenet):
                with self.subTest(tracker=type(tracker).__name__):
                    tracker._initialized = True
                    tracker.depth_scale = 0.0001
                    results = tracker.process(color, depth)
                    self.assertEqual(len(results), 1)
                    self.assertAlmostEqual(results[0].keypoints[0].z, 0.1)

    def test_camera_depth_scale_reaches_tracker(self):
        manager = TrackerManager()
        manager.add_tracker("fake", FakeTracker())
        result = manager.process_frame(np.zeros((1, 1, 3)), np.array([[1000]]), depth_scale=0.0001)
        self.assertEqual(result, {"fake": [0.1]})

    def test_invalid_depth_scale_is_rejected(self):
        for scale in (0, -1, float("nan"), float("inf")):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                TrackerManager().process_frame(np.zeros((1, 1, 3)), depth_scale=scale)

    def test_slow_inference_is_not_left_running(self):
        tracker = FakeTracker()
        completed = threading.Event()

        def process(*args):
            time.sleep(0.6)
            completed.set()
            return ["finished"]

        tracker.process = process
        manager = TrackerManager()
        manager.add_tracker("slow", tracker)
        result = manager.process_frame(np.zeros((1, 1, 3)))
        self.assertTrue(completed.is_set())
        self.assertEqual(result, {"slow": ["finished"]})

    def test_release_waits_for_inference(self):
        entered, finish, released = threading.Event(), threading.Event(), threading.Event()
        tracker = FakeTracker()
        tracker.process = lambda *args: (entered.set(), finish.wait(3), [])[2]
        tracker.release = released.set
        manager = TrackerManager()
        manager.add_tracker("fake", tracker)
        worker = threading.Thread(target=manager.process_frame, args=(np.zeros((1, 1, 3)),))
        worker.start()
        self.assertTrue(entered.wait(1))
        closer = threading.Thread(target=manager.release_all)
        closer.start()
        try:
            self.assertFalse(released.wait(0.05))
        finally:
            finish.set()
            worker.join(3)
            closer.join(3)
        self.assertTrue(released.is_set())


class RecordingTests(unittest.TestCase):
    def test_failed_video_writer_does_not_start_recording(self):
        with tempfile.TemporaryDirectory() as directory, patch("utils.recorder.cv2.VideoWriter") as factory:
            factory.return_value.isOpened.return_value = False
            recorder = VideoRecorder(directory)
            try:
                self.assertEqual(recorder.start(), "")
                self.assertFalse(recorder.is_recording)
                factory.return_value.release.assert_called_once()
            finally:
                recorder.stop()


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        from ui.main_window import MainWindow
        cls.app = QApplication.instance() or QApplication([])
        cls.window_class = MainWindow

    def setUp(self):
        with patch("ui.main_window.QTimer.singleShot"):
            self.window = self.window_class()

    def tearDown(self):
        self.window.close()

    def test_connection_requires_explicit_selection_after_failed_scan(self):
        self.assertFalse(self.window._btn_connect.isEnabled())
        self.window._camera.last_error = "USB access denied"
        self.window._on_devices_found([])
        self.assertFalse(self.window._btn_connect.isEnabled())
        self.assertIn("USB access denied", self.window.statusBar().currentMessage())
        self.window._cmb_device.setCurrentIndex(1)
        self.assertIsNone(self.window._cmb_device.currentData())
        self.assertTrue(self.window._btn_connect.isEnabled())

    def test_recording_uses_actual_frame_size(self):
        self.window._camera._latest_frames["color"] = np.zeros((480, 640, 3), np.uint8)
        self.window._camera.config.COLOR_FPS = 15
        with patch.object(self.window._recorder, "start", return_value="") as start:
            self.window._start_recording()
            start.assert_called_once_with(fps=15, frame_size=(640, 480))

    def test_calibration_receives_frames_with_overlay_disabled(self):
        color = np.zeros((8, 8, 3), np.uint8)
        self.window._camera._latest_frames["color"] = color
        self.window._show_calibration_overlay = False
        self.window._update_display()
        self.assertIs(self.window._calib_panel._current_frame, color)

    def test_connect_thread_reports_unexpected_failure(self):
        from ui.main_window import ConnectThread
        cam = Mock()
        cam.connect.side_effect = RuntimeError("device removed")
        worker = ConnectThread(cam, "test-device")
        results = []
        worker.connect_result.connect(results.append)
        worker.run()
        self.assertEqual(results, [False])
        self.assertEqual(cam.last_error, "device removed")

    def test_close_during_scan_does_not_destroy_running_thread(self):
        self.window._scan_thread = Mock()
        self.window._scan_thread.isRunning.return_value = True
        event = Mock()
        try:
            self.window.closeEvent(event)
            event.ignore.assert_called_once()
            event.accept.assert_not_called()
        finally:
            self.window._scan_thread = None

    def test_frame_processor_does_not_repeat_same_capture(self):
        from ui.main_window import FrameProcessor
        cam = Mock()
        cam.get_frames.return_value = {
            "color": np.zeros((2, 2, 3), np.uint8), "depth": None, "timestamp": 1
        }
        processor = FrameProcessor(cam)
        manager = Mock()
        manager.process_frame.return_value = {}
        manager.draw_all.return_value = np.zeros((2, 2, 3), np.uint8)
        processor.set_tracker_manager(manager)
        timer = threading.Timer(0.05, lambda: setattr(processor, "_running", False))
        timer.start()
        try:
            processor.run()
        finally:
            timer.join()
        self.assertEqual(manager.process_frame.call_count, 1)

    def test_frame_processor_can_stop_before_processing_starts(self):
        from ui.main_window import FrameProcessor
        processor = FrameProcessor(Mock())
        processor.stop()
        worker = threading.Thread(target=processor.run, daemon=True)
        worker.start()
        worker.join(0.2)
        try:
            self.assertFalse(worker.is_alive())
        finally:
            processor._running = False
            worker.join(1)


class StreamTestTests(unittest.TestCase):
    def test_missing_frames_fail_and_always_disconnect(self):
        import test_stream
        cam = Mock()
        cam.connect.return_value = True
        cam.get_frames.return_value = {"color": None, "depth": None}
        with patch.object(test_stream, "RealSenseCamera", return_value=cam):
            self.assertEqual(test_stream.main(duration=0.01), 1)
        cam.disconnect.assert_called_once()

    def test_repeated_frame_is_counted_once(self):
        import test_stream
        cam = Mock()
        cam.get_frames.return_value = {"color": np.zeros((1, 1, 3)), "depth": np.zeros((1, 1)), "timestamp": 123}
        with patch.object(test_stream, "RealSenseCamera", return_value=cam), patch("builtins.print") as output:
            self.assertEqual(test_stream.main(duration=0.03), 0)
        self.assertTrue(any("Received 1 distinct frames" in str(call) for call in output.call_args_list))


if __name__ == "__main__":
    unittest.main()
