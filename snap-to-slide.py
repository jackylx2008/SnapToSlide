"""照片幻灯片工作台

用途：
  默认打开桌面启动窗口；启动后在本地网页按时间筛选 Mac 照片并生成 PPT。
配置文件：
  config.yaml 提供默认设置；common.env 提供本机环境覆盖，不进入版本库。
可选参数：
  --headless   仅启动本机页面服务，不弹出启动窗口或自动打开浏览器。
示例：
  python snap-to-slide.py
  python snap-to-slide.py --headless
输出：
  PPT 和处理报告写入配置的 output_dir，日志写入 logs/。
"""
from __future__ import annotations

import argparse
from pathlib import Path

from flows.modules.config_loader import load_config
from flows.modules.context import Context
from logging_config import setup_logger


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--headless", action="store_true", help="仅运行本机页面服务，Ctrl+C 退出")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    config = load_config(root)
    setup_logger(config["app"]["log_level"])
    context = Context(root, config)
    if args.headless:
        from flows.gui.server import PageService
        service = PageService(context)
        service.start()
        print(f"工作台地址：{service.url}\n按 Ctrl+C 取消任务并退出。", flush=True)
        try:
            while service.thread.is_alive():
                service.thread.join(timeout=.5)
        except KeyboardInterrupt:
            pass
        finally:
            service.close()
    else:
        try:
            from flows.gui.launcher import run_launcher
            run_launcher(context)
        except ImportError as exc:
            raise SystemExit("当前 Python 缺少 Tk 支持，请使用带 Tk 的项目环境，或加 --headless 启动。") from exc


if __name__ == "__main__":
    main()
