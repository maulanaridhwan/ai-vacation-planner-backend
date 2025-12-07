import json
from pathlib import Path
from typing import Any
import random
import uuid

from langchain_core.tools import Tool


def _data_dir() -> Path:
    return Path(__file__).parent.parent / "data"


def _read_json(path: Path) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.dumps(json.load(f))
    except Exception as e:
        return json.dumps({"error": str(e)})


def calendar_tool(_: str) -> str:
    """Return calendar availability JSON."""
    return _read_json(_data_dir() / "calendar.json")


def preferences_tool(_: str) -> str:
    """Return preferences JSON."""
    return _read_json(_data_dir() / "preferences.json")


def flight_booking_tool(arg: str) -> str:
    """Simulate a flight booking.

    Expects `arg` to be a JSON string containing `from`, `to`, and optionally `date` and `budget`.
    Returns a JSON string with booking_id and price.
    """
    try:
        data = json.loads(arg) if arg else {}
    except Exception:
        data = {}

    base = random.uniform(100, 600)
    # small budget adjustment
    budget = float(data.get("budget") or 0)
    if budget:
        price = round(min(base, budget * 0.6), 2)
    else:
        price = round(base, 2)

    booking = {
        "booking_id": str(uuid.uuid4()),
        "booking_type": "flight",
        "provider": "MockAir",
        "price": price,
        "details": {
            "from": data.get("from"),
            "to": data.get("to"),
            "date": data.get("date"),
        },
    }
    return json.dumps(booking)


def hotel_booking_tool(arg: str) -> str:
    """Simulate a hotel booking.

    Expects `arg` to be a JSON string containing `nights` and optionally `budget`.
    Returns a JSON string with booking_id and price.
    """
    try:
        data = json.loads(arg) if arg else {}
    except Exception:
        data = {}

    nights = int(data.get("nights") or 2)
    base_per_night = random.uniform(50, 220)
    budget = float(data.get("budget") or 0)
    total = round(base_per_night * nights, 2)
    if budget and total > budget:
        # reduce price artificially to fit budget a bit
        total = round(budget * 0.5, 2)

    booking = {
        "booking_id": str(uuid.uuid4()),
        "booking_type": "hotel",
        "provider": "MockHotelInc",
        "price": total,
        "details": {"nights": nights, "room_type": "Standard"},
    }
    return json.dumps(booking)


def get_tools():
    """Return a list of LangChain Tool objects for the agent to use."""
    return [
        Tool(
            name="CalendarTool",
            func=calendar_tool,
            description="Read calendar availability from the system. Returns JSON string of calendar data.",
        ),
        Tool(
            name="PreferencesTool",
            func=preferences_tool,
            description="Read stored user preferences/mappings. Returns JSON string of preferences data.",
        ),
        Tool(
            name="FlightBookingTool",
            func=flight_booking_tool,
            description=(
                "Simulate a flight booking. Input: JSON string with `from`, `to`, `date`, `budget`."
            ),
        ),
        Tool(
            name="HotelBookingTool",
            func=hotel_booking_tool,
            description=(
                "Simulate a hotel booking. Input: JSON string with `nights`, `budget`. Returns booking JSON."
            ),
        ),
    ]
