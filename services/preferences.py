from pathlib import Path
import json


def _data_path() -> Path:
    return Path(__file__).parent.parent / "data" / "preferences.json"


def load_preferences() -> dict:
    try:
        with open(_data_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
