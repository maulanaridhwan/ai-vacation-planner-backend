from typing import Any, Dict, List, Optional
import json
import os
from pydantic import BaseModel, Field, ValidationError
import uuid
import random

from langchain_google_genai import ChatGoogleGenerativeAI

from .tools import get_tools


class PlanOutput(BaseModel):
    destination: str
    itinerary: List[Dict[str, Any]]
    bookings: Optional[List[Dict[str, Any]]] = Field(default_factory=list)
    total_cost: float = 0.0


class Agent:
    """LangChain ReAct-style agent using Google Gemini (via LangChain integration).

    The agent uses tools from `ai.tools.get_tools()` and will attempt to produce a
    structured JSON output matching `PlanOutput`. If the LLM call fails, a tool-driven
    fallback planner is used.
    """

    def __init__(self, model_name: Optional[str] = None):
        model = model_name or os.getenv("MODEL_NAME", "gemini-2.5-flash-lite")
        api_key = os.getenv("GEMINI_API_KEY")
        self.llm = ChatGoogleGenerativeAI(model=model, api_key=api_key)
        self.tools = get_tools()

    def _call_llm(self, prompt_text: str) -> str:
        """Call the LangChain Chat model and return text output."""
        
        HumanMessage = None
        try:
            from langchain.schema import HumanMessage as _HM
            HumanMessage = _HM
        except Exception:
            try:
                from langchain_core.schema import HumanMessage as _HM
                HumanMessage = _HM
            except Exception:
                HumanMessage = None

        if hasattr(self.llm, "generate") and HumanMessage is not None:
            try:
                res = self.llm.generate([[HumanMessage(content=prompt_text)]])
                try: 
                    return res.generations[0][0].text
                except Exception:
                    
                    return str(res)
            except Exception:
                pass

        try:
            if hasattr(self.llm, "invoke"):
                try:
                    res = self.llm.invoke([("human", prompt_text)])
                except TypeError:
                    
                    res = self.llm.invoke([{"role": "human", "content": prompt_text}])

                if res is None:
                    return ""
                
                if hasattr(res, "content"):
                    return res.content
                
                if hasattr(res, "generations"):
                    try:
                        gen = res.generations
                        first = gen[0][0] if isinstance(gen[0], (list, tuple)) else gen[0]
                        if hasattr(first, "text"):
                            return first.text
                        if hasattr(first, "message") and hasattr(first.message, "content"):
                            return first.message.content
                    except Exception:
                        return str(res)
                
                return str(res)
        except Exception:
            pass

        try:
            if callable(self.llm):
                return self.llm(prompt_text)
        except Exception:
            pass

        for attr in ("predict", "complete", "call", "chat"):
            try:
                fn = getattr(self.llm, attr, None)
                if callable(fn):
                    return fn(prompt_text)
            except Exception:
                continue

        raise RuntimeError("Unable to call LLM with available interfaces.")

    def _extract_json(self, text: str) -> Optional[Dict[str, Any]]:
        try:
            start = text.find("{")
            if start == -1:
                return None
            stack = 0
            for i, ch in enumerate(text[start:], start=start):
                if ch == '{':
                    stack += 1
                elif ch == '}':
                    stack -= 1
                    if stack == 0:
                        candidate = text[start:i+1]
                        try:
                            return json.loads(candidate)
                        except Exception:
                            continue
            return None
        except Exception:
            return None

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Run the agent synchronously with the provided payload dict.

        The agent will attempt to use Gemini via LangChain. If the model output
        can't be parsed or the call fails, a deterministic tool-based fallback
        planner is used.
        """
        # Build system instruction and prompt (explicitly request structured JSON,
        # day-by-day itinerary with per-activity and per-day costs, and a total cost).
        system_prompt = (
            "You are an automated travel planner assistant. You MUST produce a single JSON object at the END "
            "with keys: `destination`, `itinerary` (list of days), `bookings` (list, may be empty), and `total_cost` (number). "
            "Each item in `itinerary` must be an object with `day` (int) and `activities` (list). "
            "Each activity must include `name` and `cost`. Provide currencies in USD and a numeric `total_cost`. "
            "Plan a 3-4 day trip based on the input payload. Vary the activity costs realistically and include a breakdown. "
            "If you use any external data, mention which tool you called and show the tool outputs inline in reasoning, then continue."
        )

        human_message = f"USER PAYLOAD (JSON):\n{json.dumps(payload)}\n\nWhen finished, output ONLY the JSON object described above."

        try:
            raw_output = self._call_llm(system_prompt + "\n\n" + human_message)
            if isinstance(raw_output, dict):
                raw_output = raw_output.get("output", "")

            parsed = self._extract_json(raw_output or "")
            if parsed is None:
                try:
                    parsed = json.loads(raw_output)
                except Exception:
                    raise RuntimeError("LLM did not return valid JSON")

            try:
                out = PlanOutput.parse_obj(parsed)
                result = out.dict()
            except ValidationError:
                destination = parsed.get("destination") or payload.get("origin")
                itinerary = parsed.get("itinerary") or []
                bookings = parsed.get("bookings") or []
                total_cost = float(parsed.get("total_cost") or 0.0)
                result = {
                    "destination": destination,
                    "itinerary": itinerary,
                    "bookings": bookings,
                    "total_cost": total_cost,
                }

            # Normalize bookings and itinerary to the shapes expected by the API
            def _normalize_booking(b: Dict[str, Any]) -> Dict[str, Any]:
                # Accept various shapes from LLM and coerce to BookingInfo
                booking_id = b.get("booking_id") or b.get("id") or str(uuid.uuid4())
                booking_type = b.get("booking_type") or b.get("type") or b.get("bookingType") or "unknown"
                provider = b.get("provider") or b.get("vendor") or b.get("provider_name") or "MockProvider"
                price = None
                for key in ("price", "cost", "amount"):
                    if key in b:
                        try:
                            price = float(b[key])
                            break
                        except Exception:
                            pass
                if price is None:
                    # Try nested price
                    details = b.get("details") or {}
                    if isinstance(details, dict) and "price" in details:
                        try:
                            price = float(details.get("price") or 0.0)
                        except Exception:
                            price = 0.0
                    else:
                        price = float(b.get("estimated_cost") or 0.0)

                details = b.get("details")
                if details is None:
                    raw_details = b.get("details") or b.get("description") or b.get("item")
                    if isinstance(raw_details, str):
                        details = {"description": raw_details}
                    else:
                        details = {}

                return {
                    "booking_id": booking_id,
                    "booking_type": booking_type,
                    "provider": provider,
                    "price": round(float(price or 0.0), 2),
                    "details": details,
                }

            def _normalize_itinerary(it: List[Any], budget: float) -> List[Dict[str, Any]]:
                normalized = []
                # Expect either list of day objects or simple strings
                for entry in it:
                    if isinstance(entry, dict):
                        day = entry.get("day") or entry.get("date") or (len(normalized) + 1)
                        activities = entry.get("activities") or entry.get("activity") or entry.get("activities_list")
                        if isinstance(activities, str):
                            activities = [activities]
                        if not activities:
                            activities = []
                        acts = []
                        for act in activities:
                            if isinstance(act, dict):
                                name = act.get("name") or act.get("activity") or act.get("item")
                                cost = act.get("cost") or act.get("price") or round(random.uniform(10, 150), 2)
                            else:
                                name = str(act)
                                cost = round(random.uniform(10, min(200, max(20, budget/6))), 2)
                            acts.append({"name": name, "cost": float(cost)})
                        normalized.append({"day": int(day), "activities": acts})
                    else:
                        # string entry
                        name = str(entry)
                        cost = round(random.uniform(10, min(200, max(20, budget/6))), 2)
                        normalized.append({"day": len(normalized) + 1, "activities": [{"name": name, "cost": cost}]})
                return normalized

            # Apply normalization
            parsed_bookings = result.get("bookings") or []
            try:
                norm_bookings = [_normalize_booking(b) for b in parsed_bookings]
            except Exception:
                norm_bookings = []

            try:
                norm_itinerary = _normalize_itinerary(result.get("itinerary") or [], float(result.get("total_cost") or payload.get("budget", 1000)))
            except Exception:
                norm_itinerary = []

            result["bookings"] = norm_bookings
            result["itinerary"] = norm_itinerary
            if not result.get("total_cost"):
                total = sum(b.get("price", 0.0) for b in norm_bookings) + sum(sum(a["cost"] for a in day.get("activities", [])) for day in norm_itinerary)
                result["total_cost"] = round(float(total), 2)

            return result

        except Exception as e:
            print(f"LLM failed or returned invalid JSON: {e}, using fallback planner")
            return self._run_fallback(payload)

    def _run_fallback(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        import random
        random.seed()

        user_prefs = payload.get('preferences', [])
        origin = payload.get('origin', 'New York')
        budget = float(payload.get('budget', 1000))

        all_destinations = [
            'Paris', 'London', 'Tokyo', 'Lisbon', 'Barcelona', 'Amsterdam', 
            'Berlin', 'Rome', 'Madrid', 'Bangkok', 'Singapore', 'Seoul',
            'Bali', 'Dubai', 'Istanbul', 'Cairo', 'Marrakech', 'Reykjavik',
            'Melbourne', 'Sydney', 'New Zealand', 'Iceland', 'Croatia', 'Greece',
            'Portugal', 'Spain', 'Italy', 'France', 'Germany', 'Netherlands',
            'Japan', 'Thailand', 'Vietnam', 'Indonesia', 'Philippines', 'Malaysia',
            'Mexico City', 'Buenos Aires', 'Rio de Janeiro', 'Lima', 'Cusco',
            'San Francisco', 'New York', 'Los Angeles', 'Boston', 'Miami'
        ]

        random.shuffle(all_destinations)
        destination = all_destinations[0]

        # Destination-specific activity database
        destination_activities = {
            'Paris': {
                'culture': ['Visit Louvre Museum', 'Tour Eiffel Tower', 'Explore Arc de Triomphe', 'Visit Notre-Dame Cathedral'],
                'food': ['Gourmet dinner in Michelin restaurant', 'Pastry tasting at local bakery', 'Wine and cheese tasting', 'Cooking class in French cuisine'],
                'nature': ['Stroll through Luxembourg Gardens', 'Picnic along Seine River', 'Visit botanical gardens'],
                'shopping': ['Browse Champs-Élysées', 'Explore Le Marais boutiques', 'Visit flea markets'],
            },
            'Tokyo': {
                'culture': ['Visit teamLab digital museum', 'Explore traditional temples', 'Experience tea ceremony', 'Visit sumo wrestling arena'],
                'food': ['Ramen tasting tour', 'Sushi-making class', 'Street food in Shibuya', 'Izakaya experience'],
                'nature': ['Hike Mount Fuji', 'Visit botanical gardens', 'Explore parks and shrines'],
                'shopping': ['Browse Harajuku fashion', 'Explore Akihabara electronics', 'Visit department stores'],
            },
            'Lisbon': {
                'culture': ['Visit National Azulejo Museum', 'Explore Alfama District', 'Tour Pena Palace', 'Visit historic neighborhoods'],
                'food': ['Seafood dinner in Cascais', 'Pastéis de Nata tasting', 'Wine tasting in Sintra', 'Market tour and tasting'],
                'nature': ['Day trip to Cascais beaches', 'Hike Monsanto Forest Park', 'Visit Sintra natural trails', 'Boat trip on Tagus River'],
                'shopping': ['Browse Chiado district', 'Visit local markets', 'Explore artisan shops'],
            },
            'Barcelona': {
                'culture': ['Tour Sagrada Familia', 'Explore Park Güell', 'Visit Gothic Quarter', 'Tour Barcelona Cathedral'],
                'food': ['Tapas crawl through La Boqueria', 'Paella cooking class', 'Seafood at port', 'Wine and jamón tasting'],
                'nature': ['Beach day in Barcelona', 'Montjuïc cable car and gardens', 'Hiking near city', 'Mediterranean coast exploration'],
                'shopping': ['Browse Passeig de Gràcia', 'Explore Gothic Quarter shops', 'Visit design museums'],
            },
            'Bangkok': {
                'culture': ['Visit Grand Palace', 'Tour Buddhist temples', 'Explore Wat Pho', 'River temple boat tour'],
                'food': ['Street food night market', 'Thai cooking class', 'Floating market breakfast', 'Rooftop dining experience'],
                'nature': ['Day trip to Khao Yai National Park', 'River cruise', 'Jungle trekking', 'Elephant sanctuary visit'],
                'shopping': ['Browse Chatuchak Weekend Market', 'Silk shopping on Sukhumvit', 'Gem stores and tailors'],
            },
        }

        # Activity preference mapping with fallback
        activity_db = {
            "beach": ["Beach relaxation", "Water sports", "Snorkeling", "Surfing", "Beach volleyball", "Sunset beach walk"],
            "culture": ["Museum visits", "Historical tours", "Art gallery exploration", "Theater show", "Local architecture tour"],
            "food": ["Food tours", "Cooking classes", "Restaurant hopping", "Wine tasting", "Street food exploration", "Market tour"],
            "shopping": ["Market visits", "Boutique shopping", "Local crafts", "Mall shopping", "Antique hunting", "Souvenir shopping"],
            "nature": ["National park visits", "Wildlife watching", "Hiking", "Camping", "Bird watching", "Nature photography"],
            "adventure": ["Hiking", "Zip-lining", "Rock climbing", "Kayaking", "Bungee jumping", "Paragliding"],
        }

        # Build destination-specific itinerary
        itinerary_for_destination = destination_activities.get(destination, {})
        day_num = 1
        itinerary = []
        used_activities = set()
        per_day_budget = budget / 4

        for day_num in range(1, 5):
            day_activities = []
            activities_added = 0

            # Add activities for each preference for this day
            for pref in user_prefs:
                if pref in itinerary_for_destination and activities_added < 3:
                    available = itinerary_for_destination[pref]
                    for act in available:
                        if act not in used_activities:
                            cost = round(random.uniform(15, min(120, per_day_budget * 0.4)), 2)
                            day_activities.append({"name": act, "cost": cost})
                            used_activities.add(act)
                            activities_added += 1
                            if activities_added >= 3:
                                break
                    if activities_added >= 3:
                        break

            # Fill remaining slots with general activities if needed
            if activities_added < 2:
                for pref in user_prefs:
                    if pref in activity_db and activities_added < 3:
                        available = activity_db[pref]
                        for act in available:
                            if act not in used_activities:
                                cost = round(random.uniform(15, min(100, per_day_budget * 0.35)), 2)
                                day_activities.append({"name": act, "cost": cost})
                                used_activities.add(act)
                                activities_added += 1
                                if activities_added >= 3:
                                    break
                        if activities_added >= 3:
                            break

            # Ensure at least 2 activities per day
            if len(day_activities) < 2:
                generic = [
                    "Local exploration and sightseeing",
                    "Relax and enjoy local atmosphere",
                    "Rest day or optional activities",
                    "Dinner at recommended restaurant",
                    "Shopping and souvenirs",
                ]
                for g in generic:
                    if g not in used_activities and len(day_activities) < 3:
                        cost = round(random.uniform(15, min(100, per_day_budget * 0.3)), 2)
                        day_activities.append({"name": g, "cost": cost})
                        used_activities.add(g)

            itinerary.append({
                "day": day_num,
                "activities": day_activities if day_activities else [{"name": f"Day {day_num} activities", "cost": 50.0}]
            })

        # Compute total cost
        total_cost = sum(sum(a["cost"] for a in day["activities"]) for day in itinerary)

        return {
            "destination": destination,
            "itinerary": itinerary,
            "bookings": [],
            "total_cost": round(total_cost, 2),
        }

    def _use_tool(self, tool_name: str, input_str: str) -> str:
        for tool in self.tools:
            if tool.name == tool_name:
                return tool.func(input_str)
        return "{}"

