"""Verify diagnostic control flow without importing the SDK or accessing USB."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"pyrealsense2": None, "core.camera": None}), \
            patch("subprocess.run", side_effect=AssertionError("Unexpected subprocess")), \
            patch("subprocess.Popen", side_effect=AssertionError("Unexpected subprocess")):
        spec.loader.exec_module(module)
    return module


class DiagnosticTests(unittest.TestCase):
    def test_import_and_default_commands_do_not_access_sdk_or_usb(self):
        for name in ("check_camera", "discover_formats"):
            with self.subTest(name=name):
                module = load_script(name)
                with patch.dict(sys.modules, {"pyrealsense2": None, "core.camera": None}), \
                        patch("subprocess.run", side_effect=AssertionError("Unexpected subprocess")), \
                        patch("subprocess.Popen", side_effect=AssertionError("Unexpected subprocess")), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(module.main([]), 0)

    def test_list_is_offline_and_preserves_original_numbering(self):
        module = load_script("discover_formats")
        with patch.object(module, "test_combo") as probe, contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(module.main(["--list"]), 0)
            probe.assert_not_called()
        self.assertEqual(len(output.getvalue().splitlines()), 100)
        self.assertEqual(module.candidate_profiles()[50], (640, 480, "bgr8", 60, 1280, 720, 15))

    def test_invalid_selection_never_probes(self):
        module = load_script("discover_formats")
        for args in (["--profile", "0"], ["--profile", "101"], ["--save"], ["--list", "--profile", "1"]):
            with self.subTest(args=args), patch.object(module, "test_combo") as probe, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    module.main(args)
                probe.assert_not_called()

    def test_failed_probe_is_logged_without_retry_or_config_overwrite(self):
        module = load_script("discover_formats")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "discovered_config.json"
            config.write_text('{"existing": true}')

            def failed(*profile):
                records = (root / "profile_probe_history.jsonl").read_text().splitlines()
                self.assertEqual(json.loads(records[0])["status"], "started")
                return False, "TIMEOUT"

            with patch.object(module, "__file__", str(root / "discover_formats.py")), \
                    patch.object(module, "test_combo", side_effect=failed) as probe, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(["--profile", "51", "--save"]), 1)
                probe.assert_called_once_with(*module.candidate_profiles()[50])
            self.assertEqual(json.loads(config.read_text()), {"existing": True})
            records = [json.loads(line) for line in (root / "profile_probe_history.jsonl").read_text().splitlines()]
            self.assertEqual([r["status"] for r in records], ["started", "failed"])

    def test_success_saves_only_when_requested(self):
        module = load_script("discover_formats")
        for save in (False, True):
            with self.subTest(save=save), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with patch.object(module, "__file__", str(root / "discover_formats.py")), \
                        patch.object(module, "test_combo", return_value=(True, "")) as probe, \
                        contextlib.redirect_stdout(io.StringIO()):
                    args = ["--profile", "45"] + (["--save"] if save else [])
                    self.assertEqual(module.main(args), 0)
                    probe.assert_called_once()
                self.assertEqual((root / "discovered_config.json").exists(), save)

    def test_timeout_and_native_crash_do_not_trigger_retry(self):
        module = load_script("discover_formats")
        profile = module.candidate_profiles()[44]
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("probe", 20)) as run:
            ok, error = module.test_combo(*profile)
            self.assertFalse(ok)
            self.assertIn("TIMEOUT", error)
            run.assert_called_once()
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], -11, '{"ok":true}', "crash")) as run:
            ok, error = module.test_combo(*profile)
            self.assertFalse(ok)
            self.assertIn("-11", error)
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
