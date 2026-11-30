"""Save & Load Manager supporting 3 manual slots and 5-minute auto-save."""

from datetime import datetime
import json
import os
from typing import Any, Optional

from src.core.data_loader import get_saves_dir


class SaveManager:
    SLOTS = ("slot_1", "slot_2", "slot_3", "autosave")

    def __init__(self, saves_dir: Optional[str] = None) -> None:
        self.saves_dir = saves_dir or get_saves_dir()
        os.makedirs(self.saves_dir, exist_ok=True)

    def slot_path(self, slot_name: str) -> str:
        safe = "".join(ch for ch in slot_name if ch.isalnum() or ch in ("_", "-"))
        return os.path.join(self.saves_dir, f"{safe}.json")

    def save_game(self, slot_name: str, sim: Any) -> str:
        payload = sim.serialize_state()
        payload["meta"] = {
            "slot": slot_name,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "day": sim.env.day,
            "population": sim.economy.population,
            "gold": int(sim.economy.resources.get("gold", 0)),
        }
        path = self.slot_path(slot_name)
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_path, path)
        return path

    def load_game(self, slot_name: str) -> Optional[dict[str, Any]]:
        path = self.slot_path(slot_name)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def list_slots(self) -> list[dict[str, Any]]:
        result = []
        for s in self.SLOTS:
            path = self.slot_path(s)
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    meta = data.get("meta", {})
                    result.append({"slot": s, "exists": True, **meta})
                except (OSError, json.JSONDecodeError):
                    result.append({"slot": s, "exists": False})
            else:
                result.append({"slot": s, "exists": False})
        return result
