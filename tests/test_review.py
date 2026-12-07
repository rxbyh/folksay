import json

import pytest

from folksay import llm, prompts, report, review as rv
from conftest import ScriptedBackend


def test_modes_and_critics_load():
    assert prompts.modes() == ["idea", "name", "price"]
    for m in prompts.modes():
        card = prompts.load_mode(m)
        for field in ("title", "subject", "people_task", "detail_label", "detail_task", "expert_task", "synthesis_task"):
            assert card[field], (m, field)
    critics = prompts.load_critics()
    assert [c["id"] for c in critics] == ["costs", "competition", "rules", "advocate"]
    assert all(c["body"] and c["name"] for c in critics)
    with pytest.raises(ValueError):
        prompts.load_mode("../critics/costs")


def test_review_runs_three_calls(backend):
    events = []
    result = rv.review("Healthy lunches for offices in Testland, 6 dollars", backend=backend,
                       on_event=lambda k, d: events.append(k))
    assert sorted(t for t, _, _ in backend.seen) == ["experts", "people", "synthesis"]
    assert result["usage"]["calls"] == 3
    assert [e for e in events if e in ("market", "people", "report", "done")] == ["market", "people", "report", "done"]
    assert len(result["people"]) == 11 and len(result["report"]["blockers"]) == 3 and len(result["report"]["tests"]) == 3
    assert result["zone"] is None and result["counts"] is None
    people_prompt = next(p for t, _, p in backend.seen if t == "people")
    assert "MARKET: Testland" in people_prompt and "~US$375" in people_prompt
    synthesis = next(p for t, _, p in backend.seen if t == "synthesis")
    assert "Demo voice P1" in synthesis and "Demo objection from costs" in synthesis
    # the people panel never sees the specialists' brief
    assert "Rules and permits" not in people_prompt


def test_no_experts_is_two_calls(backend):
    result = rv.review("Lunches in Testland", experts=False, backend=backend)
    assert result["usage"]["calls"] == 2 and result["experts"] == []


def test_bad_model_output_is_cleaned():
    people = {"understood": "x", "people": [
        {"id": "P1", "stance": "LOVES IT", "quote": "q" * 900, "basis": "vibes"},
        {"id": "P1", "stance": "would_buy", "quote": "duplicate"},
        {"id": "P99", "stance": "would_buy", "quote": "ghost"},
        "nonsense",
    ]}
    result = rv.review("Lunches in Testland", backend=ScriptedBackend({"people": people}))
    assert len(result["people"]) == 1
    p = result["people"][0]
    assert p["stance"] == "hesitates" and len(p["quote"]) == 400 and p["basis"] == "assumption"


def test_broken_json_gets_one_retry():
    b = ScriptedBackend({"people": "Sure! Here you go: not json"})
    with pytest.raises(llm.LLMError):
        rv.review("Lunches in Testland", backend=b)
    assert [t for t, _, _ in b.seen].count("people") == 2


def test_cache_skips_the_model():
    class Real(ScriptedBackend):
        name = "scripted-cacheable"
    b = Real()
    rv.review("Lunches in Testland", backend=b)
    again = rv.review("Lunches in Testland", backend=b)
    assert len(b.seen) == 3 and again["usage"]["calls"] == 0 and again["usage"]["cached_calls"] == 3
    rv.review("Lunches in Testland", backend=b, use_cache=False)
    assert len(b.seen) == 6


def test_modes_change_the_task(backend):
    rv.review("A bakery in Testland. Names: Crumb, Le Four", mode="name", backend=backend)
    assert "React to each candidate name only" in backend.seen[0][2] or "React to each candidate name only" in backend.seen[1][2]


def test_compare(backend):
    out = rv.compare("Lunches in Testland for 6 dollars", "Lunches in Testland for 3 dollars", backend=backend)
    assert out["unchanged"] == 11 and out["changed"] == []


def test_parse_json_tolerates_fences():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(llm.LLMError):
        llm.parse_json("[1, 2]")


def test_crowd_asks_ten_people_per_call(backend):
    result = rv.review("Healthy lunches for offices in Testland", backend=backend, use_cache=False, crowd=100)
    batches = [prompt for tag, _s, prompt in backend.seen if tag == "crowd"]
    assert len(batches) == 10
    assert all(sum(1 for line in b.splitlines() if line.startswith("N") and " | " in line) == 10 for b in batches)
    info = result["crowd"]
    assert info["asked"] == info["answered"] == 100
    assert sum(info["stances"].values()) == 100
    assert sum(p["asked"] for p in result["people"]) == 100
    assert abs(sum(p["weight"] for p in result["people"]) - 1) < 0.02
    assert not any("token limit" in w for w in result["warnings"])
    assert result["usage"]["calls"] == 12  # ten batches, the specialists, the summary
    assert "of the 100 people asked" in report.to_markdown(result)
    assert "people asked" in report.to_html(result)


def test_crowd_stops_before_the_token_limit():
    class Heavy(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            text, _usage = super().complete(system, prompt, tag)
            return text, {"input_tokens": 3000, "output_tokens": 1000}

    backend = Heavy()
    result = rv.review("Healthy lunches for offices in Testland", backend=backend, use_cache=False,
                       crowd=100, token_budget=40_000, lang="es")
    info = result["crowd"]
    assert 0 < info["answered"] < 100
    assert any("límite de tokens" in w for w in result["warnings"])
    used = result["usage"]["input_tokens"] + result["usage"]["output_tokens"]
    assert used <= 40_000
    assert result["report"]["blockers"]  # the summary still ran on what there was


def test_crowd_size_is_bounded(backend):
    result = rv.review("Healthy lunches for offices in Testland", backend=backend, use_cache=False, crowd=3)
    assert result["crowd"]["asked"] == 10
    result = rv.review("Healthy lunches for offices in Testland", backend=backend, use_cache=False, crowd=5000)
    assert result["crowd"]["asked"] == rv.MAX_CROWD


@pytest.mark.parametrize("tag,answer", [
    ("experts", {"experts": 5, "advocate": 3}),
    ("experts", {"experts": [{"id": ["costs"], "objections": {"a": 1}}]}),
    ("synthesis", {"blockers": {"a": 1}, "tests": 7, "improvements": "x", "unknowns": {"b": 2}, "most_interested": 4}),
])
def test_wrong_shaped_answers_do_not_crash(tag, answer):
    result = rv.review("Lunches in Testland", backend=ScriptedBackend({tag: answer}), use_cache=False)
    assert result["people"]


def test_wrong_shaped_people_gives_a_clear_error():
    with pytest.raises(llm.LLMError):
        rv.review("Lunches in Testland", backend=ScriptedBackend({"people": {"people": 7}}), use_cache=False)


def test_crowd_keeps_answers_when_one_batch_fails():
    class Flaky(ScriptedBackend):
        n = 0

        def complete(self, system, prompt, tag=""):
            if tag == "crowd":
                type(self).n += 1
                if type(self).n == 2:
                    raise llm.LLMError("timed out")
            return super().complete(system, prompt, tag)

    result = rv.review("Lunches in Testland", backend=Flaky(), use_cache=False, crowd=50)
    info = result["crowd"]
    assert info["answered"] == 40 and info["failed_batches"] == 1 and not info["stopped_by_limit"]
    assert any("skipped" in w for w in result["warnings"]) and not any("token limit" in w for w in result["warnings"])


def test_token_limit_works_when_the_model_reports_no_counts():
    class Silent(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            text, _usage = super().complete(system, prompt, tag)
            return text, {"input_tokens": None}

    result = rv.review("Lunches in Testland", backend=Silent(), use_cache=False, crowd=100, token_budget=3000)
    assert result["crowd"]["stopped_by_limit"] and result["crowd"]["answered"] < 100
    assert result["usage"]["input_tokens"] > 0


def test_crowd_survives_failed_specialists(backend):
    class NoExperts:
        name, model = "scripted", "x"

        def complete(self, system, prompt, tag=""):
            if tag == "experts":
                raise llm.LLMError("experts down")
            return backend.complete(system, prompt, tag)

    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=NoExperts(), use_cache=False, crowd=20)
    assert result["crowd"]["answered"] > 0
    assert any("specialists" in w for w in result["warnings"])


def test_blocker_that_only_asks_goes_last(backend):
    class Tagged(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            text, usage = super().complete(system, prompt, tag)
            if tag == "synthesis":
                data = json.loads(text)
                for b, kind in zip(data["blockers"], ("not_stated", "structure", "nonsense")):
                    b["kind"] = kind
                text = json.dumps(data)
            return text, usage

    result = rv.review("Healthy lunches for offices, 6 dollars each", countries=["Testland"], backend=Tagged(), use_cache=False)
    kinds = [b["kind"] for b in result["report"]["blockers"]]
    assert kinds == ["structure", "", "not_stated"]
    assert "find out first" in report.to_markdown(result)


def test_review_says_when_competition_was_not_looked_at(backend):
    without = rv.review("Lunches in Testland", backend=backend, use_cache=False)
    assert any("Competition was not looked at" in w for w in without["warnings"])
    told = rv.review("Lunches in Testland", competitors="two salad bars", backend=backend, use_cache=False)
    assert not any("Competition was not looked at" in w for w in told["warnings"])
    spanish = rv.review("Lunches in Testland", backend=backend, use_cache=False, lang="es")
    assert any("No se miró la competencia" in w for w in spanish["warnings"])


def test_quick_review_is_one_call_with_people_problems_and_tests(backend):
    result = rv.review("Lunches in Testland", backend=backend, use_cache=False, quick=True, price=6)
    assert [tag for tag, _, _ in backend.seen] == ["quick"] and result["usage"]["calls"] == 1
    assert result["depth"] == "quick" and not result["experts"] and result["advocate"] is None
    assert len(result["people"]) == 11 and len(result["report"]["blockers"]) == 3 and len(result["report"]["tests"]) == 3
    assert result["report"]["most_interested"] and result["reach"]["bands"]
    assert "Who could afford it" in report.to_html(result)
    assert rv.review("Lunches in Testland", backend=backend, use_cache=False, experts=False)["depth"] == "lean"
    assert rv.review("Lunches in Testland", backend=backend, use_cache=False)["depth"] == "full"


def test_options_can_be_given_whole_or_by_name(backend):
    whole = rv.review("Lunches for offices in Testland", rv.Options(price=6, times=20, quick=True), backend=backend, use_cache=False)
    by_name = rv.review("Lunches for offices in Testland", price=6, times=20, quick=True, backend=backend, use_cache=False)
    assert whole["reach"] == by_name["reach"] and whole["depth"] == by_name["depth"] == "quick"
    with pytest.raises(TypeError):
        rv.review("Lunches for offices in Testland", backend=backend, colour="red")


def test_an_answer_that_says_nothing_is_not_kept_in_the_cache():
    class Flaky(ScriptedBackend):
        name = "scripted-flaky"

    empty = Flaky({"quick": {"understood": "x"}})
    with pytest.raises(llm.LLMError):
        rv.review("Lunches in Testland", backend=empty, quick=True)
    good = Flaky()
    result = rv.review("Lunches in Testland", backend=good, quick=True)  # same question, same cache key
    assert len(good.seen) == 1 and result["usage"]["cached_calls"] == 0 and result["people"]
    again = rv.review("Lunches in Testland", backend=good, quick=True)
    assert len(good.seen) == 1 and again["usage"]["cached_calls"] == 1


def test_improvements_follow_their_problem_when_problems_are_reordered():
    class Tagged(ScriptedBackend):
        def complete(self, system, prompt, tag=""):
            text, usage = super().complete(system, prompt, tag)
            if tag == "synthesis":
                data = json.loads(text)
                for n, (b, kind) in enumerate(zip(data["blockers"], ("not_stated", "structure", "money")), 1):
                    b["kind"], b["title"] = kind, f"problem {n}"
                data["improvements"] = [{"for_blocker": 1, "change": "for one"}, {"for_blocker": "2", "change": "for two"},
                                        {"for_blocker": 9, "change": "for none"}]
                text = json.dumps(data)
            return text, usage

    rep = rv.review("Healthy lunches for offices", countries=["Testland"], backend=Tagged(), use_cache=False)["report"]
    titles = [b["title"] for b in rep["blockers"]]
    assert titles[-1] == "problem 1"  # the question goes last
    by_change = {i["change"]: i["for_blocker"] for i in rep["improvements"]}
    assert titles[by_change["for one"] - 1] == "problem 1" and titles[by_change["for two"] - 1] == "problem 2"
    assert by_change["for none"] is None
