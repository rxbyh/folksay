"""Optional local context from OpenStreetMap.

Two things only:
- geocode() turns a place name into a point (Nominatim), so the interface can
  show a map and so the country can be inferred.
- count_businesses() counts how many mapped places of a few broad categories
  lie around that point (Overpass, `out count`). Counts only: no names, no
  addresses, no individual records are requested or stored.

Usage limits are respected: an identifying User-Agent, at most one request per
second, one count query per review (retried with growing waits when the server
says it is busy), and results cached on disk.
Data © OpenStreetMap contributors, ODbL (https://www.openstreetmap.org/copyright).
OpenStreetMap coverage is uneven, so every count is a lower bound.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

from . import USER_AGENT, cache

NOMINATIM = "https://nominatim.openstreetmap.org/search"
# Count server: the public Overpass instances run by dresel.systems, one per continent.
# Their stated policy: "Free to use, no API key", at most 4 parallel queries per address, and
# a User-Agent that identifies the application. Data is refreshed once a night.
# The main instance (overpass-api.de) is not used: it is reserved for the OpenStreetMap
# community and asks applications that only read the data to stay away. See DATA_SOURCES.md.
OVERPASS = "https://ovp.dresel.systems/api{region}/interpreter"
_REGION_CODES = {
    "-na": "US CA MX GL BM PM",
    "-ca": "BZ CR CU SV GT HT DO HN JM NI PA BS AG BB DM GD KN LC VC TT PR KY TC VG VI AW CW SX AI MS BQ GP MQ BL MF",
    "-sa": "AR BO BR CL CO EC GY PY PE SR UY VE GF FK",
    "-oc": "AU NZ FJ PG SB VU WS TO KI TV NR PW FM MH NC PF CK NU TK WF AS GU MP NF",
    "-af": ("DZ AO BJ BW BF BI CM CV CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU "
            "MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW EH RE YT SH"),
    "": ("AL AD AT BY BE BA BG HR CY CZ DK EE FO FI FR GE DE GI GR GG HU IS IE IM IT JE XK LV LI LT LU MT MD MC ME "
         "NL MK NO PL PT RO SM RS SK SI ES SE CH TR UA GB VA AX SJ"),
}
_NO_SERVER = {"RU", "AQ"}  # not covered by any of the regional servers
TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
RADIUS_M = 800
DAILY_LIMIT = 30  # requests this computer may send to the public servers per day; cached answers are free
RETRY_WAIT_S = 3
BUDGET_S = 45

# label -> Overpass tag filter. Broad on purpose.
CATEGORIES: Dict[str, str] = {
    "places to eat or drink": '["amenity"~"^(restaurant|cafe|fast_food|bar|pub|food_court|ice_cream)$"]',
    "food shops": '["shop"~"^(supermarket|convenience|bakery|greengrocer|butcher|deli|grocery)$"]',
    "all shops": '["shop"]',
    "hair and beauty": '["shop"~"^(hairdresser|beauty|cosmetics)$"]',
    "health and pharmacy": '["amenity"~"^(pharmacy|clinic|doctors|dentist|hospital|veterinary)$"]',
    "schools and colleges": '["amenity"~"^(school|kindergarten|college|university)$"]',
    "gyms and sports": '["leisure"~"^(fitness_centre|sports_centre)$"]',
    "places to stay": '["tourism"~"^(hotel|hostel|guest_house|motel)$"]',
    "offices": '["office"]',
}


# short names for "my business is one of these", so the count of similar places can be shown on its own
KINDS: Dict[str, str] = {
    "eat": "places to eat or drink", "food": "food shops", "shop": "all shops", "beauty": "hair and beauty",
    "health": "health and pharmacy", "school": "schools and colleges", "gym": "gyms and sports",
    "stay": "places to stay", "office": "offices",
}


class ZoneError(RuntimeError):
    pass


class ZoneBroken(ZoneError):
    """The server answered, but not with data. Retrying will not help."""


def overpass_region(country_code: str) -> Optional[str]:
    """Suffix of the regional count server for a country, or None when no server covers it."""
    code = (country_code or "").upper()
    if not code or code in _NO_SERVER:
        return None
    for suffix, codes in _REGION_CODES.items():
        if code in codes.split():
            return suffix
    return "-as"


def endpoint(kind: str, country_code: str = "") -> str:
    """URL of a public OpenStreetMap service, or "" when it is turned off.

    The public servers are run by volunteers and their operators may ask an
    application to stop using them. Each one can therefore be replaced or
    switched off without a new release:
    FOLKSAY_NOMINATIM_URL, FOLKSAY_OVERPASS_URL, FOLKSAY_TILE_URL (a URL, or "off").
    """
    default = {"nominatim": NOMINATIM, "overpass": OVERPASS, "tile": TILES}[kind]
    if kind == "overpass":
        region = overpass_region(country_code)
        default = OVERPASS.format(region=region) if region is not None else ""
    value = (os.environ.get(f"FOLKSAY_{kind.upper()}_URL") or "").strip()
    if value.lower() in ("off", "none", "0"):
        return ""
    try:
        parts = urllib.parse.urlsplit(value)
        host = parts.hostname or ""
    except ValueError:
        return default
    ok = (parts.scheme == "https" or (parts.scheme == "http" and host in ("localhost", "127.0.0.1"))) \
        and re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", parts.netloc or "") is not None
    return value if ok else default


_lock = threading.Lock()
_last_call = {"t": 0.0}


def _spend() -> None:
    """Count one request against today's allowance and refuse when it is used up.

    The public OpenStreetMap servers are shared and run by volunteers. A person
    reviewing ideas needs a handful of lookups a day; anything near the limit is
    a script, and scripts should use their own server.
    """
    today = time.strftime("%Y-%m-%d")
    used = (cache.get("osm", "quota") or {}).get(today, 0)
    if used >= DAILY_LIMIT:
        raise ZoneError("This computer has reached today's limit of OpenStreetMap lookups. Try again tomorrow.")
    cache.put("osm", "quota", {today: used + 1})


def _polite_request(req: urllib.request.Request, timeout: float):
    """Serialise calls and keep at least one second between them."""
    with _lock:
        wait = 1.0 - (time.monotonic() - _last_call["t"])
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except ValueError:
                raise ZoneBroken("The OpenStreetMap count server answered with an error page. It is a problem on their side.") from None
        except ZoneError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ZoneError(f"OpenStreetMap service unavailable: {exc}") from exc
        finally:
            _last_call["t"] = time.monotonic()


def geocode(place: str, fetch=None) -> Optional[dict]:
    """{"name", "lat", "lon", "country_code"} for a place name, or None if not found."""
    place = " ".join(place.split())[:200]
    if not place:
        return None
    base = endpoint("nominatim")
    if not base:
        return None
    k = cache.key("geocode", place.casefold())
    hit = cache.get("osm", k, max_age_days=180)
    if hit:
        return hit
    rows = None
    # Ask for towns, suburbs and neighbourhoods first: a plain search can return a street or a
    # housing estate that happens to share the name. Fall back to a plain search if nothing fits.
    for extra in ({"featureType": "settlement"}, {}):
        qs = urllib.parse.urlencode({"q": place, "format": "jsonv2", "limit": 1, "addressdetails": 1, **extra})
        req = urllib.request.Request(f"{base}?{qs}", headers={"User-Agent": USER_AGENT})
        _spend()
        rows = (fetch or _polite_request)(req, 20)
        if rows:
            break
    if not rows:
        return None
    row = rows[0]
    out = {
        # a map name is outside text: keep it short and plain before it goes near a prompt
        "name": re.sub(r"[<>\r\n]+", " ", str(row.get("display_name") or place))[:160],
        "lat": round(float(row["lat"]), 5),
        "lon": round(float(row["lon"]), 5),
        "country_code": ((row.get("address") or {}).get("country_code") or "").upper(),
        "attribution": ATTRIBUTION,
    }
    cache.put("osm", k, out)
    return out


def overpass_query(lat: float, lon: float, radius: int = RADIUS_M) -> str:
    parts = ["[out:json][timeout:25];"]
    for flt in CATEGORIES.values():
        parts.append(f"nwr(around:{int(radius)},{lat:.5f},{lon:.5f}){flt};out count;")
    return "\n".join(parts)


def count_businesses(lat: float, lon: float, radius: int = RADIUS_M, fetch=None, country_code: str = "") -> dict:
    """{"radius_m", "counts": {category: n}, "attribution"}. Counts only."""
    k = cache.key("count", f"{lat:.4f}", f"{lon:.4f}", str(radius), json.dumps(CATEGORIES, sort_keys=True))
    hit = cache.get("osm", k, max_age_days=14)
    if hit:
        return hit
    base = endpoint("overpass", country_code)
    if not base:
        raise ZoneError("Area counts are turned off on this computer, or no free count server covers this country.")
    body = urllib.parse.urlencode({"data": overpass_query(lat, lon, radius)}).encode("utf-8")
    req = urllib.request.Request(base, data=body, headers={"User-Agent": USER_AGENT})
    # The public Overpass server is often at capacity and asks clients to back off and retry.
    # Keep trying, waiting longer each time, until the time budget for this optional step runs out.
    _spend()
    deadline = time.monotonic() + BUDGET_S
    wait, data = max(RETRY_WAIT_S, 1), None
    while True:
        try:
            data = (fetch or _polite_request)(req, max(5.0, min(35.0, deadline - time.monotonic())))
            break
        except ZoneBroken:
            raise
        except ZoneError:
            if time.monotonic() + wait >= deadline:
                raise ZoneError(
                    "OpenStreetMap's count server is busy right now, which happens often. "
                    "Nothing is wrong with your idea or your area: try again in a few minutes."
                ) from None
            time.sleep(wait)
            wait *= 2
    totals = [
        int((el.get("tags") or {}).get("total", 0))
        for el in (data or {}).get("elements", [])
        if el.get("type") == "count"
    ]
    if len(totals) != len(CATEGORIES):
        raise ZoneError("OpenStreetMap returned an unexpected answer.")
    out = {"radius_m": radius, "counts": dict(zip(CATEGORIES, totals)), "attribution": ATTRIBUTION}
    cache.put("osm", k, out)
    return out


def counts_text(zone: dict, counts: dict) -> str:
    # a zero is not shown: an empty map would read as "no competition", and it is more often "not mapped"
    rows = ", ".join(f"{k}: {v}" for k, v in counts["counts"].items() if v)
    if not rows:
        return (f"AREA COUNTS: OpenStreetMap has nothing mapped within {counts['radius_m']} m of the centre of the "
                "owner's area. That says the map is empty there, not that the area is: do not conclude anything about competition from it.")
    return (
        f"AREA COUNTS within {counts['radius_m']} m of the centre of the owner's area, "
        f"from OpenStreetMap. Coverage is uneven, so treat each number as a minimum, and a kind that is "
        f"not listed as not mapped rather than absent: {rows}."
    )
