"""Data loader resolving paths cleanly across desktop Linux/Windows/macOS and Android."""

import json
import os
from typing import Any


def get_base_dir() -> str:
    """Resolve the root directory of Kingdom Wars."""
    if "ANDROID_ARGUMENT" in os.environ:
        return os.getcwd()
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_asset_path(*parts: str) -> str:
    return os.path.join(get_base_dir(), "assets", *parts)


def get_data_path(*parts: str) -> str:
    return os.path.join(get_base_dir(), "data", *parts)


def get_saves_dir() -> str:
    if "ANDROID_PRIVATE" in os.environ:
        path = os.path.join(os.environ["ANDROID_PRIVATE"], "saves")
    else:
        path = os.path.join(get_base_dir(), "saves")
    os.makedirs(path, exist_ok=True)
    return path


class GameData:
    """Cached JSON configuration repository."""

    def __init__(self) -> None:
        self.buildings: dict[str, dict[str, Any]] = self._load_json("buildings.json")
        self.units: dict[str, dict[str, Any]] = self._load_json("units.json")
        self.research: dict[str, dict[str, Any]] = self._load_json("research.json")
        self.events: dict[str, Any] = self._load_json("events.json")

    @staticmethod
    def _load_json(filename: str) -> dict[str, Any]:
        path = get_data_path(filename)
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
