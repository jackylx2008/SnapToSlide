"""仅监听本机的页面服务；一次处理一个任务，扫描快照用于后续导出。"""
import copy
import json
import mimetypes
import secrets
import platform
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from flows.modules.models import Options
from flows.modules.photos import Cancelled, PhotosSource
from flows.workflows import slideshow
from logging_config import get_logger

logger = get_logger(__name__)


class Workbench:
    def __init__(self, context, source=None):
        self.context = context
        self.source = source or PhotosSource(context.root)
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.worker = None
        self.closing = False
        self.snapshot = None
        self.files = {}
        self.state = {"status": "idle", "message": "选择时间范围，开始整理照片", "done": 0, "total": 0}

    def status(self):
        with self.lock:
            return copy.deepcopy(self.state)

    def progress(self, message, done, total):
        with self.lock:
            self.state.update(message=message, done=done, total=total)

    def start(self, action, data):
        with self.lock:
            if self.closing:
                raise ValueError("服务正在退出")
            if self.worker and self.worker.is_alive():
                raise ValueError("已有任务正在运行，请等待完成或取消")
            if action in ("scan", "authorize"):
                options = Options.from_dict(data) if action == "scan" else None
                self.snapshot = None
                self.state = {"status": "running", "action": action,
                              "message": "准备扫描" if action == "scan" else "准备请求照片权限", "done": 0, "total": 0}
                groups = None
            else:
                if not self.snapshot or data.get("scan_id") != self.snapshot[0]:
                    raise ValueError("请先扫描并确认分组")
                _, groups, options, preview = self.snapshot
                if not groups:
                    raise ValueError("当前时间范围没有照片")
                self.state = {"status": "running", "action": action, "message": "准备导出", "done": 0, "total": 0,
                              "preview": preview, "scan_id": self.snapshot[0]}
            self.cancel.clear()
            self.worker = threading.Thread(target=self._work, args=(action, options, groups), daemon=False)
            self.worker.start()

    def _work(self, action, options, groups):
        try:
            if action == "authorize":
                permission = self.source.authorize(self.cancel, self.progress)
                with self.lock:
                    self.state.update(status="complete", permission=permission,
                        message="照片权限已授权，可开始读取照片" if permission["authorization"] == "authorized"
                        else "已授权部分照片，本次只能读取所选照片")
            elif action == "scan":
                groups, preview = slideshow.scan(self.source, options, self.cancel, self.progress)
                scan_id = uuid.uuid4().hex
                with self.lock:
                    self.snapshot = (scan_id, groups, options, preview)
                    self.state.update(status="complete", message="分组完成" if groups else "此时间范围没有照片",
                                      scan_id=scan_id, preview=preview)
            else:
                result = slideshow.export(self.context, self.source, groups, options, self.cancel, self.progress)
                with self.lock:
                    self.files[result["filename"]] = self.context.output_dir / result["filename"]
                    self.files[result["report"]] = self.context.output_dir / result["report"]
                    self.state.update(status="complete", message="PPT 已生成", result=result)
        except Cancelled:
            with self.lock:
                self.state.update(status="cancelled", message="任务已取消")
        except Exception as exc:
            logger.exception("任务失败")
            with self.lock:
                self.state.update(status="error", message=str(exc))

    def close(self):
        with self.lock:
            self.closing = True
            self.cancel.set()
            worker = self.worker
        if worker:
            worker.join()  # 编译有超时，PhotoKit 子进程可取消，文件保存完成后退出。


class PageService:
    def __init__(self, context, source=None):
        self.app = Workbench(context, source)
        app = self.app
        assets = context.root / "flows/gui/web"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, data, content_type="application/json; charset=utf-8"):
                if isinstance(data, dict):
                    data = json.dumps(data, ensure_ascii=False).encode("utf-8")
                elif isinstance(data, str):
                    data = data.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def host_valid(self):
                return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

            def authorized(self):
                return self.host_valid() and secrets.compare_digest(self.headers.get("X-Session-Token", ""), app.token)

            def do_GET(self):
                if not self.host_valid():
                    self.reply(403, {"error": "无效的本机访问地址"}); return
                path = urlparse(self.path).path
                if path == "/":
                    html = (assets / "index.html").read_text(encoding="utf-8").replace("SESSION_TOKEN", app.token)
                    self.reply(200, html, "text/html; charset=utf-8")
                elif path in ("/app.js", "/style.css"):
                    content_type = "text/javascript; charset=utf-8" if path.endswith("js") else "text/css; charset=utf-8"
                    self.reply(200, (assets / path[1:]).read_bytes(), content_type)
                elif path == "/api/status" and self.authorized():
                    self.reply(200, app.status())
                elif path == "/api/settings" and self.authorized():
                    self.reply(200, {"defaults": context.config["flows"]["slideshow"]})
                else:
                    self.reply(404, {"error": "未找到资源"})

            def do_POST(self):
                if not self.authorized():
                    self.reply(403, {"error": "会话无效，请重新打开页面"}); return
                origin = self.headers.get("Origin")
                if origin and origin != f"http://127.0.0.1:{self.server.server_port}":
                    self.reply(403, {"error": "不允许跨站请求"}); return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 16384:
                        raise ValueError("请求大小无效")
                    if self.headers.get_content_type() != "application/json":
                        raise ValueError("请使用 JSON 请求")
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise ValueError("请求必须为对象")
                    if self.path in ("/api/scan", "/api/export", "/api/photos/authorize"):
                        app.start(self.path.rsplit("/", 1)[-1], data)
                        self.reply(202, {"ok": True})
                    elif self.path == "/api/photos/settings":
                        if platform.system() != "Darwin":
                            raise ValueError("照片权限设置仅支持 macOS")
                        try:
                            subprocess.run(["/usr/bin/open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Photos"],
                                           check=True, capture_output=True, timeout=10)
                        except (OSError, subprocess.SubprocessError):
                            raise ValueError("无法自动打开系统设置，请手动进入系统设置 → 隐私与安全性 → 照片")
                        self.reply(200, {"ok": True})
                    elif self.path == "/api/cancel":
                        app.cancel.set()
                        self.reply(200, {"ok": True})
                    elif self.path == "/api/download":
                        with app.lock:
                            file = app.files.get(data.get("filename", ""))
                        if file is None or not file.is_file():
                            self.reply(404, {"error": "文件不可用，请重新导出"}); return
                        # 仅允许下载本会话完成的文件，不接受任意路径。
                        self.reply(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")
                    else:
                        self.reply(404, {"error": "未知请求"})
                except (ValueError, KeyError, TypeError, OverflowError) as exc:
                    self.reply(400, {"error": str(exc)})

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        port = context.config["app"]["port"]
        try:
            self.http = Server(("127.0.0.1", port), Handler)
        except OSError:
            if port == 0:
                raise
            logger.warning("配置端口不可用，使用系统分配的端口")
            self.http = Server(("127.0.0.1", 0), Handler)
        self.http.timeout = 5
        self.thread = threading.Thread(target=self.http.serve_forever, name="page-service", daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.http.server_port}"

    def start(self):
        self.thread.start()
        logger.info("页面服务已就绪：%s", self.url)

    def close(self):
        self.app.close()
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
