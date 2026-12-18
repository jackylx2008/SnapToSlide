"""验证 LaunchServices、权限错误和取消协议；不请求真实照片授权。"""
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from flows.modules.photos import PhotosSource, Cancelled


class PhotosBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = PhotosSource(Path(self.temp.name))
        self.binary = Path(self.temp.name) / "Sample Photos.app/Contents/MacOS/PhotosBridge"

    def tearDown(self):
        self.temp.cleanup()

    def fake_launch(self, rows):
        def launch(command, **kwargs):
            self.command = command
            self.result_file = Path(command[command.index("--stdout") + 1])
            self.result_file.write_text("".join(json.dumps(row) + "\n" for row in rows))
            process = Mock()
            process.returncode = 0
            process.poll.return_value = 0
            process.stderr = io.StringIO()
            return process
        return launch

    def test_launches_app_bundle_via_system_and_reads_result(self):
        rows = [{"authorization": "not_determined", "bundle_id": "test.photos"}, {"bridge_complete": True}]
        with patch.object(self.source, "helper", return_value=self.binary), patch(
            "flows.modules.photos.subprocess.Popen", side_effect=self.fake_launch(rows)
        ):
            result = self.source._run(["status"], threading.Event(), 1)
        self.assertEqual(result, rows)
        self.assertEqual(self.command[:3], ["/usr/bin/open", "-n", "-W"])
        self.assertIn(str(self.binary.parents[2]), self.command)
        self.assertNotIn(str(self.binary), self.command)
        self.assertFalse(self.result_file.parent.exists())

    def test_permission_denial_preserves_actionable_message(self):
        with patch.object(self.source, "helper", return_value=self.binary), patch(
            "flows.modules.photos.subprocess.Popen", side_effect=self.fake_launch([{"error": "请打开照片权限设置"}])
        ):
            with self.assertRaisesRegex(RuntimeError, "照片权限设置"):
                self.source._run(["authorize"], threading.Event(), 1)
        self.assertFalse(self.result_file.parent.exists())

    def test_missing_completion_is_not_a_successful_empty_scan(self):
        with patch.object(self.source, "helper", return_value=self.binary), patch(
            "flows.modules.photos.subprocess.Popen", side_effect=self.fake_launch([])
        ), self.assertLogs("flows.modules.photos", level="ERROR"):
            with self.assertRaisesRegex(RuntimeError, "系统未能启动"):
                self.source._run(["scan", "0", "1"], threading.Event(), 1)

    def test_cancel_creates_marker_and_waits_for_own_app(self):
        cancel = threading.Event()
        process = Mock()
        process.returncode = None
        process.poll.side_effect = lambda: process.returncode
        process.stderr = io.StringIO()
        def launch(command, **kwargs):
            self.cancel_file = Path(command[command.index("--cancel-file") + 1])
            cancel.set()
            return process
        def wait(timeout):
            self.assertTrue(self.cancel_file.exists())
            process.returncode = 0
        process.wait.side_effect = wait
        with patch.object(self.source, "helper", return_value=self.binary), patch(
            "flows.modules.photos.subprocess.Popen", side_effect=launch
        ):
            with self.assertRaises(Cancelled):
                self.source._run(["authorize"], cancel, 1)
        process.wait.assert_called_once()
        process.kill.assert_not_called()
        self.assertFalse(self.cancel_file.parent.exists())
