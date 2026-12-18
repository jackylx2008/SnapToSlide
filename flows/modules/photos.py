"""通过独立的 macOS PhotoKit helper 读取系统图库，不触碰图库数据库。"""
import json
import platform
import plistlib
import subprocess
import shutil
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from flows.modules.models import Photo
from logging_config import get_logger

logger = get_logger(__name__)


class Cancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel.is_set():
        raise Cancelled("任务已取消")


class PhotosSource:
    def __init__(self, root: Path):
        self.root = root
        self._build_lock = threading.Lock()

    def helper(self, cancel: threading.Event) -> Path:
        if platform.system() != "Darwin":
            raise RuntimeError("系统照片读取仅支持 macOS；PPT 和分组模块可跨平台运行")
        with self._build_lock:
            source = self.root / "flows/native/PhotosBridge.swift"
            bundle = self.root / ".runtime/SnapToSlide Photos.app/Contents"
            entitlement_file = self.root / "flows/native/PhotosBridge.entitlements"
            binary = bundle / "MacOS/PhotosBridge"
            if binary.exists() and binary.stat().st_mtime >= max(source.stat().st_mtime, entitlement_file.stat().st_mtime):
                return binary
            binary.parent.mkdir(parents=True, exist_ok=True)
            (bundle / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleIdentifier": "local.snaptoslide.photos",
                "CFBundleName": "SnapToSlide Photos", "CFBundleDisplayName": "SnapToSlide Photos",
                "CFBundleExecutable": "PhotosBridge", "CFBundlePackageType": "APPL",
                "CFBundleVersion": "2", "LSUIElement": True,
                "NSPhotoLibraryUsageDescription": "按所选时间范围读取照片并制作本地 PPT。不会修改或删除图库内容。",
            }))
            try:
                build = subprocess.run(["xcrun", "swiftc", "-O", str(source), "-o", str(binary)],
                                       capture_output=True, text=True, timeout=180)
            except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError("编译照片适配器失败，请安装 Xcode Command Line Tools：xcode-select --install") from exc
            if build.returncode:
                raise RuntimeError("编译照片适配器失败：" + build.stderr[-3000:])
            subprocess.run(["codesign", "--force", "--sign", "-", "--entitlements", str(entitlement_file), str(bundle.parent)],
                           check=True, capture_output=True)
            check_cancel(cancel)
            return binary

    def _run(self, args, cancel, timeout):
        check_cancel(cancel)
        binary = self.helper(cancel)
        check_cancel(cancel)
        # 通过 LaunchServices 启动完整 app，使 TCC 授权归属该 app。
        # open 不是 helper 的父进程；结果通过私有临时文件传递，取消通过标记文件传递。
        directory = Path(tempfile.mkdtemp(prefix="snap-photos-"))
        output = directory / "result.jsonl"
        diagnostic = directory / "diagnostic.log"
        cancel_file = directory / "cancel"
        output.touch(mode=0o600)
        diagnostic.touch(mode=0o600)
        command = ["/usr/bin/open", "-n", "-W", "-g", "--stdout", str(output),
                   "--stderr", str(diagnostic), str(binary.parents[2]), "--args",
                   "--cancel-file", str(cancel_file), "--deadline", str(time.time() + timeout), *args]
        process = None
        try:
            process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            deadline = time.monotonic() + timeout
            while process.poll() is None:
                check_cancel(cancel)
                if time.monotonic() > deadline:
                    raise TimeoutError("照片服务超时，请检查照片授权或 iCloud 网络")
                cancel.wait(0.1)
            check_cancel(cancel)
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
            for row in rows:
                if "error" in row and "id" not in row:
                    raise RuntimeError(row["error"])
            if process.returncode or not any(row.get("bridge_complete") for row in rows):
                logger.error("照片组件启动失败：%s", (diagnostic.read_text(errors="replace") + process.stderr.read())[-2000:])
                raise RuntimeError("系统未能启动照片组件。请关闭旧启动器后重启项目，再点击「请求照片权限」。")
            return rows
        finally:
            if process is not None and process.poll() is None:
                cancel_file.touch()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    # 保留取消标记至本次 app 退出，不误杀其他实例，也不遗失取消请求。
                    def reap(cleanup_directory=directory, waiting_process=process):
                        waiting_process.wait()
                        if waiting_process.stderr:
                            waiting_process.stderr.close()
                        shutil.rmtree(cleanup_directory, ignore_errors=True)
                    threading.Thread(target=reap, name="photos-cleanup", daemon=True).start()
                    logger.warning("照片组件仍在收尾，退出后自动清理临时目录")
                    directory = None
            if process is not None and process.poll() is not None and process.stderr:
                process.stderr.close()
            if directory is not None:
                shutil.rmtree(directory, ignore_errors=True)

    def authorize(self, cancel, progress):
        progress("等待系统照片授权，请在弹窗中允许访问", 0, 0)
        rows = self._run(["authorize"], cancel, 300)
        return next(row for row in rows if "authorization" in row)

    def scan(self, options, cancel, progress):
        progress("正在读取图库；首次运行可能需要编译及系统照片授权", 0, 0)
        rows = self._run(["scan", str(options.start.timestamp()), str(options.end.timestamp())], cancel, 300)
        photos = [Photo(row["id"], datetime.fromtimestamp(row["timestamp"], timezone.utc))
                  for row in rows if "id" in row]
        warnings = ["系统仅授权了部分照片，本次结果仅包含已授权内容"] if any(row.get("limited") for row in rows) else []
        return photos, warnings

    def export(self, photos, directory, options, cancel, progress, timeout=120):
        paths = {photo.identifier: directory / f"{i:06d}.jpg" for i, photo in enumerate(photos)}
        # 分批请求，以便更新进度和响应取消。
        warnings = []
        available = {}
        for offset in range(0, len(photos), 8):
            check_cancel(cancel)
            batch = photos[offset:offset + 8]
            manifest = directory / "manifest.json"
            manifest.write_text(json.dumps({"items": [{"id": p.identifier, "path": str(paths[p.identifier])}
                for p in batch], "network": options.allow_icloud_download, "timeout": float(timeout)}), encoding="utf-8")
            rows = self._run(["export", str(manifest)], cancel, len(batch) * timeout + 150)
            for row in rows:
                if row.get("ok") and paths[row["id"]].exists():
                    available[row["id"]] = paths[row["id"]]
                elif "id" in row:
                    warnings.append({"id": row["id"], "error": row.get("error", "照片读取失败")})
            progress("正在读取照片", min(offset + len(batch), len(photos)), len(photos))
        return available, warnings
