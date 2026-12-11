"""
actions/maps_actions.py

Google Maps: show a route between a pick-up and a drop-off location, say the
distance and travel time, or find a place.

* The map is always shown in the agent's Chrome window ("maps" tab) using a
  public Google Maps URL — no API key needed for that.
* Distance / duration come from the Google Routes API when
  GOOGLE_MAPS_API_KEY is set (exact and reliable); otherwise they are read
  from the directions panel of the page that is already on screen.
"""

import re
from urllib.parse import urlencode

import requests
from playwright.sync_api import Error as PlaywrightError, Page

from actions.browser_session import get_page, goto
from config import settings
from utils.logger import logger

TAB = "maps"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

# Spoken mode → (Google Maps URL travelmode, Routes API travelMode)
MODES: dict[str, tuple[str, str]] = {
    "driving":   ("driving", "DRIVE"),
    "walking":   ("walking", "WALK"),
    "bicycling": ("bicycling", "BICYCLE"),
    "transit":   ("transit", "TRANSIT"),
    "two_wheeler": ("driving", "TWO_WHEELER"),  # motorbike; the URL has no such mode
}
_MODE_ALIASES = {
    "car": "driving", "drive": "driving", "taxi": "driving", "cab": "driving",
    "walk": "walking", "foot": "walking", "bike": "bicycling", "cycling": "bicycling",
    "bicycle": "bicycling", "bus": "transit", "train": "transit", "public": "transit",
    "motorbike": "two_wheeler", "motorcycle": "two_wheeler", "scooter": "two_wheeler",
}


def _mode(value) -> str:
    key = str(value or "driving").strip().lower().replace(" ", "_").replace("-", "_")
    key = _MODE_ALIASES.get(key, key)
    return key if key in MODES else "driving"


def directions_url(origin: str, destination: str, mode: str = "driving") -> str:
    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "origin": origin, "destination": destination, "travelmode": MODES[mode][0],
    })


def place_url(query: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": query})


# ── Distance: Routes API ──────────────────────────────────────────────────────

def _fmt_km(meters: int) -> str:
    return f"{meters} m" if meters < 1000 else f"{meters / 1000:.1f} km"


def _fmt_duration(seconds: int) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} hr {minutes} min" if minutes else f"{hours} hr"
    return f"{max(minutes, 1)} min"


def route_from_api(origin: str, destination: str, mode: str) -> dict | None:
    """{'distance', 'duration'} from the Routes API, or None without a key."""
    if not settings.GOOGLE_MAPS_API_KEY:
        return None
    body = {
        "origin": {"address": origin},
        "destination": {"address": destination},
        "travelMode": MODES[mode][1],
    }
    if MODES[mode][1] in {"DRIVE", "TWO_WHEELER"}:
        body["routingPreference"] = "TRAFFIC_AWARE"
    response = requests.post(
        ROUTES_URL,
        json=body,
        headers={
            "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY,
            "X-Goog-FieldMask": "routes.distanceMeters,routes.duration",
        },
        timeout=15,
    )
    if response.status_code != 200:
        logger.warning(f"[maps] Routes API {response.status_code}: {response.text[:300]}")
        return None
    routes = response.json().get("routes") or []
    if not routes:
        return {}
    route = routes[0]
    seconds = int(str(route.get("duration", "0s")).rstrip("s") or 0)
    return {"distance": _fmt_km(int(route.get("distanceMeters", 0))), "duration": _fmt_duration(seconds)}


# ── Distance: read from the page ──────────────────────────────────────────────

_DISTANCE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(km|mi|m|ft)\b")
_DURATION = re.compile(r"(\d+\s*(?:d|day|days)\s*)?(\d+\s*(?:hr|hrs|h|hour|hours)\s*)?(\d+\s*min)?")


def parse_trip(text: str) -> dict | None:
    """Pull '12.3 km' and '25 min' out of a directions-panel trip card."""
    distance = _DISTANCE.search(text)
    duration = next(
        (m.group(0).strip() for m in _DURATION.finditer(text) if m.group(0).strip()), None
    )
    if not distance and not duration:
        return None
    return {
        "distance": f"{distance.group(1)} {distance.group(2)}" if distance else "",
        "duration": duration or "",
    }


def route_from_page(page: Page) -> dict | None:
    try:
        # First (recommended) route card; Google has used both markups.
        trip = page.locator('[data-trip-index="0"], [id^="section-directions-trip-0"]').first
        trip.wait_for(state="visible", timeout=15000)
        return parse_trip(trip.inner_text(timeout=5000))
    except PlaywrightError:
        return None


# ── Tool entry point ──────────────────────────────────────────────────────────

def maps_action(args: dict) -> str:
    """
    args:
      action:      directions | place | open
      origin:      pick-up location (address, place name or "my location")
      destination: drop-off location
      mode:        driving | walking | bicycling | transit | two_wheeler
      query:       place to find (action=place)
    """
    action = str(args.get("action") or "directions").lower()
    try:
        page = get_page(TAB)

        if action == "open":
            goto(page, "https://www.google.com/maps")
            return "Opened Google Maps."

        if action in {"place", "find", "search"}:
            query = str(args.get("query") or args.get("destination") or "").strip()
            if not query:
                return "Which place should I find on the map?"
            goto(page, place_url(query))
            return f"Showing “{query}” on Google Maps."

        origin = str(args.get("origin") or "").strip()
        destination = str(args.get("destination") or "").strip()
        if not destination:
            return "Where is the drop-off location?"
        if not origin or origin.lower() in {"here", "my location", "current location"}:
            origin = ""  # Google Maps then uses the browser's location
        mode = _mode(args.get("mode"))

        goto(page, directions_url(origin, destination, mode))

        route = None
        if origin:
            try:
                route = route_from_api(origin, destination, mode)
            except requests.RequestException as exc:
                logger.warning(f"[maps] Routes API failed: {exc}")
        if route is None:
            route = route_from_page(page)

        frm = origin or "your current location"
        label = mode.replace("_", " ")
        if route == {}:
            return f"Google couldn't find a {label} route from {frm} to {destination}. The map is open."
        if not route:
            return (f"The route from {frm} to {destination} is on Google Maps, "
                    "but I couldn't read the distance. Check the Maps tab.")
        parts = [p for p in (route.get("distance"), route.get("duration")) if p]
        return (f"Route from {frm} to {destination} ({label}): "
                + ", about ".join(parts) + ". The map is open in Chrome.")
    except PlaywrightError as exc:
        logger.exception(f"[maps] Action failed: {exc}")
        return f"Google Maps action failed: {exc}"
