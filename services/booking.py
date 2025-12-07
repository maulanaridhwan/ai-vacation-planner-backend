import random
import uuid
from typing import Dict, Any
from datetime import datetime
from pathlib import Path


async def simulate_booking(request: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Simulate hotel and flight booking. Returns booking records and total cost."""
    nights = 1
    try:
        start = datetime.fromisoformat(str(request.start_date))
        end = datetime.fromisoformat(str(request.end_date))
        nights = max(1, (end - start).days)
    except Exception:
        try:
            it = plan.get("itinerary") or []
            if isinstance(it, list) and len(it) > 0:
                # If itinerary contains day entries, use number of days
                nights = max(1, len(it))
        except Exception:
            nights = 1

    # Simulate hotel booking
    # Adjust hotel price by destination popularity / regional factor
    dest = (plan.get("destination") or "").lower()
    dest_factor = 1.0
    if any(x in dest for x in ("tokyo", "paris", "new york", "sydney")):
        dest_factor = 1.6
    elif any(x in dest for x in ("bali", "bangkok", "lisbon", "mexico")):
        dest_factor = 1.0
    elif any(x in dest for x in ("dubai", "singapore")):
        dest_factor = 1.3

    base_min, base_max = 50 * dest_factor, 220 * dest_factor
    hotel_price_per_night = round(random.uniform(base_min, base_max), 2)
    hotel_total = round(hotel_price_per_night * nights, 2)
    hotel_booking = {
        "booking_id": str(uuid.uuid4()),
        "booking_type": "hotel",
        "provider": "MockHotelInc",
        "price": hotel_total,
        "details": {
            "nights": nights,
            "room_type": "Standard",
        },
    }

    # Simulate flight booking
    # Simulate flight price based on approximate distance factor and budget
    origin = getattr(request, "origin", None) or request.get("origin") if isinstance(request, dict) else None
    origin = origin or "Origin"

    flight_base_min, flight_base_max = 120, 800
    if dest and any(x in dest for x in ("bali", "bangkok", "manila", "indonesia", "thailand")):
        flight_base_min, flight_base_max = 100, 500
    if dest and any(x in dest for x in ("tokyo", "sydney", "new york")):
        flight_base_min, flight_base_max = 200, 900

    flight_price = round(random.uniform(flight_base_min, flight_base_max), 2)
    flight_booking = {
        "booking_id": str(uuid.uuid4()),
        "booking_type": "flight",
        "provider": "MockAir",
        "price": flight_price,
        "details": {
            "from": origin,
            "to": plan.get("destination"),
            "cabin": "Economy",
        },
    }

    total_cost = round(hotel_total + flight_price, 2)

    return {"bookings": [hotel_booking, flight_booking], "total_cost": total_cost}
