import json
import re
from pathlib import Path


from folksay import worldbank
from conftest import ScriptedBackend, fake_worldbank


def test_comparison_tool_measures_a_review(backend, monkeypatch, capsys, tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("compare_panels", Path(__file__).parent.parent / "tools" / "compare_panels.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    out = tmp_path / "c.json"
    monkeypatch.setattr("sys.argv", ["compare", "Lunches in Testland, 6 dollars", "--run", "demo:", "--people", "12", "20", "-o", str(out)])
    assert tool.main() == 0
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert [r["people"] for r in rows] == sorted(r["people"] for r in rows) and rows[1]["people"] > rows[0]["people"]
    assert "say yes %" in capsys.readouterr().out


def _lookback(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("lookback", Path(__file__).resolve().parent.parent / "tools" / "lookback.py")
    lb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lb)
    cases = {"cases": [
        {"id": "t1", "pair": "p1", "outcome": "closed", "country": "Testland", "where": "city",
         "idea": "Lunches delivered to offices in Testland", "cause": "Too few orders."},
        {"id": "t2", "pair": "p1", "outcome": "running", "country": "Testland", "where": "city",
         "idea": "Dinners delivered to homes in Testland"},
        {"id": "t3", "pair": "p2", "outcome": "closed", "country": "Testland", "where": "all",
         "idea": "A sock shop in Testland", "cause": "A row with the bank."},
        {"id": "t4", "pair": "p2", "outcome": "running", "country": "Testland", "where": "all",
         "idea": "A hat shop in Testland"},
    ]}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    monkeypatch.setattr(lb, "CASES", path)

    class Judge(ScriptedBackend):
        """Says yes to whichever statement is the real reason of a closed lunch case, wherever it sits."""

        def complete(self, system, prompt, tag=""):
            if tag == "lookback-direct":
                self.seen.append((tag, system, prompt))
                return json.dumps({"blockers": [{"title": f"p{i}", "why": "because"} for i in range(3)]}), {"input_tokens": 7, "output_tokens": 3}
            if tag == "lookback-recognise":
                self.seen.append((tag, system, prompt))
                return json.dumps({"recognised": "sock" in prompt, "name": "Sockco" if "sock" in prompt else "", "status": "closed"}), {}
            if tag == "lookback-judge":
                self.seen.append((tag, system, prompt))
                items = []
                for n, block in enumerate(prompt.split("ITEM ")[1:], 1):
                    a = block.split("Statement A: ")[1].split("\n")[0]
                    b = block.split("Statement B: ")[1].split("\n")[0]
                    items.append({"n": n, "a": "yes" if a == "Too few orders." else "no", "b": "yes" if b == "Too few orders." else "no"})
                return json.dumps({"items": items}), {}
            return super().complete(system, prompt, tag)

    backend = Judge()
    monkeypatch.setattr(lb.llm, "pick_backend", lambda name=None, model=None, effort=None: backend)
    return lb, backend, tmp_path / "out.json"


def test_lookback_runs_judges_blind_and_resumes(tmp_path, monkeypatch, capsys):
    lb, backend, out = _lookback(tmp_path, monkeypatch)
    assert lb.main(["--run", "scripted:test", "--runs", "2", "--max-reviews", "3", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert sum(k.split("|")[1] == "folksay" for k in state["runs"]) == 3  # stopped where it was told to
    assert set(state["runs"]) == set(state["judgements"])
    assert "runs are still missing" in capsys.readouterr().out

    assert lb.main(["--run", "scripted:test", "--runs", "2", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert len(state["runs"]) == 4 * 2 * 2 and set(state["runs"]) == set(state["judgements"])
    assert sum(tag == "lookback-recognise" for tag, _, _ in backend.seen) == 4  # asked once, not again on resuming
    # the judge is told neither who wrote a list nor how the business ended
    for tag, _, prompt in backend.seen:
        if tag == "lookback-judge":
            assert not re.search(r"folksay|direct|closed|running|outcome|t[1-4]\b", prompt)
    # the real reason of the lunch case is found whichever position it was shown in; its twin gets the same reason
    j = state["judgements"]
    assert all(j[k]["real"] == "yes" and j[k]["borrowed"] == "no" for k in j if k.startswith(("t1|", "t2|")))
    assert all(j[k]["real"] == "no" and j[k]["borrowed"] == "yes" for k in j if k.startswith(("t3|", "t4|")))
    s = lb.summarise(*lb.load_cases()[:1], state)
    assert s["folksay"]["hit_cases"] == 1 and s["folksay"]["closed_cases"] == 2
    assert s["direct"]["twin"].count("yes") == 2 and len(s["direct"]["twin"]) == 4
    assert lb.summarise(lb.load_cases()[0], state, {"t3", "t4"})["folksay"]["borrowed"].count("yes") == 0
    text = capsys.readouterr().out
    assert "recognised 1 of 4" in text and "Leaving out" in text


def test_lookback_refuses_results_from_other_cases_and_skips_unfair_runs(tmp_path, monkeypatch, capsys):
    lb, backend, out = _lookback(tmp_path, monkeypatch)
    monkeypatch.setattr(worldbank, "_http_json", lambda url, timeout=20.0: fake_worldbank(url, timeout, missing=("SI.DST.FRST.20",)))
    assert lb.main(["--run", "scripted:test", "--runs", "1", "--cases", "t1", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert not state["runs"] and "figures missing" in state["failed"]["t1|folksay|1"]  # no direct run without its review

    lb.CASES.write_text(lb.CASES.read_text(encoding="utf-8").replace("sock", "scarf"), encoding="utf-8")
    assert lb.main(["--run", "scripted:test", "-o", str(out)]) == 2
    assert "different cases file" in capsys.readouterr().err


def test_lookback_cases_file_is_balanced_and_gives_nothing_away():
    import importlib.util

    spec = importlib.util.spec_from_file_location("lookback", Path(__file__).resolve().parent.parent / "tools" / "lookback.py")
    lb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lb)
    cases, _ = lb.load_cases()
    assert len(cases) == 20 and sum(c["outcome"] == "closed" for c in cases) == 10
    pairs = {}
    for c in cases:
        pairs.setdefault(c["pair"], []).append(c)
        assert ("cause" in c) == (c["outcome"] == "closed")
        assert c["real"] != c["borrowed"]
        assert not re.search(r"clos|shut|fail|bankrupt|surviv|still|success", c["idea"], re.I)
    for a, b in pairs.values():
        assert {a["outcome"], b["outcome"]} == {"closed", "running"}
        assert a["country"] == b["country"] and a["where"] == b["where"]


def _checks(tmp_path, monkeypatch, flaw_price=400):
    import importlib.util

    spec = importlib.util.spec_from_file_location("checks", Path(__file__).resolve().parent.parent / "tools" / "checks.py")
    ck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ck)
    cases = {
        "price": {"cases": [{"id": "a1", "country": "TST", "where": "city", "idea": "Lunches, {price} dollars each", "times": 20, "prices": [2, 40]}]},
        "flaw": {"statements": {"price": "Too dear for most people.", "internet": "Too few people are online."}, "cases": [
            {"id": "b1", "country": "TST", "kind": "price", "times": 1,
             "flawed": {"idea": "A gym, dear", "price": flaw_price}, "clean": {"idea": "A gym, cheap", "price": 5}},
            # 78% of Testland is online, so this flaw is not in the figures and the case is left out
            {"id": "b2", "country": "TST", "kind": "internet", "flawed": {"idea": "Tools by app"}, "clean": {"idea": "Tools at a shop"}},
        ]},
        "country": {"statement": "Most people cannot afford it.", "cases": [
            {"id": "c1", "idea": "Dog walking, 10 dollars", "price": 10, "times": 8, "low": "TST", "high": "TL"}]},
    }
    path = tmp_path / "checks_cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    monkeypatch.setattr(ck, "CASES", path)

    class Model(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            if tag == "check-direct":
                self.seen.append((tag, system, prompt))
                return json.dumps({"blockers": [{"title": f"p{i}", "why": "because"} for i in range(3)]}), {"input_tokens": 7, "output_tokens": 3}
            if tag == "check-judge":
                self.seen.append((tag, system, prompt))
                blocks = prompt.split("ITEM ")[1:]
                return json.dumps({"items": [{"n": n, "answer": "yes" if "dear" in b.split("Statement:")[0] else "no"} for n, b in enumerate(blocks, 1)]}), {}
            return super().complete(system, prompt, tag)

    backend = Model()
    monkeypatch.setattr(ck.llm, "pick_backend", lambda name=None, model=None, effort=None: backend)
    return ck, backend, tmp_path


def test_checks_price_counts_without_a_judge_and_resumes(tmp_path, monkeypatch, capsys):
    ck, backend, tmp = _checks(tmp_path, monkeypatch)
    out = tmp / "price.json"
    assert ck.main(["price", "--run", "demo:", "--runs", "2", "--max-reviews", "3", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert len(state["runs"]) == 3 and "1 runs are still missing" in capsys.readouterr().out
    assert ck.main(["price", "--run", "demo:", "--runs", "2", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(state["runs"]) == ["a1|0|folksay|1", "a1|0|folksay|2", "a1|1|folksay|1", "a1|1|folksay|2"]
    assert not any(tag.startswith("check-") for tag, _, _ in backend.seen)  # counting only
    people = [p for tag, _, p in backend.seen if tag == "people"]
    assert len(people) == 4 and "US$40 each time, 20 times a month" in people[-1]
    printed = capsys.readouterr().out
    assert "1 of 1 ideas" in printed and "Result: " in printed
    # another depth is another experiment: it may not be mixed into the same file
    assert ck.main(["price", "--run", "demo:", "--depth", "quick", "-o", str(out)]) == 2


def test_checks_flaw_leaves_out_flaws_the_figures_do_not_show(tmp_path, monkeypatch, capsys):
    ck, backend, tmp = _checks(tmp_path, monkeypatch)
    out = tmp / "flaw.json"
    assert ck.main(["flaw", "--run", "demo:", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert state["valid"]["b1"]["real"] is True and state["valid"]["b2"]["real"] is False
    assert sorted(state["runs"]) == ["b1|clean|direct|1", "b1|clean|folksay|1", "b1|flawed|direct|1", "b1|flawed|folksay|1"]
    direct = [p for tag, _, p in backend.seen if tag == "check-direct"]
    assert all("PEOPLE TYPES" in p for p in direct)  # the direct question is given the same figures
    judge = [p for tag, _, p in backend.seen if tag == "check-judge"]
    assert len(judge) == 1 and "folksay" not in judge[0].lower() and "flawed" not in judge[0] and "Too dear for most people." in judge[0]
    s = ck.summarise("flaw", *ck.load_cases()[:1], state)
    assert s["of"] == 1 and s["left_out"] == ["b2"]
    assert s["tally"]["folksay"] == {"caught": 1, "false_alarms": 0} and s["passed"] is False  # both arms caught it: no lead of 3
    assert "Left out" in capsys.readouterr().out
    # a cheap "flaw" that the figures do not show is left out too, before any model is asked
    (tmp_path / "again").mkdir()
    ck2, backend2, tmp2 = _checks(tmp_path / "again", monkeypatch, flaw_price=6)
    assert ck2.main(["flaw", "--run", "demo:", "-o", str(tmp2 / "flaw.json")]) == 0
    assert not backend2.seen


def test_checks_country_and_refuses_other_cases(tmp_path, monkeypatch, capsys):
    ck, backend, tmp = _checks(tmp_path, monkeypatch)
    out = tmp / "country.json"
    assert ck.main(["country", "--run", "demo:", "--runs", "1", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert len(state["runs"]) == 4 and len(state["judgements"]) == 4
    assert "0 of 1" in capsys.readouterr().out
    assert ck.main(["country", "--summary", "-o", str(out)]) == 0
    ck.CASES.write_text(ck.CASES.read_text(encoding="utf-8").replace("Dog walking", "Cat walking"), encoding="utf-8")
    assert ck.main(["country", "--run", "demo:", "-o", str(out)]) == 2


def test_checks_cases_file_is_complete():
    import importlib.util

    spec = importlib.util.spec_from_file_location("checks", Path(__file__).resolve().parent.parent / "tools" / "checks.py")
    ck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ck)
    cases, _ = ck.load_cases()
    assert len(cases["price"]["cases"]) == 5 and all(c["prices"] == sorted(c["prices"]) and len(c["prices"]) == 4 for c in cases["price"]["cases"])
    kinds = [c["kind"] for c in cases["flaw"]["cases"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {"price": 4, "internet": 4, "account": 4}
    assert set(kinds) == set(cases["flaw"]["statements"])
    assert len(cases["country"]["cases"]) == 6
    ids = [c["id"] for part in ("price", "flaw", "country") for c in cases[part]["cases"]]
    assert len(ids) == len(set(ids))
    for part, runs in ck.RUNS.items():
        keys = [u["key"] for u in ck.units(part, cases, runs)]
        assert len(keys) == len(set(keys))
    assert sum(u["arm"] == "folksay" for u in ck.units("price", cases, 3)) == 60


def test_checks_flaw_leaves_out_a_country_with_a_gap_in_its_figures(tmp_path, monkeypatch, capsys):
    ck, backend, tmp = _checks(tmp_path, monkeypatch)
    monkeypatch.setattr(worldbank, "_http_json", lambda url, timeout=20.0: fake_worldbank(url, timeout, missing=("FX.OWN.TOTL.40.ZS",)))
    out = tmp / "flaw.json"
    assert ck.main(["flaw", "--run", "demo:", "--parallel", "1", "-o", str(out)]) == 0
    state = json.loads(out.read_text(encoding="utf-8"))
    assert state["valid"]["b1"]["real"] is None and "no figure for" in state["valid"]["b1"]["found"]
    assert not backend.seen and not state["runs"]
