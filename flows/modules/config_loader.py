"""统一加载本地环境、YAML 和路径。"""
import os
import platform
import re
from pathlib import Path

import yaml


def load_config(root: Path) -> dict:
    env_path = root / "common.env"
    if env_path.exists():
        for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    suffix = {"Darwin": "MACOS", "Windows": "WINDOWS", "Linux": "LINUX"}[platform.system()]
    defaults = {"MACOS": "~/SynologyDrive", "WINDOWS": "D:/CloudStation", "LINUX": "~/CloudStation"}
    cloud = os.environ.get("CLOUDSTATION_ROOT", os.environ.get(f"CLOUDSTATION_ROOT_{suffix}", defaults[suffix]))

    def expand(value):
        if isinstance(value, dict):
            return {k: expand(v) for k, v in value.items()}
        if not isinstance(value, str):
            return value
        def replace(match):
            key, default = match.group(1), match.group(2)
            if key == "CLOUDSTATION_ROOT":
                return cloud
            result = os.environ.get(key, default)
            if result is None:
                raise ValueError(f"缺少环境变量：{key}")
            return result
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}", replace, value)

    config = expand(yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8")))
    for key in ("output_dir", "cloudstation_root"):
        path = Path(config["app"][key]).expanduser()
        config["app"][key] = path if path.is_absolute() else root / path
    config["app"]["port"] = int(config["app"]["port"])
    if not 0 <= config["app"]["port"] <= 65535:
        raise ValueError("端口必须在 0–65535 之间")
    return config
