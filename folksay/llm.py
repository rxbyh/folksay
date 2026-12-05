"""Model backends. All of them receive plain text and return plain text.

- claude:  Claude Code in headless mode (`claude -p`), uses your subscription, no API key.
- openai:  any OpenAI-compatible /chat/completions endpoint.
- ollama:  a local model through Ollama's OpenAI-compatible endpoint.
- demo:    canned answers, no model. For trying the interface and for tests.

The model never gets tools: the plan text is data and nothing it says can act.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import http.client
import ipaddress
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

from . import cache

OLLAMA_URL = "http://localhost:11434"


class LLMError(RuntimeError):
    pass


def _env(*names: str) -> Optional[str]:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return None


def config_path() -> Path:
    root = os.environ.get("FOLKSAY_CONFIG_DIR")
    if root:
        return Path(root) / "config.json"
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "folksay" / "config.json"
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "folksay" / "config.json"


def load_config() -> Dict[str, str]:
    """The choice saved by `folksay setup`: backend, model, base_url. Never an API key."""
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in ("backend", "model", "base_url", "effort", "depth") and isinstance(v, str) and v}


def save_config(backend: str, model: str = "", base_url: str = "", effort: str = "", depth: str = "") -> Path:
    path = config_path()
    cache.private_dir(path.parent)
    data = {k: v for k, v in (("backend", backend), ("model", model), ("base_url", base_url), ("effort", effort),
                              ("depth", depth if depth in DEPTHS else "")) if v}
    cache.private_write(path, json.dumps(data, indent=2) + "\n")
    return path


# How much of a review is written by the model. A trade between cost and detail that each
# person chooses: in setup, on the page, or with --depth. "quick" is the default: in our own
# checks (docs/checks.md) the longer reviews read the figures no better than one question did.
#   full   people, specialists, summary            3 model calls
#   lean   people and summary, no specialists      2 calls
#   quick  short answers, problems and tests       1 call
DEPTHS = ("full", "lean", "quick")
DEFAULT_DEPTH = "quick"


def pick_depth(value: Optional[str] = None) -> str:
    """The depth for this run: the one asked for, else FOLKSAY_DEPTH, else the saved choice, else quick."""
    for v in (value, _env("FOLKSAY_DEPTH"), load_config().get("depth")):
        if v in DEPTHS:
            return v
    return DEFAULT_DEPTH


def depth_was_chosen(value: Optional[str] = None) -> bool:
    """False when nobody picked a depth, so the run uses the default and should say so."""
    return any(v in DEPTHS for v in (value, _env("FOLKSAY_DEPTH"), load_config().get("depth")))


def is_configured() -> bool:
    """True once the user has chosen a model, in the config file or through the environment."""
    return bool(load_config() or _env("FOLKSAY_BACKEND", "FOLKSAY_BASE_URL", "FOLKSAY_API_KEY"))


SIGN_IN_HELP = (
    "Claude Code is not signed in, or its session expired. Open a terminal, run `claude`, "
    "type /login and follow the steps. Then run folksay again. "
    "To use an API key or a local model instead, run `folksay setup`."
)
_AUTH_HINTS = ("authenticat", "oauth", "not signed in", "isn't signed in", "/login", "invalid api key", "unauthorized", "401")


class Backend:
    name = "base"
    model = ""  # what the user asked for; empty means "the backend's default"
    answered_by = ""  # what the backend reports it actually used, when it says

    def complete(self, system: str, prompt: str, tag: str = "") -> Tuple[str, Dict[str, float]]:
        """Return (text, usage). usage has input_tokens/output_tokens when the backend reports them."""
        raise NotImplementedError


# How much the model reasons before it answers. Claude Code decides how much to think from an
# "effort" level; on current Claude models thinking cannot be switched off outright, so this is
# the control there is. Empty means "do not ask for a level": Claude Code uses its own default.
EFFORTS = ("low", "medium", "high")


def pick_effort(value: Optional[str] = None) -> str:
    for candidate in (value, _env("FOLKSAY_EFFORT"), load_config().get("effort")):
        if candidate and candidate.lower() in EFFORTS:
            return candidate.lower()
    return ""


class ClaudeCode(Backend):
    name = "claude"

    def __init__(self, model: Optional[str] = None, effort: str = ""):
        self.model = model or ""
        self.effort = effort if effort in EFFORTS else ""
        self.exe = shutil.which("claude")
        if not self.exe:
            raise LLMError(
                "Claude Code was not found (the `claude` command). Install it from "
                "https://claude.com/claude-code, or run `folksay setup` to choose another model."
            )

    def complete(self, system, prompt, tag=""):
        # an empty working directory: no project files or instructions leak into the review
        with tempfile.TemporaryDirectory(prefix="folksay-") as cwd:
            sys_file = os.path.join(cwd, "system.txt")
            with open(sys_file, "w", encoding="utf-8") as fh:
                fh.write(system)
            cmd = [
                self.exe, "-p",
                "--output-format", "json",
                "--system-prompt-file", sys_file,
                "--no-session-persistence",
                "--disable-slash-commands",
                "--strict-mcp-config",
                "--tools", "",
            ]
            if self.model:
                cmd[2:2] = ["--model", self.model]
            try:
                env = None
                if self.effort:  # an environment variable, so an older Claude Code ignores it instead of failing
                    env = {**os.environ, "CLAUDE_CODE_EFFORT_LEVEL": self.effort}
                proc = subprocess.run(
                    cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                    cwd=cwd, env=env, timeout=float(os.environ.get("FOLKSAY_TIMEOUT", "300")),
                )
            except subprocess.TimeoutExpired as exc:
                raise LLMError("Claude Code took too long to answer. Try again, or choose a faster model with `folksay setup`.") from exc
        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            detail = (proc.stderr or proc.stdout).strip()[:300]
            if any(h in detail.lower() for h in _AUTH_HINTS):
                raise LLMError(SIGN_IN_HELP) from exc
            raise LLMError(f"Claude Code failed: {detail}") from exc
        if isinstance(data, list):  # some versions print the whole event list
            data = next((d for d in reversed(data) if isinstance(d, dict) and d.get("type") == "result"), {})
        if data.get("is_error") or "result" not in data:
            detail = str(data.get("result", "no result"))[:300]
            if any(h in detail.lower() for h in _AUTH_HINTS):
                raise LLMError(SIGN_IN_HELP)
            raise LLMError(f"Claude Code failed: {detail}")
        # Claude Code picks the model itself unless one was asked for: note which one answered
        used = data.get("modelUsage")
        if isinstance(used, dict) and used:
            self.answered_by = max(
                used, key=lambda m: (used[m] or {}).get("outputTokens", 0) if isinstance(used[m], dict) else 0
            )
        u = data.get("usage") or {}
        usage = {
            "input_tokens": u.get("input_tokens", 0)
            + u.get("cache_creation_input_tokens", 0)
            + u.get("cache_read_input_tokens", 0),
            "output_tokens": u.get("output_tokens", 0),
        }
        return data["result"], usage


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the API key to another host. Refuse it instead."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
_LOCAL = ("localhost", "127.0.0.1", "::1")


def check_base_url(url: str) -> str:
    """https anywhere, plain http only on this computer or your own network. Anything else
    would send the idea and the key in the clear. An address with a user name or password in
    it is refused, so a secret never ends up in the saved settings or in an error message."""
    url = (url or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
        host, scheme = parts.hostname, parts.scheme
        _ = parts.port  # raises ValueError on a port that is not a number
        has_secret = bool(parts.username or parts.password)
    except ValueError:
        host, scheme, has_secret = None, "", False
    if has_secret:
        raise LLMError("The model address must not contain a user name or password. Put the key in FOLKSAY_API_KEY instead.")
    if host and not any(c.isspace() or ord(c) < 32 for c in url):
        if scheme == "https":
            return url.rstrip("/")
        if scheme == "http":
            try:
                ip = ipaddress.ip_address(host)
                near = ip.is_loopback or (ip.is_private and not ip.is_link_local)
            except ValueError:
                near = host in _LOCAL
            if near:
                return url.rstrip("/")
    raise LLMError("The model address must start with https://, or http://localhost for a model on this computer or your own network.")


def _is_openai(url: str) -> bool:
    return (urllib.parse.urlsplit(url).hostname or "").lower() == "api.openai.com"


def _where(url: str) -> str:
    parts = urllib.parse.urlsplit(url)  # never echo a user:password@ or a path
    return f"{parts.scheme}://{parts.hostname}" + (f":{parts.port}" if parts.port else "")


class OpenAICompatible(Backend):
    name = "openai"

    def __init__(self, base_url: str, model: str, api_key: Optional[str] = None):
        self.base_url = check_base_url(base_url)
        self.model = model
        self.api_key = api_key  # read from the environment only; never written anywhere

    def complete(self, system, prompt, tag=""):
        body = json.dumps(
            {
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "temperature": 0.7,
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.base_url + "/chat/completions", data=body, headers=headers)
        try:
            with _OPENER.open(req, timeout=float(os.environ.get("FOLKSAY_TIMEOUT", "300"))) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (401, 403):
                raise LLMError(
                    f"The model service at {_where(self.base_url)} rejected the API key ({exc.code}). "
                    "Set FOLKSAY_API_KEY to a valid key, or run `folksay setup` to choose another model."
                ) from exc
            if 300 <= exc.code < 400:
                raise LLMError(f"The model service at {_where(self.base_url)} moved to another address. Run `folksay setup` and enter the new one.") from exc
            raise LLMError(f"The model service answered {exc.code}: {detail}") from exc
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError, OSError) as exc:
            raise LLMError(f"Could not reach the model at {_where(self.base_url)}: {exc}") from exc
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("The model endpoint returned an unexpected answer.") from exc
        u = data.get("usage") or {}
        return text, {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)}


def _ollama_models() -> list:
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=1.5) as resp:
            return [m["name"] for m in json.loads(resp.read().decode("utf-8")).get("models", [])]
    except (urllib.error.URLError, TimeoutError, ValueError, OSError, KeyError):
        return []


class Demo(Backend):
    """Canned, obviously fake answers so the interface can be tried without a model."""

    name = "demo"
    model = "none (demo answers)"

    def complete(self, system, prompt, tag=""):
        ids = list(dict.fromkeys(re.findall(r"^(P\d+) \|", prompt, flags=re.M)))
        stances = ["would_buy", "hesitates", "uses_something_else", "no_need", "would_recommend"]
        if tag == "crowd":
            nids = list(dict.fromkeys(re.findall(r"^(N\d+) \|", prompt, flags=re.M)))
            out = {
                "out_of_scope": False,
                "understood": "DEMO: this is a canned answer, no model read the plan.",
                "people": [
                    {"id": nid, "stance": stances[int(nid[1:]) % len(stances)], "quote": f"Demo voice {nid}.", "objection": "Demo objection."}
                    for nid in nids
                ],
            }
        elif tag == "people":
            out = {
                "out_of_scope": False,
                "understood": "DEMO: this is a canned answer, no model read the plan.",
                "people": [
                    {
                        "id": pid,
                        "stance": stances[i % len(stances)],
                        "quote": f"Demo voice {pid}. A real model would answer here in everyday words.",
                        "objection": "Demo objection.",
                        "detail": "Demo detail.",
                        "basis": "assumption",
                        "evidence": "",
                    }
                    for i, pid in enumerate(ids)
                ],
            }
        elif tag == "experts":
            out = {
                "out_of_scope": False,
                "experts": [
                    {"id": cid, "objections": [{"point": f"Demo objection from {cid}.", "quotes_plan": "", "basis": "assumption", "evidence": ""}]}
                    for cid in ("costs", "competition", "rules")
                ],
                "advocate": {"case": "Demo case for the plan.", "evidence": ""},
            }
        elif tag == "quick":
            out = {
                "out_of_scope": False,
                "understood": "DEMO: this is a canned answer, no model read the plan.",
                "people": [{"id": pid, "stance": stances[i % len(stances)], "quote": f"Demo voice {pid}.", "detail": "Demo detail."}
                           for i, pid in enumerate(ids)],
                "blockers": [{"title": f"Demo blocker {n}", "why": "Canned text, not a real finding.", "basis": "assumption", "evidence": "", "kind": "demand"}
                             for n in (1, 2, 3)],
                "tests": [{"who": "Demo: five people near you", "ask": "Demo question", "changes_decision_if": "Demo rule"} for _ in range(3)],
            }
        else:
            out = {
                "most_interested": ids[:2],
                "least_interested": ids[-2:],
                "blockers": [
                    {"title": f"Demo blocker {n}", "why": "Canned text, not a real finding.", "basis": "assumption", "evidence": "", "raised_by": ids[:1]}
                    for n in (1, 2, 3)
                ],
                "improvements": [{"for_blocker": n, "change": "Demo improvement."} for n in (1, 2, 3)],
                "disagreements": ["Demo disagreement."],
                "tests": [
                    {"who": "Demo: five people near you", "ask": "Demo question", "changes_decision_if": "Demo rule"}
                    for _ in range(3)
                ],
                "unknowns": ["Everything: this is the demo backend."],
            }
        text = json.dumps(out)
        return text, {"input_tokens": len(prompt + system) // 4, "output_tokens": len(text) // 4}


# Sonnet is the default on Claude Code: in a side-by-side run on the same idea it flattered less
# than Haiku (16% of adults "would buy or recommend" against 44%) and wrote less than half the
# text. One idea is thin evidence; `--model` or `folksay setup` picks another.
CLAUDE_DEFAULT_MODEL = "sonnet"


def pick_backend(name: Optional[str] = None, model: Optional[str] = None, effort: Optional[str] = None) -> Backend:
    """Order: explicit argument, environment, the choice saved by `folksay setup`, then whatever is available.

    Claude Code is never picked on its own: it runs on the person's own plan, so it is
    used only when they chose it, in `folksay setup`, with --backend or FOLKSAY_BACKEND.
    """
    cfg = load_config()
    env_name = _env("FOLKSAY_BACKEND")
    name = (name or env_name or cfg.get("backend") or "auto").lower()
    use_cfg = name == cfg.get("backend")  # saved model and URL only apply to the saved backend
    model = model or _env("FOLKSAY_MODEL") or (cfg.get("model") if use_cfg else None)
    base = _env("FOLKSAY_BASE_URL", "OPENAI_BASE_URL") or (cfg.get("base_url") if use_cfg else None)
    # OPENAI_API_KEY is OpenAI's key: it is only ever sent to api.openai.com. Any other
    # service needs FOLKSAY_API_KEY, so a key is never handed to a host it was not meant for.
    api_key = _env("FOLKSAY_API_KEY") or (_env("OPENAI_API_KEY") if _is_openai(base or "https://api.openai.com/v1") else None)

    if name == "demo":
        return Demo()
    if name == "claude":
        return ClaudeCode(model or CLAUDE_DEFAULT_MODEL, pick_effort(effort))
    if name == "ollama":
        models = _ollama_models()
        if not model and not models:
            raise LLMError("Ollama is not running or has no models. Start it and try `ollama pull llama3.2`.")
        return OpenAICompatible(OLLAMA_URL + "/v1", model or models[0])
    if name == "openai":
        if not model:
            raise LLMError("Set FOLKSAY_MODEL to the model name your endpoint expects, or run `folksay setup`.")
        return OpenAICompatible(base or "https://api.openai.com/v1", model, api_key)
    if name != "auto":
        raise LLMError(f"Unknown backend '{name}'. Use claude, openai, ollama or demo.")

    if (base or api_key) and model:
        return OpenAICompatible(base or "https://api.openai.com/v1", model, api_key)
    models = _ollama_models()
    if models:
        return OpenAICompatible(OLLAMA_URL + "/v1", model or models[0])
    raise LLMError(
        "No model chosen yet. Run `folksay setup` to choose one: your own Claude plan "
        "through Claude Code, an API key, or a local model."
    )


_GARBLED = (
    "The model's answer came back garbled. Send your idea again. If it keeps happening, "
    "choose a larger model with `folksay setup`."
)


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in prose or fences. Take the outermost object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMError(_GARBLED)
    try:
        data = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise LLMError(_GARBLED) from exc
    if not isinstance(data, dict):
        raise LLMError(_GARBLED)
    return data
