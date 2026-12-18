"""浏览器启动独立于页面服务；窗口定位失败时保持服务可用。"""
import json
import platform
import subprocess
import threading
import webbrowser
from pathlib import Path

from flows.modules.photos import PhotosSource
from logging_config import get_logger

logger = get_logger(__name__)


def open_page(url, root):
    chrome = Path("/Applications/Google Chrome.app")
    if platform.system() == "Darwin" and chrome.exists():
        # Chrome 的原生窗口 ID 明确指向本次新建窗口，避免移动用户已有页面。
        script = '''on run argv
set targetURL to item 1 of argv
set x to (item 2 of argv) as integer
set y to (item 3 of argv) as integer
set w to (item 4 of argv) as integer
set h to (item 5 of argv) as integer
tell application "Google Chrome"
    set previousIDs to id of every window
    set createdWindow to make new window
    set createdID to id of createdWindow
    set URL of active tab of createdWindow to targetURL
    activate
    repeat 40 times
        if (title of active tab of createdWindow) contains "SnapToSlide" then
            if previousIDs does not contain createdID then
                set bounds of createdWindow to {x, y, x + w, y + h}
            end if
            return "positioned"
        end if
        delay 0.2
    end repeat
    return "timeout"
end tell
end run'''
        try:
            source = PhotosSource(root)
            binary = source.helper(threading.Event())
            result = subprocess.run([str(binary), "screen"], capture_output=True, text=True, timeout=10, check=True)
            screen = json.loads(result.stdout)
            values = [str(round(screen[key])) for key in ("x", "y", "width", "height")]
            result = subprocess.run(["osascript", "-e", script, url, *values],
                                    capture_output=True, text=True, timeout=20, check=True)
            if result.stdout.strip() == "timeout":
                logger.warning("浏览器窗口定位超时，页面保持打开")
            return
        except Exception:
            logger.warning("专用浏览器启动或主显示器定位失败，改用系统默认浏览器", exc_info=True)
    try:
        if not webbrowser.open(url, new=1):
            logger.warning("自动打开浏览器失败，请手动访问 %s", url)
    except Exception:
        logger.warning("自动打开浏览器失败，请手动访问 %s", url, exc_info=True)
