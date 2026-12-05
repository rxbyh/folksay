import re

import pytest

from folksay import i18n, panel, report, review as rv
from conftest import ScriptedBackend


def test_reports_escape_and_attribute(backend):
    evil = {"understood": "<script>alert(1)</script>", "people": [
        {"id": "P1", "stance": "would_buy", "quote": "<img src=x onerror=alert(1)>", "basis": "data", "evidence": "income"}]}
    result = rv.review("Lunches <b>in</b> Testland", zone="Old Town", use_map=True, backend=ScriptedBackend({"people": evil}))
    html, md = report.to_html(result), report.to_markdown(result)
    assert "<script>alert" not in html and "<img src=x" not in html and "<b>in</b>" not in html
    for text in (html, md):
        assert "The World Bank: World Development Indicators" in text and "OpenStreetMap contributors" in text
        assert "simulated people" in text.lower()
    assert "Data: income" in md


def test_people_ids_read_as_short_names():

    people = [{"id": "P1", "label": "city, age 15–64, lower income (bottom 40%)", "short": panel.short_label("urban-working-low")}]
    assert people[0]["short"] == "lower-income city adults"
    assert panel.readable("P1 would not buy. Most agree with P1, not P7.", people) == (
        "Lower-income city adults would not buy. Most agree with lower-income city adults, not P7."
    )


def test_spanish_interface(backend):
    result = rv.review("Almuerzos en Testland, 6 dólares", zone="Old Town", use_map=True, backend=backend, lang="es")
    assert result["lang"] == "es"
    html, md = report.to_html(result), report.to_markdown(result)
    assert "<html lang='es' dir='ltr'>" in html and "Lo que dijo la gente" in html and "## Qué lo puede frenar" in md
    assert "personas simuladas" in md.lower() and "modelo de IA" in html
    with pytest.raises(rv.NeedInfo) as need:
        rv.review("Almuerzos a 6 dólares", backend=backend, lang="es")
    assert need.value.question == "¿En qué país quieres vender?"


def test_language_is_asked_of_the_model_only_when_chosen():
    seen = []

    class Spy(ScriptedBackend):
        def complete(self, system, prompt, tag):
            seen.append(prompt)
            return super().complete(system, prompt, tag)

    rv.review("Lunches in Testland", backend=Spy({}), use_cache=False)
    assert not any("LANGUAGE." in p for p in seen)
    seen.clear()
    rv.review("Lunches in Testland", backend=Spy({}), use_cache=False, lang="es")
    assert seen and all("in Spanish" in p for p in seen)


def test_every_language_file_is_complete():
    base = i18n.TABLES["es"]
    assert set(i18n.TABLES) >= {"es", "zh", "hi", "ar"}
    for code, table in i18n.TABLES.items():
        assert set(table["strings"]) == set(base["strings"]), code
        for english, local in table["strings"].items():
            assert sorted(re.findall(r"\{\w+\}", english)) == sorted(re.findall(r"\{\w+\}", local)), (code, english)
        assert table["disclaimer"] and table["name"] and table["english"]
        for part in ("age", "place", "income", "place_noun", "age_band", "income_label"):
            assert set(table["people"][part]) == set(base["people"][part]), (code, part)


@pytest.mark.parametrize("code,direction,word", [("zh", "ltr", "大家怎么说"), ("hi", "ltr", "लोगों ने क्या कहा"), ("ar", "rtl", "ماذا قال الناس")])
def test_report_in_other_languages(backend, code, direction, word):
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, lang=code)
    html = report.to_html(result)
    assert f"<html lang='{code}' dir='{direction}'>" in html and word in html
    assert word in report.to_markdown(result)
    assert any(i18n.LANGS[code] in prompt for _tag, _s, prompt in backend.seen)  # the model is told which language to write
    assert "P1" not in report.to_markdown(result).replace("P1 |", "")


def test_report_bounds_a_crafted_result(backend):
    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=backend, use_cache=False)
    result["people"][0]["short"] = "x" * 20000
    result["people"][0]["key"] = ""
    result["report"]["unknowns"] = ["P1 " * 150000]
    assert len(report.to_html(result)) < 400_000
    assert len(report.to_markdown(result)) < 400_000


def test_report_with_nothing_from_the_model(backend):
    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=backend, use_cache=False)
    result["report"].update(blockers=[], improvements=[], tests=[])
    result["understood"] = ""
    html, md = report.to_html(result), report.to_markdown(result)
    assert "<ol></ol>" not in html and "did not name any" in html
    assert "Three tests for this week" not in md


def test_report_card_without_crowd_info(backend):
    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=backend, use_cache=False)
    result["people"][0].update(asked=3, split={"would_buy": 3})
    result["crowd"] = None
    assert "3" in report.to_html(result)


def test_bad_translation_placeholder_falls_back(monkeypatch):
    monkeypatch.setitem(i18n.TABLES["es"]["strings"], "about {pct}% of adults in {country}", "cerca del {porcentaje}%")
    words = report._Words({"lang": "es"})
    assert words("about {pct}% of adults in {country}", pct="5", country="X") == "about 5% of adults in X"


def test_language_people_table_must_be_complete():
    good = i18n.TABLES["es"]["people"]
    assert i18n._people_ok(good)
    assert not i18n._people_ok({k: v for k, v in good.items() if k != "in_country"})
    assert not i18n._people_ok("words")
    assert not i18n._people_ok({**good, "short": "{edad} {lugar}"})


def test_big_numbers_in_local_units():
    assert i18n.fact("population: 131.9 million (2025)", "zh") == "人口: 1.32 亿 (2025)"
    assert "करोड़" in i18n.fact("population: 131.9 million (2025)", "hi")
    assert "millones" in i18n.fact("population: 131.9 million (2025)", "es") or "million" in i18n.fact("population: 131.9 million (2025)", "es")


def test_where_reaches_the_report(backend):
    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=backend, use_cache=False, where="city")
    assert result["where"] == "city"
    assert any("whole of Testland" in w for w in result["warnings"])
    assert "of city adults in Testland" in report.to_html(result)


def test_report_leads_with_reach_and_tests_and_gives_boxes_to_tick(backend):
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6, times=8)
    md, html = report.to_markdown(result), report.to_html(result)
    for text, a, b, c in ((md, "## Who could afford it", "## Three tests for this week", "## What can stop it"),
                          (html, "Who could afford it</h2>", "Three tests for this week</h2>", "What can stop it</h2>")):
        assert 0 < text.index(a) < text.index(b) < text.index(c)
    assert "about 7.3 million adults" in md and "US$48 a month" in md and "☐" in md
    assert html.count("class='tally'") == 3 and "not a forecast" in html
    es = report.to_markdown(rv.review("Lunches in Testland", backend=backend, use_cache=False, price=6, lang="es"))
    assert "## Quién podría pagarlo" in es and "Adultos: cerca de" in es
