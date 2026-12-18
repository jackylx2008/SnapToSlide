import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

from flows.gui.server import PageService
from flows.modules.context import Context
from flows.modules.photos import Cancelled
from tests.test_slideshow import ROOT, START, FakeSource, options


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        context = Context(ROOT, {"app": {"port": 0, "output_dir": Path(self.temp.name)},
            "flows": {"slideshow": {"image_timeout_seconds": 1}}})
        self.service = PageService(context, FakeSource())
        self.service.start()

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def request(self, path, data=None, token=True, headers=None):
        values = {"Content-Type": "application/json"}
        if token:
            values["X-Session-Token"] = self.service.app.token
        values.update(headers or {})
        return build_opener(ProxyHandler({})).open(Request(self.service.url + path,
            data=None if data is None else json.dumps(data).encode(), headers=values), timeout=5)

    def wait_done(self):
        worker = self.service.app.worker
        worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        return self.service.app.status()

    def scan(self):
        opts = options()
        with self.request("/api/scan", {"start": opts.start.isoformat(), "end": opts.end.isoformat()}) as response:
            self.assertEqual(response.status, 202)
        result = self.wait_done()
        self.assertEqual(result["status"], "complete")
        return result

    def test_complete_api_workflow_and_safe_download(self):
        with self.request("/", token=False) as response:
            html = response.read().decode()
            self.assertIn("SnapToSlide", html)
            self.assertNotIn("SESSION_TOKEN", html)
        state = self.scan()
        self.assertEqual(state["preview"]["group_count"], 2)
        self.request("/api/export", {"scan_id": state["scan_id"]}).close()
        state = self.wait_done()
        self.assertEqual(state["status"], "complete")
        with self.request("/api/download", {"filename": state["result"]["filename"]}) as response:
            self.assertEqual(response.read(2), b"PK")
        with self.assertRaises(HTTPError) as error:
            self.request("/api/download", {"filename": "../../common.env"})
        self.assertEqual(error.exception.code, 404)
        error.exception.close()

    def test_reject_missing_token_cross_origin_and_bad_host(self):
        for kwargs in ({"token": False}, {"headers": {"Origin": "https://example.com"}},
                       {"headers": {"Host": "example.com"}}):
            with self.subTest(kwargs=kwargs), self.assertRaises(HTTPError) as error:
                self.request("/api/cancel", {}, **kwargs)
            self.assertEqual(error.exception.code, 403, error.exception.read().decode())
            error.exception.close()

    def test_invalid_options_and_stale_scan_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.request("/api/scan", {"start": START.isoformat(), "end": START.isoformat()})
        self.assertEqual(error.exception.code, 400)
        error.exception.close()
        self.scan()
        with self.assertRaises(HTTPError) as error:
            self.request("/api/export", {"scan_id": "stale"})
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_request_permission_without_scanning(self):
        from unittest.mock import patch
        with patch.object(self.service.app.source, "scan", side_effect=AssertionError("不得扫描图库")):
            self.request("/api/photos/authorize", {}).close()
            state = self.wait_done()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["permission"]["authorization"], "authorized")
        self.assertIsNone(self.service.app.snapshot)

    def test_duplicate_task_blocked_and_shutdown_cancels_worker(self):
        started = threading.Event()
        class SlowSource(FakeSource):
            def scan(self, options, cancel, progress):
                started.set()
                if cancel.wait(3):
                    raise Cancelled()
                return super().scan(options, cancel, progress)
        self.service.app.source = SlowSource()
        opts = options()
        data = {"start": opts.start.isoformat(), "end": opts.end.isoformat()}
        self.service.app.start("scan", data)
        self.assertTrue(started.wait(1))
        with self.assertRaisesRegex(ValueError, "已有任务"):
            self.service.app.start("scan", data)
        self.service.app.close()
        self.assertEqual(self.service.app.status()["status"], "cancelled")
        self.assertFalse(self.service.app.worker.is_alive())


if __name__ == "__main__":
    unittest.main()
