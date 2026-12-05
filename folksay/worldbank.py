"""Market sheets from World Bank Open Data (https://data.worldbank.org).

Figures are fetched on demand from the official API and cached locally. folksay
does not redistribute the data. Only country-level aggregates are used.
"""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional

from . import USER_AGENT, cache

API = "https://api.worldbank.org/v2"
# Format asked for by the World Bank terms of use: "The World Bank: Dataset name".
ATTRIBUTION = "The World Bank: World Development Indicators (data.worldbank.org), CC BY 4.0"

# code -> short key used in the market sheet
INDICATORS: Dict[str, str] = {
    "SP.POP.TOTL": "population",
    "SP.POP.0014.TO.ZS": "age_0_14_pct",
    "SP.POP.1564.TO.ZS": "age_15_64_pct",
    "SP.POP.65UP.TO.ZS": "age_65_up_pct",
    "SP.URB.TOTL.IN.ZS": "urban_pct",
    "NY.GNP.PCAP.CD": "gni_per_person_usd",
    "NY.GNP.PCAP.PP.CD": "gni_per_person_ppp",
    "SI.DST.FRST.20": "income_share_q1",
    "SI.DST.02ND.20": "income_share_q2",
    "SI.DST.03RD.20": "income_share_q3",
    "SI.DST.04TH.20": "income_share_q4",
    "SI.DST.05TH.20": "income_share_q5",
    "IT.NET.USER.ZS": "internet_users_pct",
    "FX.OWN.TOTL.ZS": "account_pct",
    "FX.OWN.TOTL.40.ZS": "account_poorest40_pct",
    "FX.OWN.TOTL.60.ZS": "account_richest60_pct",
}


class DataError(RuntimeError):
    pass


def _http_json(url: str, timeout: float = 20.0):
    if not url.startswith(API + "/"):
        raise DataError("refusing to fetch outside api.worldbank.org")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise DataError(f"could not reach the World Bank API: {exc}") from exc


Fetcher = Callable[[str], object]


def countries(fetch: Optional[Fetcher] = None) -> List[dict]:
    """All real countries (aggregates removed): [{iso3, iso2, name}]."""
    fetch = fetch or _http_json
    cached = cache.get("worldbank", "countries", max_age_days=90)
    if cached:
        return cached
    data = fetch(f"{API}/country?format=json&per_page=400")
    rows = data[1] if isinstance(data, list) and len(data) > 1 and data[1] else []
    out = [
        {"iso3": r["id"], "iso2": r["iso2Code"], "name": r["name"]}
        for r in rows
        if (r.get("region") or {}).get("value") != "Aggregates"
    ]
    if not out:
        raise DataError("the World Bank API returned no countries")
    cache.put("worldbank", "countries", out)
    return out


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def find_country(text: str, fetch: Optional[Fetcher] = None) -> Optional[dict]:
    """Resolve an ISO code or a country name appearing in `text`. None if unsure."""
    listing = countries(fetch)
    raw = text.strip()
    if re.fullmatch(r"[A-Za-z]{2,3}", raw):
        code = raw.upper()
        for c in listing:
            if code in (c["iso2"], c["iso3"]):
                return c
    folded = _fold(text)
    best = None
    for c in listing:
        # "Egypt, Arab Rep." -> "egypt"; "Korea, Rep." stays ambiguous on purpose
        names = {_fold(c["name"])}
        head = _fold(c["name"].split(",")[0])
        if "," in c["name"] and head not in ("korea", "congo"):
            names.add(head)
        for name in names:
            if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", folded):
                if best is None or len(name) > best[0]:
                    best = (len(name), c)
    return best[1] if best else None


def _latest(code: str, iso3: str, fetch: Fetcher) -> Optional[dict]:
    data = fetch(f"{API}/country/{iso3}/indicator/{code}?format=json&mrnev=1")
    if not isinstance(data, list) or len(data) < 2:
        raise DataError("the World Bank API sent an unexpected reply")  # an error page, not "no figure"
    if not data[1]:
        return None
    row = data[1][0]
    if row.get("value") is None:
        return None
    return {"value": float(row["value"]), "year": str(row.get("date", ""))}


def market_sheet(country: dict, fetch: Optional[Fetcher] = None) -> dict:
    """Latest available value of each indicator for one country.

    Returns {"iso3", "iso2", "name", "source", "figures": {key: {value, year}}}.
    Missing indicators are simply absent; callers must cope.
    """
    fetch = fetch or _http_json
    iso3 = country["iso3"]
    cached = cache.get("worldbank", f"sheet-{iso3}", max_age_days=30)
    if cached:
        return cached
    figures: Dict[str, dict] = {}
    errors: List[str] = []
    failed: List[tuple] = []

    def one(item):
        code, name = item
        try:
            return item, _latest(code, iso3, fetch), None
        except DataError as exc:
            return item, None, str(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, value, error in pool.map(one, INDICATORS.items()):
            if error:
                failed.append(item)
            elif value:
                figures[item[1]] = value
    # A figure that failed to arrive is asked for once more, one at a time. Without the
    # income figures the panel loses its income split, and the review would read very differently.
    for item in failed:
        _, value, error = one(item)
        if error:
            errors.append(error)
        elif value:
            figures[item[1]] = value
    if not figures:
        raise DataError(errors[0] if errors else f"no World Bank figures found for {country['name']}")
    sheet = {
        "iso3": iso3,
        "iso2": country.get("iso2", ""),
        "name": country["name"],
        "source": ATTRIBUTION,
        "figures": figures,
        "missing": sorted(set(INDICATORS.values()) - set(figures)),
    }
    if errors:
        sheet["incomplete"] = True  # the review says so; nothing is cached
    if not errors:  # only cache complete fetches
        cache.put("worldbank", f"sheet-{iso3}", sheet)
    return sheet
