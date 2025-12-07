from pydantic import BaseModel, Field
from typing import List, Optional
import datetime


class PlanRequest(BaseModel):
    origin: str = Field(..., description="Origin city / airport code")
    start_date: datetime.date = Field(...)
    end_date: datetime.date = Field(...)
    preferences: Optional[List[str]] = Field(default_factory=list)
    budget: float = Field(..., ge=0)
    allow_booking: bool = Field(False)
    payment_token: Optional[str] = Field(None, description="Payment token used when booking is allowed")
