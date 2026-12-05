import json
import subprocess

import pytest

from folksay import cli, llm, setup, zone
from conftest import fake_osm


def answers(*lines):
    it = iter(lines)
    return lambda prompt: next(it)


def test_setup_saves_claude(monkeypatch):
    assert not llm.is_configured()
    said = []
    assert setup.run(answers("x", "1", "yes", "", "", ""), said.append)
    assert llm.load_config() == {"backend": "claude", "depth": "quick"}
    assert llm.is_configured() and any("/login" in line for line in said)


def test_setup_api_never_stores_a_key(monkeypatch):
    said = []
    assert setup.run(answers("2", "", "", "some-model", ""), said.append)
    assert llm.load_config() == {"backend": "openai", "model": "some-model", "base_url": "https://api.openai.com/v1", "depth": "quick"}
    assert "key" not in llm.config_path().read_text().lower()
    assert any("FOLKSAY_API_KEY" in line for line in said)
    b = llm.pick_backend()
    assert b.name == "openai" and b.model == "some-model" and b.api_key is None
    monkeypatch.setenv("FOLKSAY_API_KEY", "k")
    assert llm.pick_backend().api_key == "k"


def test_setup_ollama_and_giving_up(monkeypatch):
    monkeypatch.setattr(llm, "_ollama_models", lambda: ["tiny:latest"])
    assert setup.run(answers("3", "", ""), lambda line: None)
    assert llm.load_config() == {"backend": "ollama", "model": "tiny:latest", "depth": "quick"}
    assert llm.pick_backend().model == "tiny:latest"
    assert not setup.run(answers("a", "b", "c"), lambda line: None)


def test_flags_and_env_beat_saved_choice(monkeypatch):
    llm.save_config("openai", "saved-model", "https://saved.example/v1")
    assert llm.pick_backend("demo").name == "demo"
    monkeypatch.setenv("FOLKSAY_BACKEND", "demo")
    assert llm.pick_backend().name == "demo"
    monkeypatch.delenv("FOLKSAY_BACKEND")
    monkeypatch.setenv("FOLKSAY_MODEL", "env-model")
    b = llm.pick_backend()
    assert b.model == "env-model" and b.base_url == "https://saved.example/v1"


def test_broken_config_is_ignored():
    llm.config_path().parent.mkdir(parents=True)
    llm.config_path().write_text("{not json")
    assert llm.load_config() == {} and not llm.is_configured()


def test_no_question_without_a_terminal(capsys):
    # pytest has no TTY: the first-run question must not block scripts
    assert cli.main(["Lunches in Testland", "--backend", "demo"]) == 0
    assert "Which model" not in capsys.readouterr().out


def test_first_run_asks_once(monkeypatch, capsys):
    monkeypatch.setattr(setup, "interactive", lambda: True)
    monkeypatch.setattr("builtins.input", answers("1", "yes", "", "", ""))
    setup.ensure()
    assert llm.load_config() == {"backend": "claude", "depth": "quick"}
    monkeypatch.setattr("builtins.input", lambda p: pytest.fail("asked twice"))
    setup.ensure()


@pytest.mark.parametrize("stdout", [
    json.dumps({"type": "result", "is_error": True, "result": "Failed to authenticate: OAuth session expired and could not be refreshed"}),
    "Invalid API key · Please run /login",
])
def test_expired_claude_session_says_how_to_fix(monkeypatch, stdout):
    monkeypatch.setattr(llm.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, stdout, ""))
    with pytest.raises(llm.LLMError) as err:
        llm.ClaudeCode().complete("system", "prompt")
    assert "/login" in str(err.value) and "folksay setup" in str(err.value)


def test_claude_usage_is_read(monkeypatch):
    out = json.dumps({"type": "result", "is_error": False, "result": "{}", "usage": {
        "input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 1, "output_tokens": 7},
        "modelUsage": {"small-helper": {"outputTokens": 1}, "main-model": {"outputTokens": 7}}})
    monkeypatch.setattr(llm.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    backend = llm.ClaudeCode()
    assert backend.complete("s", "p") == ("{}", {"input_tokens": 16, "output_tokens": 7})
    assert backend.model == "" and backend.answered_by == "main-model"


def test_overpass_backs_off_then_succeeds(monkeypatch):
    calls, naps = [], []

    def flaky(req, timeout):
        calls.append(timeout)
        if len(calls) < 3:
            raise zone.ZoneError("OpenStreetMap service unavailable: HTTP Error 502: Bad Gateway")
        return fake_osm(req, timeout)

    monkeypatch.setattr(zone, "RETRY_WAIT_S", 3)
    monkeypatch.setattr(zone, "BUDGET_S", 45)
    monkeypatch.setattr(zone.time, "sleep", naps.append)
    monkeypatch.setattr(zone, "_polite_request", flaky)
    assert zone.count_businesses(1.0, 2.0, country_code="DE")["counts"]["all shops"] == 6
    assert len(calls) == 3 and naps == [3, 6] and all(5 <= t <= 35 for t in calls)


def test_overpass_gives_up_within_budget(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(zone.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(zone.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(zone, "RETRY_WAIT_S", 3)
    monkeypatch.setattr(zone, "BUDGET_S", 45)

    def busy(req, timeout):
        clock[0] += 2
        raise zone.ZoneError("HTTP Error 502")

    monkeypatch.setattr(zone, "_polite_request", busy)
    with pytest.raises(zone.ZoneError, match="busy right now"):
        zone.count_businesses(1.0, 2.0, country_code="DE")
    assert clock[0] <= zone.BUDGET_S


def test_overpass_html_error_page_is_not_data():
    import io
    import urllib.request

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    real = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=0: Resp(b"<html>runtime error</html>")
    try:
        import importlib
        fresh = importlib.reload(zone)
        fresh._last_call["t"] = -10.0
        with pytest.raises(fresh.ZoneError):
            fresh._polite_request(urllib.request.Request("https://overpass-api.de/api/interpreter"), 5)
    finally:
        urllib.request.urlopen = real


def test_setup_saves_claude_model_and_effort(monkeypatch):
    assert setup.run(answers("1", "yes", "2", "2", "3"), lambda line: None)
    assert llm.load_config() == {"backend": "claude", "model": "haiku", "effort": "low", "depth": "quick"}
    assert llm.pick_depth() == "quick" and llm.pick_depth("full") == "full" and llm.pick_depth("nonsense") == "quick"
    monkeypatch.setattr(llm.shutil, "which", lambda name: "/bin/claude")
    b = llm.pick_backend()
    assert (b.model, b.effort) == ("haiku", "low")
    assert llm.pick_backend(effort="high").effort == "high"  # one run can override the saved choice
    assert llm.pick_backend(effort="nonsense").effort == "low"


def test_effort_reaches_claude_code_only_when_chosen(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["env"] = kw.get("env")
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "{}", "usage": {}}), "")

    monkeypatch.setattr(llm.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    llm.ClaudeCode("sonnet").complete("s", "p")
    assert seen["env"] is None
    llm.ClaudeCode("sonnet", "low").complete("s", "p")
    assert seen["env"]["CLAUDE_CODE_EFFORT_LEVEL"] == "low"
