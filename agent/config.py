from __future__ import annotations
import yaml
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

@dataclass
class Config:
    raw: Dict[str, Any]

    @staticmethod
    def load(path: str | Path) -> "Config":
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config not found: {p}. Copy config.example.yaml to config.yaml.")
        with p.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        return Config(raw=raw)
