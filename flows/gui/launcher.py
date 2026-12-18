"""Tk 主线程仅处理控件；服务、浏览器和退出由工作线程管理。"""
import queue
import threading

from flows.gui.server import PageService
from flows.modules.browser import open_page


def run_launcher(context):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("SnapToSlide · 启动器")
    root.geometry("520x260")
    root.minsize(480, 240)
    frame = ttk.Frame(root, padding=28)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="SnapToSlide", font=("Helvetica", 24, "bold")).pack(anchor="w")
    ttk.Label(frame, text="将照片按时间整理成一份演示文稿").pack(anchor="w", pady=(8, 18))
    status = tk.StringVar(value="点击启动，打开照片工作台")
    ttk.Label(frame, textvariable=status, wraplength=450).pack(anchor="w")
    url = tk.StringVar()
    ttk.Entry(frame, textvariable=url, state="readonly").pack(fill="x", pady=12)
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x")
    messages = queue.Queue()
    service = None
    busy = False
    closing = False

    def start():
        nonlocal busy
        if busy or closing:
            return
        busy = True
        start_button.configure(state="disabled")
        status.set("正在启动工作台…")
        def work():
            nonlocal service
            try:
                if service is None:
                    service = PageService(context)
                    service.start()
                messages.put(("url", service.url))
                open_page(service.url, context.root)
                messages.put(("ready", "服务已运行；关闭网页后可点击启动重新打开"))
            except Exception as exc:
                messages.put(("error", str(exc)))
        threading.Thread(target=work, daemon=False).start()

    def close():
        nonlocal closing
        if closing:
            return
        closing = True
        start_button.configure(state="disabled")
        exit_button.configure(state="disabled")
        status.set("正在取消任务并清理临时文件，请稍候…")

    def pump():
        nonlocal busy, closing
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind == "url":
                    url.set(value)
                elif kind == "closed":
                    root.destroy()
                    return
                elif kind == "stop_error":
                    busy = False
                    closing = False
                    status.set(f"退出失败，请重试：{value}")
                    start_button.configure(state="normal")
                    exit_button.configure(state="normal")
                else:
                    busy = False
                    if not closing:
                        status.set(value)
                        start_button.configure(state="normal")
        except queue.Empty:
            pass
        if closing and not busy:
            busy = True
            def stop():
                try:
                    if service:
                        service.close()
                    messages.put(("closed", ""))
                except Exception as exc:
                    messages.put(("stop_error", str(exc)))
            threading.Thread(target=stop, daemon=False).start()
        root.after(100, pump)

    start_button = ttk.Button(buttons, text="启动 / 打开页面", command=start)
    start_button.pack(side="left")
    exit_button = ttk.Button(buttons, text="退出", command=close)
    exit_button.pack(side="right")
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, pump)
    root.mainloop()
    # 避免 StringVar 被随后工作线程的循环 GC 回收并在后台调用 Tcl。
    del status, url
