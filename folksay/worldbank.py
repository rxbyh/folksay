"""Market sheets from World Bank Open Data (https://data.worldbank.org).

Figures are fetched on demand from the official API and cached locally. folksay
does not redistribute the data. Only country-level aggregates are used.
"""

from __future__ import annotations

import datetime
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


# Official exchange rate: local currency units for one US dollar, average of the year. From the
# same World Bank source as every other figure, so no other service is contacted. It is a yearly
# average, not today's rate: good enough to place a price against monthly incomes, not to trade.
RATE = "PA.NUS.FCRF"
RATE_MAX_AGE = 3  # years
EURO_AREA = "EMU"
_EURO = "AUT BEL BGR HRV CYP EST FIN FRA DEU GRC IRL ITA LVA LTU LUX MLT NLD PRT SVK SVN ESP AND MCO SMR MNE XKX"
_CFA_WEST = "BEN BFA CIV GNB MLI NER SEN TGO"
_CFA_CENTRAL = "CMR CAF TCD COG GNQ GAB"
_EC_DOLLAR = "ATG DMA GRD KNA LCA VCT"
_USD = "USA ECU SLV PAN PRI TLS FSM MHL PLW"
# ISO 4217 codes, used only to label an amount. A country missing here is shown as "local currency".
CURRENCY: Dict[str, str] = {
    **{c: "EUR" for c in _EURO.split()}, **{c: "XOF" for c in _CFA_WEST.split()}, **{c: "XAF" for c in _CFA_CENTRAL.split()},
    **{c: "XCD" for c in _EC_DOLLAR.split()}, **{c: "USD" for c in _USD.split()},
    "AFG": "AFN", "ALB": "ALL", "DZA": "DZD", "AGO": "AOA", "ARG": "ARS", "ARM": "AMD", "AUS": "AUD", "AZE": "AZN",
    "BHS": "BSD", "BHR": "BHD", "BGD": "BDT", "BRB": "BBD", "BLR": "BYN", "BLZ": "BZD", "BTN": "BTN", "BOL": "BOB",
    "BIH": "BAM", "BWA": "BWP", "BRA": "BRL", "BRN": "BND", "BDI": "BIF", "CPV": "CVE", "KHM": "KHR",
    "CAN": "CAD", "CHL": "CLP", "CHN": "CNY", "COL": "COP", "COM": "KMF", "COD": "CDF", "CRI": "CRC", "CUB": "CUP",
    "CZE": "CZK", "DNK": "DKK", "DJI": "DJF", "DOM": "DOP", "EGY": "EGP", "ERI": "ERN", "SWZ": "SZL", "ETH": "ETB",
    "FJI": "FJD", "GMB": "GMD", "GEO": "GEL", "GHA": "GHS", "GTM": "GTQ", "GIN": "GNF", "GUY": "GYD", "HTI": "HTG",
    "HND": "HNL", "HKG": "HKD", "HUN": "HUF", "ISL": "ISK", "IND": "INR", "IDN": "IDR", "IRN": "IRR", "IRQ": "IQD",
    "ISR": "ILS", "JAM": "JMD", "JPN": "JPY", "JOR": "JOD", "KAZ": "KZT", "KEN": "KES", "KOR": "KRW", "KWT": "KWD",
    "KGZ": "KGS", "LAO": "LAK", "LBN": "LBP", "LSO": "LSL", "LBR": "LRD", "LBY": "LYD", "MAC": "MOP", "MDG": "MGA",
    "MWI": "MWK", "MYS": "MYR", "MDV": "MVR", "MRT": "MRU", "MUS": "MUR", "MEX": "MXN", "MDA": "MDL", "MNG": "MNT",
    "MAR": "MAD", "MOZ": "MZN", "MMR": "MMK", "NAM": "NAD", "NPL": "NPR", "NZL": "NZD", "NIC": "NIO", "NGA": "NGN",
    "MKD": "MKD", "NOR": "NOK", "OMN": "OMR", "PAK": "PKR", "PNG": "PGK", "PRY": "PYG", "PER": "PEN", "PHL": "PHP",
    "POL": "PLN", "QAT": "QAR", "ROU": "RON", "RUS": "RUB", "RWA": "RWF", "WSM": "WST", "STP": "STN", "SAU": "SAR",
    "SRB": "RSD", "SYC": "SCR", "SLE": "SLE", "SGP": "SGD", "SLB": "SBD", "SOM": "SOS", "ZAF": "ZAR", "SSD": "SSP",
    "LKA": "LKR", "SDN": "SDG", "SUR": "SRD", "SWE": "SEK", "CHE": "CHF", "SYR": "SYP", "TJK": "TJS", "TZA": "TZS",
    "THA": "THB", "TON": "TOP", "TTO": "TTD", "TUN": "TND", "TUR": "TRY", "TKM": "TMT", "UGA": "UGX", "UKR": "UAH",
    "ARE": "AED", "GBR": "GBP", "URY": "UYU", "UZB": "UZS", "VUT": "VUV", "VEN": "VES", "VNM": "VND", "YEM": "YER",
    "ZMB": "ZMW", "ZWE": "ZWG", "LIE": "CHF",
}


def exchange_rate(country: dict, fetch: Optional[Fetcher] = None) -> Optional[dict]:
    """{"per_usd", "year", "code"}: local currency for one US dollar, yearly average.
    None when the World Bank has no rate for the country. Raises DataError if it cannot be reached."""
    fetch = fetch or _http_json
    iso3 = country["iso3"]
    cached = cache.get("worldbank", f"rate-{iso3}", max_age_days=30)
    if cached:
        return cached
    code = CURRENCY.get(iso3, "")
    if code == "USD":
        found = {"value": 1.0, "year": ""}
    else:
        # euro countries use the euro-area rate: a country's own series can still be in the money it had before
        found = _latest(RATE, EURO_AREA if code == "EUR" else iso3, fetch)
    if not found or not found["value"] > 0:
        return None
    if found["year"].isdigit() and int(found["year"]) < datetime.date.today().year - RATE_MAX_AGE:
        return None  # the latest figure on file can be decades old; that is not a rate to convert with
    out = {"per_usd": found["value"], "year": found["year"], "code": code}
    cache.put("worldbank", f"rate-{iso3}", out)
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


def _latest_many(codes: List[str], iso3: str, fetch: Fetcher) -> Dict[str, dict]:
    """The latest value of several indicators in one request. Codes with no figure are left out."""
    data = fetch(f"{API}/country/{iso3}/indicator/{';'.join(codes)}?source=2&format=json&mrnev=1&per_page=100")
    if not isinstance(data, list) or len(data) < 2:
        raise DataError("the World Bank API sent an unexpected reply")
    out: Dict[str, dict] = {}
    for row in data[1] or []:
        code = (row.get("indicator") or {}).get("id") if isinstance(row, dict) else None
        if code in codes and code not in out and row.get("value") is not None:
            out[code] = {"value": float(row["value"]), "year": str(row.get("date", ""))}
    return out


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

    # One request for everything. Whatever it does not bring (a figure the country lacks, or the
    # whole reply if the combined request fails) is then asked for on its own, as before.
    try:
        together = _latest_many(list(INDICATORS), iso3, fetch)
    except (DataError, TypeError, ValueError):
        together = {}
    for code, value in together.items():
        figures[INDICATORS[code]] = value
    rest = [item for item in INDICATORS.items() if item[0] not in together]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, value, error in pool.map(one, rest):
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
