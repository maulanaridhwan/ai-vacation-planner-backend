from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict


class BookingInfo(BaseModel):
    booking_id: str
    booking_type: str
    provider: str
    price: float
    details: Optional[Dict[str, Any]] = None


class PlanResponse(BaseModel):
    destination: str
    itinerary: List[Dict[str, Any]]
    bookings: List[BookingInfo] = Field(default_factory=list)
    booking_simulation: Optional[Dict[str, Any]] = None
