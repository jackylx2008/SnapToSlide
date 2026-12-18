"""项目统一日志入口。"""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(log_level="INFO", entry_name="snap-to-slide"):
    root = logging.getLogger()
    root.setLevel(log_level)
    if getattr(root, "_snap_configured", False):
        return
    directory = Path(__file__).resolve().parent / "logs"
    directory.mkdir(exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    for handler in (logging.StreamHandler(), RotatingFileHandler(
        directory / f"{entry_name}.log", maxBytes=10 * 1024 * 1024,
        backupCount=5, encoding="utf-8",
    )):
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root._snap_configured = True


def get_logger(name):
    return logging.getLogger(name)
