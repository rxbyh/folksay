
import pytest

from folksay import cli, llm, review as rv


def test_cli(capsys, tmp_path):
    assert cli.main(["Lunches in Testland, 6 dollars", "--backend", "demo"]) == 0
    assert "## What people said" in capsys.readouterr().out
    out = tmp_path / "r.html"
    assert cli.main(["Lunches", "-c", "TL", "--backend", "demo", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")
    assert cli.main(["compare", "Lunches in Testland 6", "Lunches in Testland 3", "--backend", "demo"]) == 0
    with pytest.raises(SystemExit):
        cli.main(["Lunches", "--backend", "demo"])


def test_first_run_menu_interrupt_is_quiet(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FOLKSAY_CONFIG_DIR", str(tmp_path))
    for name in ("FOLKSAY_API_KEY", "FOLKSAY_BACKEND", "FOLKSAY_BASE_URL"):
        monkeypatch.delenv(name, raising=False)

    def stop():
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.setup, "ensure", stop)
    assert cli.main([]) == 1
    assert "Nothing was saved" in capsys.readouterr().out


def test_crowd_flag_before_the_idea(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "_run", lambda fn, args, a: seen.update(crowd=a.crowd, idea=a.idea) or (_ for _ in ()).throw(rv.Cancelled()))
    assert cli.main(["--backend", "demo", "--crowd", "my idea"]) == 1
    assert seen == {"crowd": 100, "idea": "my idea"}


def test_depth_comes_from_the_flag_then_the_saved_choice(capsys, monkeypatch):
    seen = []
    real = rv.review
    monkeypatch.setattr(rv, "review", lambda *a, **k: seen.append((k["experts"], k["quick"], k["price"], k["times"])) or real(*a, **k))
    assert cli.main(["Lunches in Testland", "--backend", "demo", "--price", "6", "--times", "8"]) == 0
    assert "quick review (one request to the AI), the default" in capsys.readouterr().err  # nobody chose: it says so
    assert cli.main(["Lunches in Testland", "--backend", "demo", "--no-experts"]) == 0
    llm.save_config("demo", depth="full")
    assert cli.main(["Lunches in Testland"]) == 0
    assert "the default" not in capsys.readouterr().err
    assert cli.main(["Lunches in Testland", "--depth", "quick"]) == 0
    assert seen == [(False, True, 6.0, 8.0), (False, False, None, 1), (True, False, None, 1), (False, True, None, 1)]
    assert cli.main(["Lunches in Testland", "--price", "6"]) == 0
    assert "Who could afford it" in capsys.readouterr().out


def test_cli_passes_money_rivals_and_kind(monkeypatch, capsys):
    seen = {}
    real = rv.review
    monkeypatch.setattr(rv, "review", lambda *a, **k: seen.update(k) or real(*a, **k))
    assert cli.main(["Lunches in Testland", "--backend", "demo", "--price", "120", "--currency", "local", "--rival-price", "100", "--times", "20"]) == 0
    assert (seen["currency"], seen["rival_price"], seen["kind"]) == ("local", 100.0, None)
    assert "What it is up against" in capsys.readouterr().out
