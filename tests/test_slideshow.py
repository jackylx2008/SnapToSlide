import json
import math
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from flows.modules.config_loader import load_config
from flows.modules.context import Context
from flows.modules.models import Options, Photo, group_photos
from flows.modules.photos import Cancelled, PhotosSource
from flows.workflows.slideshow import export, scan

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def options(**kwargs):
    return Options(START, START + timedelta(days=1), **kwargs)


class FakeSource:
    def __init__(self, seconds=(0, 5, 10, 30, 35), failed=(), corrupt=()):
        self.photos = [Photo(f"sample-{i}", START + timedelta(seconds=m)) for i, m in enumerate(seconds)]
        self.failed = set(failed)
        self.corrupt = set(corrupt)

    def scan(self, options, cancel, progress):
        return self.photos, []

    def authorize(self, cancel, progress):
        return {"authorization": "authorized", "bundle_id": "test.photos"}

    def export(self, photos, directory, options, cancel, progress, timeout=120):
        paths, warnings = {}, []
        for i, photo in enumerate(photos):
            if photo.identifier in self.failed:
                warnings.append({"id": photo.identifier, "error": "模拟 iCloud 照片不可用"})
                continue
            path = directory / f"{i}.jpg"
            if photo.identifier in self.corrupt:
                path.write_bytes(b"invalid-image")
            else:
                Image.new("RGB", (300, 600) if i % 2 else (800, 400), (40+i*15, 100, 80)).save(path)
            paths[photo.identifier] = path
        return paths, warnings


class GroupTests(unittest.TestCase):
    def test_default_ten_seconds_boundary_and_adjacent_chain(self):
        opts = options()
        self.assertEqual(opts.gap_seconds, 10)
        groups = group_photos(FakeSource((0, 10, 20, 31)).photos, opts.gap_seconds)
        self.assertEqual([len(group) for group in groups], [3, 1])

    def test_legacy_minute_payload_rejected(self):
        with self.assertRaisesRegex(ValueError, "刷新"):
            Options.from_dict({"start": START.isoformat(), "end": (START + timedelta(days=1)).isoformat(), "gap_minutes": 30})

    def test_adjacent_chain_and_exact_gap(self):
        source = FakeSource((60, 0, 30, 120))
        groups = group_photos(source.photos, 30)
        self.assertEqual([[p.taken_at.second for p in g] for g in groups], [[0, 30, 0], [0]])
        self.assertEqual([len(g) for g in groups], [3, 1])

    def test_duplicate_times_sorted_stably(self):
        photos = [Photo("b", START), Photo("a", START)]
        self.assertEqual([p.identifier for p in group_photos(photos, 1)[0]], ["a", "b"])

    def test_empty(self):
        self.assertEqual(group_photos([], 30), [])

    def test_invalid_parameters(self):
        for value in (0, -1, math.nan, math.inf):
            with self.subTest(value=value), self.assertRaises(ValueError):
                options(gap_seconds=value)
        for value in (3, True, 4.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                options(photos_per_slide=value)
        with self.assertRaises(ValueError):
            Options(START, START)
        with self.assertRaises(ValueError):
            Options(START.replace(tzinfo=None), START + timedelta(days=1))

    def test_start_inclusive_end_exclusive(self):
        source = FakeSource((-1, 0, 86399, 86400))
        groups, preview = scan(source, options(), threading.Event(), lambda *args: None)
        self.assertEqual(preview["photo_count"], 2)
        self.assertEqual([p.identifier for g in groups for p in g], ["sample-1", "sample-2"])

    def test_timezone_comparison(self):
        local = timezone(timedelta(hours=8))
        opts = Options(START.astimezone(local), (START + timedelta(hours=1)).astimezone(local))
        _, preview = scan(FakeSource((0, 3599, 3600)), opts, threading.Event(), lambda *args: None)
        self.assertEqual(preview["photo_count"], 2)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name) / "output"
        self.context = Context(ROOT, {"app": {"output_dir": self.output}, "flows": {"slideshow": {"image_timeout_seconds": 1}}})
        self.cancel = threading.Event()

    def tearDown(self):
        self.temp.cleanup()

    def run_export(self, source, opts=None):
        opts = opts or options(photos_per_slide=2)
        groups, _ = scan(source, opts, self.cancel, lambda *args: None)
        result = export(self.context, source, groups, opts, self.cancel, lambda *args: None)
        return result, Presentation(str(self.output / result["filename"]))

    def test_group_pagination_and_aspect_ratio(self):
        result, deck = self.run_export(FakeSource())
        self.assertEqual(len(deck.slides), 3)  # 3 张一组两页；2 张另一组一页。
        counts = []
        for slide in deck.slides:
            pictures = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
            counts.append(len(pictures))
            for picture in pictures:
                width, height = picture.image.size
                self.assertAlmostEqual(picture.width / picture.height, width / height, places=5)
        self.assertEqual(counts, [2, 1, 2])
        self.assertEqual(result["failed_count"], 0)
        self.assertFalse(list(self.output.glob(".snap-*")))

    def test_all_layout_capacities(self):
        for capacity in (1, 2, 4, 6, 9):
            with self.subTest(capacity=capacity):
                _, deck = self.run_export(FakeSource(), options(photos_per_slide=capacity))
                self.assertEqual(len(deck.slides), math.ceil(3/capacity) + math.ceil(2/capacity))
                for slide in deck.slides:
                    for shape in slide.shapes:
                        self.assertGreaterEqual(shape.left, 0)
                        self.assertGreaterEqual(shape.top, 0)
                        self.assertLessEqual(shape.left + shape.width, deck.slide_width)
                        self.assertLessEqual(shape.top + shape.height, deck.slide_height)

    def test_failure_keeps_group_placeholder_and_report(self):
        result, deck = self.run_export(FakeSource(failed=("sample-1",), corrupt=("sample-4",)))
        self.assertEqual(len(deck.slides), 3)
        self.assertEqual(result["failed_count"], 2)
        report = json.loads((self.output / result["report"]).read_text())
        self.assertEqual(report["photo_count"], 5)
        self.assertEqual(report["gap_seconds"], 10)
        self.assertNotIn("gap_minutes", report)
        self.assertEqual(len(report["groups"]), 2)
        texts = [s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame]
        self.assertEqual(texts.count("照片无法读取"), 2)

    def test_all_unavailable_creates_no_deck(self):
        source = FakeSource(failed=tuple(f"sample-{i}" for i in range(5)))
        with self.assertRaisesRegex(RuntimeError, "没有可用照片"):
            self.run_export(source)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_all_corrupt_creates_no_deck(self):
        with self.assertRaisesRegex(RuntimeError, "所有照片均无法解码"):
            self.run_export(FakeSource(corrupt=tuple(f"sample-{i}" for i in range(5))))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_cancel_mid_export_removes_temporary_files(self):
        source = FakeSource()
        groups, _ = scan(source, options(), self.cancel, lambda *args: None)
        def progress(*args):
            self.cancel.set()
        with self.assertRaises(Cancelled):
            export(self.context, source, groups, options(), self.cancel, progress)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_permission_error_no_partial_output(self):
        with patch("flows.workflows.slideshow.os.replace", side_effect=PermissionError("read-only")):
            with self.assertRaises(PermissionError):
                self.run_export(FakeSource())
        self.assertEqual(list(self.output.iterdir()), [])

    def test_repeated_exports_never_overwrite(self):
        first, _ = self.run_export(FakeSource())
        second, _ = self.run_export(FakeSource())
        self.assertNotEqual(first["filename"], second["filename"])
        self.assertEqual(len(list(self.output.glob("*.pptx"))), 2)


class ConfigTests(unittest.TestCase):
    def test_environment_precedence_unicode_path_and_platform_root(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"OUTPUT_DIR": "结果"}, clear=True), patch("platform.system", return_value="Darwin"):
            root = Path(tmp)
            (root / "config.yaml").write_text('app:\n  output_dir: ${OUTPUT_DIR:-output}\n  cloudstation_root: ${CLOUDSTATION_ROOT}\n  port: ${PORT:-0}\n', encoding="utf-8")
            (root / "common.env").write_text('OUTPUT_DIR=ignored\nCLOUDSTATION_ROOT_MACOS=~/sample\n', encoding="utf-8")
            config = load_config(root)
            self.assertEqual(config["app"]["output_dir"], root / "结果")
            self.assertEqual(config["app"]["cloudstation_root"], Path("~/sample").expanduser())

    def test_unsupported_platform_has_clear_error(self):
        with patch("platform.system", return_value="Windows"):
            with self.assertRaisesRegex(RuntimeError, "仅支持 macOS"):
                PhotosSource(ROOT).helper(threading.Event())


if __name__ == "__main__":
    unittest.main()
