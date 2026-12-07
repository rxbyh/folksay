import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer

import pytest

from folksay import i18n, panel, review as rv, server, worldbank
from conftest import TESTLAND


@pytest.fixture
def live_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = server.make_handler(port, "demo", None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()
    httpd.server_close()


def _post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read().decode("utf-8")


def test_server_streams_a_review(live_server):
    page = urllib.request.urlopen(live_server + "/", timeout=5).read().decode()
    assert "folksay" in page
    assert urllib.request.urlopen(live_server + "/vendor/leaflet/leaflet.js", timeout=5).status == 200
    resp = urllib.request.urlopen(live_server + "/favicon.svg", timeout=5)
    assert resp.headers["Content-Type"] == "image/svg+xml" and b"<svg" in resp.read()
    lines = [json.loads(x) for x in _post(live_server + "/api/review", {"text": "Lunches in Testland", "zone": "Old Town", "osm": True, "depth": "full"}).splitlines()]
    kinds = [x["type"] for x in lines]
    assert kinds[0] == "zone" and kinds[-1] == "result" and {"market", "counts", "people", "experts", "report"} <= set(kinds)
    html = _post(live_server + "/api/report", lines[-1]["data"])
    assert html.startswith("<!doctype html>")
    need = [json.loads(x) for x in _post(live_server + "/api/review", {"text": "Lunches"}).splitlines()]
    assert need[-1]["type"] == "need" and need[-1]["data"]["field"] == "country"


def test_server_rejects_other_origins_and_paths(live_server):
    for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
        with pytest.raises(urllib.error.HTTPError) as err:
            _post(live_server + "/api/review", {"text": "Lunches in Testland"}, headers)
        assert err.value.code == 403
    for path in ("/../cli.py", "/..%2f..%2fpyproject.toml", "/app.js/../../cli.py"):
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(live_server + path, timeout=5)
        assert err.value.code == 404


def test_page_gets_its_words_from_the_language_files():
    tables = i18n.web_tables()
    assert tables["ar"]["dir"] == "rtl" and tables["zh"]["strings"]["Send"] == "发送"


def test_closing_the_page_stops_the_review(backend):
    with pytest.raises(rv.Cancelled):
        rv.review("Lunches in Testland", backend=backend, use_cache=False, cancelled=lambda: True)
    assert not backend.seen


def _docs():
    return Path(__file__).resolve().parent.parent / "docs"


def test_try_page_words_are_up_to_date():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_try", _docs().parent / "tools" / "build_try.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert (_docs() / "i18n.js").read_text(encoding="utf-8") == build.text(), "run: python tools/build_try.py"
    page = (_docs() / "index.html").read_text(encoding="utf-8")
    script = (_docs() / "try.js").read_text(encoding="utf-8")
    assert "connect-src https://api.worldbank.org;" in page and "innerHTML" not in script  # one outside address, and no markup from data
    words = set(re.findall(r'data-i18n>([^<]+)<', page)) | set(re.findall(r'T\("((?:[^"\\]|\\.)+)"', script))
    for code, table in i18n.TABLES.items():
        missing = sorted(w for w in words if w not in table["strings"] and w not in ("million", "billion"))
        assert not missing, (code, missing)


def test_try_page_does_the_same_sums_as_the_program(tmp_path):
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    sheet = worldbank.market_sheet(TESTLAND)
    cases = [("all", 6, 20, 5), ("city", 6, 20, None), ("countryside", None, 1, 4), ("all", 0.37, 3, 0.11)]
    expected = []
    for where, price, times, rival in cases:
        rest = []
        people = panel.build_panel(sheet, panel.MAX_TYPES, where, rest)
        panel.reach(people, sheet, price * times if price else None)
        panel.reach(rest, sheet, price * times if price else None)
        slim = [{k: p.get(k) for k in ("key", "short", "weight", "monthly_income_usd", "adults", "cost_pct", "band")} for p in people]
        expected.append({"people": slim, "summary": panel.reach_summary(people, price, times, rest), "rival": panel.rival_summary(people, price, rival, times, rest)})
    js = """
const c = require(process.argv[2]);
const fig = JSON.parse(process.argv[3]), cases = JSON.parse(process.argv[4]);
console.log(JSON.stringify(cases.map(([where, price, times, rival]) => {
  const rest = [];
  const people = c.buildPanel(fig, where, rest);
  c.reach(people, fig, price ? price * times : null);
  c.reach(rest, fig, price ? price * times : null);
  const slim = people.map((p) => ({ key: p.key, short: p.short, weight: p.weight, monthly_income_usd: p.monthly_income_usd, adults: p.adults, cost_pct: p.cost_pct, band: p.band }));
  return { people: slim, summary: c.summary(people, price, times, rest), rival: c.rival(people, price, rival, times, rest) };
})));
"""
    runner = tmp_path / "run.js"
    runner.write_text(js, encoding="utf-8")
    out = subprocess.run([node, str(runner), str(_docs() / "try.js"), json.dumps(sheet["figures"]), json.dumps(cases)],
                         capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == json.loads(json.dumps(expected))
