from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Context:
    root: Path
    config: dict

    @property
    def output_dir(self) -> Path:
        return self.config["app"]["output_dir"]
