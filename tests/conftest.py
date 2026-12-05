"""Offline fixtures. Testland is fictional: no figure here describes a real country."""

import json
import re

import pytest

from folksay import worldbank, zone

FIGURES = {
    "SP.POP.TOTL": (50_000_000, "2024"),
    "SP.POP.0014.TO.ZS": (25, "2024"),
    "SP.POP.1564.TO.ZS": (65, "2024"),
    "SP.POP.65UP.TO.ZS": (10, "2024"),
    "SP.URB.TOTL.IN.ZS": (80, "2024"),
    "NY.GNP.PCAP.CD": (12_000, "2024"),
    "NY.GNP.PCAP.PP.CD": (24_000, "2024"),
    "SI.DST.FRST.20": (5, "2022"),
    "SI.DST.02ND.20": (10, "2022"),
    "SI.DST.03RD.20": (15, "2022"),
    "SI.DST.04TH.20": (20, "2022"),
    "SI.DST.05TH.20": (50, "2022"),
    "IT.NET.USER.ZS": (78, "2023"),
    "FX.OWN.TOTL.ZS": (50, "2021"),
    "FX.OWN.TOTL.40.ZS": (35, "2021"),
    "FX.OWN.TOTL.60.ZS": (60, "2021"),
    "PA.NUS.FCRF": (20, "2025"),  # 20 units of Testland money for one US dollar
}
COUNTRIES = [
    {"id": "TST", "iso2Code": "TL", "name": "Testland", "region": {"value": "Nowhere"}},
    {"id": "EGY", "iso2Code": "EG", "name": "Egypt, Arab Rep.", "region": {"value": "Nowhere"}},
    {"id": "WLD", "iso2Code": "1W", "name": "World", "region": {"value": "Aggregates"}},
]
TESTLAND = {"iso3": "TST", "iso2": "TL", "name": "Testland"}


def fake_worldbank(url, timeout=20.0, missing=()):
    if "/indicator/" not in url:
        return [{"page": 1}, COUNTRIES]
    code = re.search(r"/indicator/([^?]+)", url).group(1)
    if ";" in code:  # several at once: one row for each figure that exists
        rows = [{"indicator": {"id": c}, "date": FIGURES[c][1], "value": FIGURES[c][0]}
                for c in code.split(";") if c in FIGURES and c not in missing]
        return [{"page": 1}, rows or None]
    if code in missing or code not in FIGURES:
        return [{"page": 1}, None]
    value, year = FIGURES[code]
    if code == "PA.NUS.FCRF":
        year = str(__import__("datetime").date.today().year - 1)
    return [{"page": 1}, [{"indicator": {"id": code}, "date": year, "value": value}]]


def fake_osm(req, timeout):
    if "nominatim" in req.full_url:
        return [{"display_name": "Old Town, Testville, Testland", "lat": "10.123456", "lon": "20.654321",
                 "address": {"country_code": "tl"}}]
    n = len(zone.CATEGORIES)
    return {"elements": [{"type": "count", "id": 0, "tags": {"total": str(i * 3)}} for i in range(n)]}


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLKSAY_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FOLKSAY_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(zone, "BUDGET_S", 0)  # no waiting on retries unless a test asks for it
    for var in ("FOLKSAY_BACKEND", "FOLKSAY_MODEL", "FOLKSAY_BASE_URL", "FOLKSAY_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(worldbank, "_http_json", fake_worldbank)
    monkeypatch.setattr(zone, "_polite_request", fake_osm)


class ScriptedBackend:
    """Returns the Demo answers but records every prompt it was given."""

    name, model = "scripted", "test"

    def __init__(self, overrides=None):
        from folksay.llm import Demo

        self.demo, self.seen, self.overrides = Demo(), [], overrides or {}

    def complete(self, system, prompt, tag=""):
        self.seen.append((tag, system, prompt))
        if tag in self.overrides:
            out = self.overrides[tag]
            return (out if isinstance(out, str) else json.dumps(out)), {"input_tokens": 10, "output_tokens": 5}
        return self.demo.complete(system, prompt, tag)


@pytest.fixture
def backend():
    return ScriptedBackend()
