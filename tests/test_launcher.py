"""用隐藏 Tk 窗口验证启动复用、线程消息和退出，不打开浏览器或图库。"""
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from flows.gui.launcher import run_launcher
from flows.modules.context import Context


class LauncherTests(unittest.TestCase):
    def test_hidden_launcher_reuses_service_and_closes(self):
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
        except (ImportError, tk.TclError) as exc:
            self.skipTest(f"当前环境无 Tk 桌面支持：{exc}")
        service = Mock()
        service.url = "http://127.0.0.1:12345"
        browser = Mock()
        stage = 0
        timed_out = False
        deadline = time.monotonic() + 5

        def tick():
            nonlocal stage, timed_out
            if time.monotonic() > deadline:
                timed_out = True
                root.destroy()
                return
            frame = root.winfo_children()[0]
            button_frame = frame.winfo_children()[-1]
            start, stop = button_frame.winfo_children()
            if stage == 0:
                start.invoke()
                stage = 1
            elif stage == 1 and browser.call_count == 1 and not start.instate(["disabled"]):
                start.invoke()
                stage = 2
            elif stage == 2 and browser.call_count == 2 and not start.instate(["disabled"]):
                stop.invoke()
                stage = 3
            root.after(20, tick)

        root.after(0, tick)
        with patch("tkinter.Tk", return_value=root), patch("flows.gui.launcher.PageService", return_value=service) as factory, patch("flows.gui.launcher.open_page", browser):
            run_launcher(Context(Path.cwd(), {}))
        self.assertFalse(timed_out)
        self.assertEqual(stage, 3)
        factory.assert_called_once()
        service.start.assert_called_once()
        service.close.assert_called_once()
        self.assertEqual(browser.call_count, 2)
