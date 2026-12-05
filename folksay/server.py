"""Local chat-style interface. Runs on 127.0.0.1 only. It keeps no log of requests;
model answers go to the same private on-disk cache the command line uses."""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import urllib.parse

from . import i18n, llm, prompts, report, review as rv, worldbank, zone, panel

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"}
STATIC = {"/": "index.html"}
for _p in WEB.rglob("*"):
    if _p.is_file() and _p.suffix in TYPES:
        STATIC["/" + _p.relative_to(WEB).as_posix()] = _p.relative_to(WEB).as_posix()


def _csp() -> str:
    tiles = urllib.parse.urlsplit(zone.endpoint("tile"))
    origin = f" {tiles.scheme}://{tiles.netloc}" if tiles.netloc else ""
    return (f"default-src 'self'; img-src 'self' data:{origin}; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")

MAX_BODY = 512 * 1024


def make_handler(port: int, backend_name, model):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        server_version = "folksay"

        def log_message(self, *args):  # ideas are private: no request log
            pass

        def _ok_host(self) -> bool:
            # blocks DNS-rebinding and cross-site requests from other pages in the browser
            if self.headers.get("Host") not in allowed_hosts:
                return False
            if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def _send(self, code, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", _csp())
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            if not self._ok_host():
                return self._json(403, {"error": "forbidden"})
            path = self.path.split("?", 1)[0]
            if path == "/api/info":
                try:
                    b = llm.pick_backend(backend_name, model)
                    info = {"backend": b.name, "model": b.model, "error": None,
                            "effort": getattr(b, "effort", ""), "can_set_effort": b.name == "claude", "depth": llm.pick_depth()}
                except llm.LLMError as exc:
                    info = {"backend": None, "model": None, "error": str(exc)}
                info["tiles"] = zone.endpoint("tile")
                info["modes"] = [{"id": m, "title": prompts.load_mode(m)["title"]} for m in ("idea", "name", "price")]
                return self._json(200, info)
            if path == "/i18n.js":  # built from folksay/lang, so the page and the report share one set of words
                js = "window.FOLKSAY_I18N = " + json.dumps(i18n.web_tables(), ensure_ascii=False) + ";"
                return self._send(200, js.encode("utf-8"), TYPES[".js"])
            rel = STATIC.get(path)
            if not rel:
                return self._json(404, {"error": "not found"})
            file = WEB / rel
            self._send(200, file.read_bytes(), TYPES[file.suffix])

        def _body(self):
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return None
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if not 0 < n <= MAX_BODY:
                return None
            try:
                data = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, RecursionError):
                return None
            return data if isinstance(data, dict) else None

        def do_POST(self):
            if not self._ok_host():
                return self._json(403, {"error": "forbidden"})
            data = self._body()
            if data is None:
                return self._json(400, {"error": "expected a JSON object"})
            if self.path == "/api/report":
                try:
                    return self._send(200, report.to_html(data).encode("utf-8"), "text/html; charset=utf-8")
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError, MemoryError):
                    return self._json(400, {"error": "not a folksay result"})
            if self.path != "/api/review":
                return self._json(404, {"error": "not found"})

            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            lock = threading.Lock()
            gone = threading.Event()  # set when the tab is closed, so the review stops spending

            def emit(kind, payload):
                line = json.dumps({"type": kind, "data": payload}, ensure_ascii=False) + "\n"
                with lock:
                    try:
                        self.wfile.write(line.encode("utf-8"))
                        self.wfile.flush()
                    except OSError:
                        gone.set()  # the browser tab was closed

            def s(key):
                v = data.get(key)
                return v.strip() if isinstance(v, str) and v.strip() else None

            def num(key):
                v = data.get(key)
                if isinstance(v, str):
                    try:
                        v = float(v.replace(",", "."))
                    except ValueError:
                        return None
                return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

            lang = i18n.pick(s("lang"))
            # an older page sent "experts": false to skip the specialists
            depth = llm.pick_depth(s("depth") or ("lean" if data.get("experts") is False else None))
            try:
                mode = s("mode") or "idea"
                result = rv.review(
                    s("text") or "",
                    mode=mode if mode in prompts.modes() else "idea",
                    countries=[s("country")] if s("country") else None,
                    zone=s("zone"),
                    competitors=s("competitors"),
                    use_osm=bool(data.get("osm")),
                    use_map=bool(data.get("map")),
                    experts=depth == "full",
                    quick=depth == "quick",
                    price=num("price"),
                    times=num("times") or 1,
                    currency="local" if s("currency") == "local" else "usd",
                    rival_price=num("rival_price"),
                    kind=s("kind"),
                    backend=llm.pick_backend(backend_name, model, s("effort")),
                    on_event=emit,
                    # an English page does not force English answers: like the command line, the
                    # people answer in the language the idea was written in
                    lang=lang if lang != "en" else None,
                    panel_size=20 if data.get("detailed") else 12,
                    where=s("where") if s("where") in panel.WHERE else "all",
                    crowd=100 if data.get("crowd") else 0,
                    cancelled=gone.is_set,
                )
                emit("result", result)
            except rv.NeedInfo as need:
                emit("need", {"field": need.field, "question": need.question})
            except rv.Cancelled:
                pass
            except rv.OutOfScope as exc:
                emit("error", {"message": i18n.tr(lang, "folksay only reviews business decisions.") + f" {exc}"})
            except (llm.LLMError, worldbank.DataError, zone.ZoneError, ValueError) as exc:
                emit("error", {"message": str(exc)})
            except Exception as exc:  # keep the stream well-formed whatever happens
                emit("error", {"message": f"Unexpected error: {type(exc).__name__}"})

    return Handler


def serve(port: int = 8642, open_browser: bool = True, backend_name=None, model=None) -> int:
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(port, backend_name, model))
    except OSError as exc:
        print(f"folksay: could not open port {port}: {exc}")
        return 1
    url = f"http://127.0.0.1:{port}/"
    print(f"folksay is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
    return 0
