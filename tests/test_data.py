import json

import pytest

from folksay import i18n, panel, report, review as rv, worldbank
from conftest import ScriptedBackend, fake_worldbank
from conftest import TESTLAND


def test_countries_drop_aggregates():
    names = [c["name"] for c in worldbank.countries()]
    assert "Testland" in names and "World" not in names


@pytest.mark.parametrize("text,iso3", [
    ("Lunches for offices in Testland, 6 dollars", "TST"),
    ("tl", "TST"), ("TST", "TST"), ("a café in egypt", "EGY"),
    ("a shop for testlanders", None), ("lunch delivery", None),
])
def test_find_country(text, iso3):
    found = worldbank.find_country(text)
    assert (found["iso3"] if found else None) == iso3


def test_panel_weights_and_incomes():
    people = panel.build_panel(worldbank.market_sheet(TESTLAND))
    assert 8 <= len(people) <= 12
    assert abs(sum(p["weight"] for p in people) - 1) < 0.01
    assert people[0]["weight"] >= people[-1]["weight"]
    top = next(p for p in people if p["key"] == "urban-working-low")
    # 65/75 working age * 80% urban * 40% of people
    assert top["weight"] == pytest.approx(0.8667 * 0.8 * 0.4, abs=0.01)
    # bottom 40% hold 15% of income: 12000 * 0.15 / 0.40 / 12
    assert top["monthly_income_usd"] == 375
    assert top["account_pct"] == 35
    rich = next(p for p in people if p["key"] == "urban-working-high")
    assert rich["monthly_income_usd"] == 2500 and rich["account_pct"] == 60
    assert len({p["id"] for p in people}) == len(people)


def test_panel_survives_missing_figures(monkeypatch):
    missing = {"SI.DST.FRST.20", "SP.URB.TOTL.IN.ZS", "FX.OWN.TOTL.40.ZS", "FX.OWN.TOTL.60.ZS"}
    monkeypatch.setattr(worldbank, "_http_json", lambda url, timeout=20.0: fake_worldbank(url, missing=missing))
    people = panel.build_panel(worldbank.market_sheet(TESTLAND))
    assert len(people) == 2 and all("average income" in p["label"] for p in people)
    assert abs(sum(p["weight"] for p in people) - 1) < 0.01
    assert "PEOPLE TYPES" in panel.panel_text(worldbank.market_sheet(TESTLAND), people)


def test_no_figures_is_an_error(monkeypatch):
    monkeypatch.setattr(worldbank, "_http_json", lambda url, timeout=20.0: [{"page": 1}, None])
    with pytest.raises(worldbank.DataError):
        worldbank.market_sheet(TESTLAND)


def test_review_asks_for_country(backend):
    with pytest.raises(rv.NeedInfo) as need:
        rv.review("Healthy lunches for offices", backend=backend)
    assert need.value.field == "country" and backend.seen == []
    with pytest.raises(rv.NeedInfo):
        rv.review("Healthy lunches", countries=["Atlantis"], backend=backend)


def test_bigger_panel_splits_income_in_fifths(backend):
    sheet = worldbank.market_sheet(TESTLAND)
    small, big = panel.build_panel(sheet), panel.build_panel(sheet, 20)
    assert len(small) <= 12 < len(big) <= 20
    assert abs(sum(p["weight"] for p in big) - 1) < 0.01
    assert any(p["key"].endswith("-q1") for p in big) and "poorest-fifth" in big[-1]["short"] + big[0]["short"] + " ".join(p["short"] for p in big)
    assert len(panel.build_panel(sheet, 500)) <= 20
    result = rv.review("Lunches in Testland", backend=backend, panel_size=20)
    assert len(result["people"]) == len(big)
    assert "del quinto más pobre" in " ".join(i18n.person_short(p, "es") for p in big)


def test_individuals_follow_the_weights():
    sheet = worldbank.market_sheet(TESTLAND)
    types = panel.build_panel(sheet, size=20)
    crowd = panel.individuals(types, [sheet], 100)
    assert len(crowd) == 100
    assert [p["id"] for p in crowd] == [f"N{i}" for i in range(1, 101)]
    total = sum(t["weight"] for t in types)
    for t in types:
        mine = sum(1 for p in crowd if p["type"] == t["id"])
        assert abs(mine - t["weight"] / total * 100) < 1
    assert crowd == panel.individuals(types, [sheet], 100)  # nothing random


def test_figures_that_fail_once_are_asked_again(monkeypatch):
    seen = {}

    def flaky(url, timeout=20.0):
        if "SI.DST" in url and seen.setdefault(url, 0) == 0:
            seen[url] = 1
            raise worldbank.DataError("could not reach the World Bank API: timed out")
        return fake_worldbank(url)

    sheet = worldbank.market_sheet(TESTLAND, flaky)
    assert seen and "incomplete" not in sheet
    assert any(k.startswith("income_share") for k in sheet["figures"])


def test_incomplete_figures_are_announced(monkeypatch, backend):
    def broken(url, timeout=20.0):
        if "SI.DST" in url:
            raise worldbank.DataError("could not reach the World Bank API: timed out")
        return fake_worldbank(url)

    monkeypatch.setattr(worldbank, "_http_json", broken)
    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=backend, use_cache=False)
    assert any("did not arrive" in w for w in result["warnings"])


def test_city_only_panel():
    sheet = worldbank.market_sheet(TESTLAND)
    people = panel.build_panel(sheet, 12, "city")
    assert people and all(p["key"].startswith("urban-") and p["scope"] == "city" for p in people)
    assert abs(sum(p["weight"] for p in people) - 1) < 0.01
    assert any(p["key"].endswith("-q5") for p in people)  # the freed places go to a finer income split
    assert "share of city adults" in panel.panel_text(sheet, people)
    assert all("scope" not in p for p in panel.build_panel(sheet, 12))


def test_unreachable_countryside_is_pointed_out():
    class CityOnly(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            text, usage = super().complete(system, prompt, tag)
            if tag == "people":
                data = json.loads(text)
                ids = dict(line.split(" | ")[:2] for line in prompt.splitlines() if line.startswith("P") and " | " in line)
                for p in data["people"]:
                    p["stance"] = "no_need" if "countryside" in ids.get(p["id"], "") else "would_buy"
                text = json.dumps(data)
            return text, usage

    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=CityOnly(), use_cache=False)
    assert any("--where city" in w for w in result["warnings"])


def test_error_page_from_the_world_bank_is_not_cached_as_no_data(monkeypatch):
    def page(url, timeout=20.0):
        if "SI.DST" in url:
            return [{"message": [{"id": "175", "value": "busy"}]}]
        return fake_worldbank(url)

    sheet = worldbank.market_sheet(TESTLAND, page)
    assert sheet.get("incomplete") and "income_share_q1" in sheet["missing"]
    assert "income_share_q1" in worldbank.market_sheet(TESTLAND)["figures"]  # asked again, not read from a bad cache


def test_reach_is_worked_out_in_code_before_any_model_call(backend):
    events = []
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6, times=8,
                       on_event=lambda kind, data: events.append((kind, data, len(backend.seen))))
    kind, data, calls_so_far = next(e for e in events if e[0] == "market")
    assert calls_so_far == 0 and data["reach"]["monthly_cost_usd"] == 48
    # Testland: 50 million people, 25% under 15 -> 37.5 million adults, shared out by weight
    assert sum(p["adults"] for p in result["people"]) == pytest.approx(37_500_000, rel=0.01)
    low = next(p for p in result["people"] if p["key"] == "urban-working-low")
    assert low["monthly_income_usd"] == 375 and low["cost_pct"] == 12.8 and low["band"] == "heavy"
    bands = {b["band"]: b for b in result["reach"]["bands"]}
    assert bands["light"]["types"] == 3 and bands["out"]["adults"] == 0
    assert sum(b["adults"] for b in bands.values()) == result["reach"]["adults"]
    # the model is handed the computed share and told it is arithmetic
    people_prompt = next(p for tag, _, p in backend.seen if tag == "people")
    assert "| 12.8%" in people_prompt and "arithmetic, not an estimate" in people_prompt
    assert "US$6 each time, 8 times a month, so about US$48 a month" in people_prompt
    assert "do not give everyone the same stance" not in people_prompt


def test_reach_without_a_price_and_for_one_half_of_the_country(backend):
    plain = rv.review("Lunches in Testland", backend=backend, use_cache=False)
    assert plain["reach"]["bands"] is None and all(p["cost_pct"] is None for p in plain["people"])
    assert "Give a price" in report.to_markdown(plain)
    city = rv.review("Lunches in Testland", backend=backend, use_cache=False, where="city", price=6)
    assert sum(p["adults"] for p in city["people"]) == pytest.approx(30_000_000, rel=0.01)  # 80% live in cities
    for bad in ("abc", -3, 0, float("nan"), 10**9):
        assert rv.review("Lunches in Testland", backend=backend, price=bad)["reach"]["bands"] is None


def test_price_in_local_money_is_turned_into_dollars_in_code(backend):
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=120, times=20, currency="local", rival_price=100)
    reach = result["reach"]
    assert reach["price_usd"] == 6 and reach["monthly_cost_usd"] == 120
    assert reach["local"]["price"] == 120 and reach["local"]["per_usd"] == 20 and reach["local"]["code"] == ""
    assert reach["rival"]["price_usd"] == 5 and reach["rival"]["difference_pct"] == 20
    assert sum(b["adults"] for b in reach["rival"]["bands"]) == sum(b["adults"] for b in reach["bands"])
    people = next(p for tag, _s, p in backend.seen if tag == "people")
    assert "120 in local money (about US$6.00) each time" in people and "WHAT RIVALS CHARGE" in people and "US$5 each time" in people
    assert not any("Competition was not looked at" in w for w in result["warnings"])  # the owner said what rivals charge
    md = report.to_markdown(result)
    assert "120 in local money each time is about US$6, at the World Bank's average official rate" in md
    assert "## What it is up against" in md and "your price is 20% higher" in md and "At their price, about" in md
    assert md.index("## Who could afford it") < md.index("## What it is up against") < md.index("## Three tests")
    html = report.to_html(result)
    assert "What it is up against" in html and "20% higher" in html
    es = report.to_markdown({**result, "lang": "es"})
    assert "Contra qué compite" in es and "tu precio es 20% más alto" in es and "en moneda local" in es


def test_local_money_fails_softly(backend, monkeypatch):
    old = lambda url, timeout=20.0: [{"page": 1}, [{"date": "1974", "value": 3.0}]] if "PA.NUS.FCRF" in url else fake_worldbank(url, timeout)  # noqa: E731
    monkeypatch.setattr(worldbank, "_http_json", old)
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=120, currency="local")
    assert result["reach"]["price_usd"] is None and result["reach"]["local"] is None  # a rate from 1974 is not used
    assert any("no exchange rate for Testland" in w for w in result["warnings"])
    monkeypatch.setattr(worldbank, "_http_json", lambda url, timeout=20.0: fake_worldbank(url, timeout))
    both = rv.review("Lunches", countries=["Testland", "Egypt"], backend=backend, use_cache=False, price=120, currency="local")
    assert both["reach"]["price_usd"] is None and any("needs one country" in w for w in both["warnings"])
    # in dollars nothing is asked of the exchange rate at all
    monkeypatch.setattr(worldbank, "exchange_rate", lambda *a, **k: pytest.fail("asked for a rate"))
    assert rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6)["reach"]["price_usd"] == 6


def test_exchange_rate_knows_the_euro_and_the_dollar():
    seen = []

    def fetch(url, timeout=20.0):
        seen.append(url)
        return fake_worldbank(url, timeout)

    rate = worldbank.exchange_rate({"iso3": "DEU", "name": "Germany"}, fetch)
    assert rate["code"] == "EUR" and "/country/EMU/" in seen[-1]  # the euro-area rate, not a rate in the money it had before
    assert worldbank.exchange_rate({"iso3": "ECU", "name": "Ecuador"}, fetch) == {"per_usd": 1.0, "year": "", "code": "USD"}
    assert len(seen) == 1
    assert worldbank.exchange_rate({"iso3": "MEX", "name": "Mexico"}, fetch)["code"] == "MXN"
    assert all(len(code) == 3 and code.isupper() for code in worldbank.CURRENCY.values())


def test_figures_come_in_one_request_and_gaps_are_asked_one_by_one():
    asked = []

    def count(url, timeout=20.0):
        asked.append(url)
        return fake_worldbank(url, missing={"IT.NET.USER.ZS"})

    sheet = worldbank.market_sheet(TESTLAND, count)
    assert len(asked) == 2 and ";" in asked[0] and asked[1].count("IT.NET.USER.ZS") == 1
    assert sheet["missing"] == ["internet_users_pct"] and "incomplete" not in sheet
    assert sheet["figures"]["population"] == {"value": 50_000_000.0, "year": "2024"}


def test_figures_still_arrive_when_the_single_request_is_refused():
    def old_way_only(url, timeout=20.0):
        if ";" in url:
            return [{"message": [{"id": "120", "value": "Invalid value"}]}]
        return fake_worldbank(url)

    sheet = worldbank.market_sheet(TESTLAND, old_way_only)
    assert not sheet["missing"] and "incomplete" not in sheet


def test_a_smaller_panel_does_not_credit_the_missing_people_to_the_rest(backend):
    full = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6, times=8)
    small = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6, times=8, panel_size=6)
    assert len(small["people"]) == 6 < len(full["people"])
    # the people types left out of the panel are not asked, but they are still counted
    assert small["reach"]["adults"] == full["reach"]["adults"] == 37_500_000
    assert [b["adults"] for b in small["reach"]["bands"]] == [b["adults"] for b in full["reach"]["bands"]]
    by_key = {p["key"]: p for p in full["people"]}
    assert all(p["adults"] == by_key[p["key"]]["adults"] and p["weight"] == by_key[p["key"]]["weight"] for p in small["people"])
    assert sum(p["weight"] for p in small["people"]) < 0.95
