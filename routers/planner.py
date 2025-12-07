from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError
from pathlib import Path
import os
from typing import Optional, List
import datetime

from schemas.requests import PlanRequest
from schemas.responses import PlanResponse, BookingInfo

from services import calendar as calendar_service
from services import preferences as preferences_service
from services import booking as booking_service
from ai.agent import Agent
from utils.payment import validate_payment
import re

router = APIRouter()


@router.post("/plan-vacation", response_model=PlanResponse)
async def plan_vacation(payload: dict):
    try:
        # Load data
        calendar = calendar_service.load_calendar()
        prefs = preferences_service.load_preferences()

        # Map frontend payload shape to server fields
        origin = payload.get("origin") or "New York"
        start_date_str = payload.get("startDate") or payload.get("start_date")
        end_date_str = payload.get("endDate") or payload.get("end_date")

        # Parse dates
        try:
            start_date = datetime.datetime.fromisoformat(start_date_str).date() if start_date_str else datetime.date.today()
            end_date = datetime.datetime.fromisoformat(end_date_str).date() if end_date_str else datetime.date.today() + datetime.timedelta(days=3)
        except ValueError:
            start_date = datetime.date.today()
            end_date = datetime.date.today() + datetime.timedelta(days=3)

        prefs_payload = payload.get("preferences")
        if isinstance(prefs_payload, dict):
            preferences = [k for k, v in prefs_payload.items() if v]
        elif isinstance(prefs_payload, list):
            preferences = prefs_payload
        else:
            preferences = []

        budget = payload.get("budget") or 1000.0
        allow_booking = payload.get("allowBookingSimulation") or payload.get("allow_booking") or False
        payment_token = payload.get("paymentToken") or payload.get("payment_token")

        # Validate minimal required fields using Pydantic model
        plan_request = PlanRequest(
            origin=origin,
            start_date=start_date,
            end_date=end_date,
            preferences=preferences,
            budget=budget,
            allow_booking=allow_booking,
            payment_token=payment_token,
        )

        agent = Agent()
        reasoning_input = {
            "origin": plan_request.origin,
            "start_date": str(plan_request.start_date),
            "end_date": str(plan_request.end_date),
            "preferences": plan_request.preferences,
            "budget": plan_request.budget,
            "calendar": calendar,
            "preferences_db": prefs,
        }

        # Call AI agent (placeholder)
        plan_result = agent.run(reasoning_input)

        destination = plan_result.get("destination")
        itinerary = plan_result.get("itinerary", [])

        bookings: List[BookingInfo] = plan_result.get("bookings", []) or []

        # If agent returned an empty itinerary, use the agent fallback planner to ensure the response always contains a reasonable itinerary.
        if not itinerary:
            try:
                fallback = agent._run_fallback(reasoning_input)
                itinerary = fallback.get("itinerary", [])
                if not destination:
                    destination = fallback.get("destination")
                
            except Exception:
                pass

        # If booking simulation is requested, validate payment then simulate and merge results
        if plan_request.allow_booking:
            if not validate_payment(plan_request.payment_token):
                raise HTTPException(status_code=402, detail="Payment token invalid or missing")

            booking_result = await booking_service.simulate_booking(plan_request, plan_result)
            sim_bookings = booking_result.get("bookings", [])
            sim_cost = float(booking_result.get("total_cost", 0.0) or 0.0)
            # merge bookings
            bookings = (bookings or []) + (sim_bookings or [])

        # Convert agent result into frontend-expected shape
        ui_itinerary = []
        for item in itinerary:
            day = item.get("day") if isinstance(item, dict) else None
            activities = []
            title = None
            description = None
            if isinstance(item, dict):
                acts = item.get("activities") or []
                for a in acts:
                    if isinstance(a, dict):
                        name = a.get("name") or a.get("activity") or str(a)
                        cost = a.get("cost")
                        if cost is not None:
                            activities.append(f"{name} — ${float(cost):.2f}")
                        else:
                            activities.append(f"{name}")
                    else:
                        activities.append(str(a))
                if acts:
                    first = acts[0]
                    title = first.get("name") if isinstance(first, dict) else str(first)
                    description = ", ".join([ (a.get("name") if isinstance(a, dict) else str(a)) for a in acts ])
            else:
                # simple string entry
                activities = [str(item)]
                title = str(item)
                description = str(item)

            ui_itinerary.append({
                "day": int(day) if day is not None else (len(ui_itinerary) + 1),
                "title": title or f"Day {len(ui_itinerary) + 1}",
                "description": description or "",
                "activities": activities,
            })

        booking_simulation = {}
        # try to map bookings into hotel/flight objects
        for b in bookings or []:
            btype = (b.get("booking_type") or "").lower()
            if "hotel" in btype or "accommodation" in btype:
                booking_simulation.setdefault("hotel", {
                    "name": b.get("provider") or "Hotel",
                    "price": b.get("price"),
                    "nights": None,
                })
                
                details = b.get("details") or {}
                if isinstance(details, dict):
                    if details.get("nights"):
                        booking_simulation["hotel"]["nights"] = details.get("nights")
            elif "flight" in btype or "air" in btype:
                booking_simulation.setdefault("flight", {
                    "airline": b.get("provider") or "Airline",
                    "price": b.get("price"),
                    "route": None,
                })
                details = b.get("details") or {}
                if isinstance(details, dict):
                    frm = details.get("from") or details.get("origin")
                    to = details.get("to") or details.get("destination")
                    if frm or to:
                        booking_simulation["flight"]["route"] = f"{frm or ''} → {to or ''}".strip()

        response = {
            "destination": destination,
            "itinerary": ui_itinerary,
            "booking_simulation": booking_simulation or None,
        }

        return response

    except ValidationError as ve:
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
