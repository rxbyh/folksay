"""First-run question: which model should folksay use? The answer is saved once.

API keys are never asked for and never saved. They stay in an environment variable.
"""

from __future__ import annotations

import shutil
import sys
from typing import Callable, Optional

from . import llm

MENU = """
Which AI should write the answers?

  1) Claude: I pay for a Claude plan. Easiest if you have one. No API key.
     Use counts against your plan, under your agreement with Anthropic.
  2) Another AI service: I have a key from OpenAI or a similar service (pay per use).
  3) Free, on this computer, with Ollama. Your idea never leaves this computer.
     Needs a fairly recent computer and a download of about 2 GB.
"""


CLAUDE_NOTICE = """
Before you choose this:
  - folksay starts the Claude Code program installed on this computer, signed in
    with your own account. It never sees or stores your sign-in.
  - Every review is your own use of your own plan, under your agreement with
    Anthropic, and counts against your plan's limits or credits.
  - Use it for your own ideas. To run reviews for other people, use an API key.
  - folksay is an independent project. Anthropic did not make it and does not endorse it.
"""


CLAUDE_MODELS = """
Which Claude model? This is a trade between quality and how much of your plan a review uses.
  1) Sonnet. The default: in our one side-by-side test it flattered ideas less than Haiku.
  2) Haiku. Uses the least of your plan. Tends to be kinder to ideas.
  3) Opus. Uses the most of your plan.
"""

CLAUDE_EFFORT = """
How much should it think before it answers?
  1) Normal. Leaves Claude Code on its own setting. The default.
  2) Quick. Thinks less: faster and uses less of your plan. Answers may be shallower.
  3) Careful. Thinks more: slower and uses more of your plan.
You can change either choice for one run with --model and --effort, or on the page.
"""


DEPTH = """
How much should the AI write for each review? This is a trade between cost and detail.
  1) Full. Everyday people, three specialists and a summary: 3 requests to the AI.
  2) Without the specialists: 2 requests, roughly a third less than full.
  3) Quick. Short answers, three problems and three tests in 1 request: the cheapest,
     roughly 40% of a full review in the one run we measured. The default.
     You do not get the specialists, the suggested changes or where people disagreed.
Quick is the default because in our own checks the longer reviews read the figures no better
than a single question did (docs/checks.md). The savings are rough: one measurement for quick,
an estimate for the other. The table of who could afford your price is
worked out without the AI and is the same in all three.
You can change this for one run with --depth, or on the page.
"""


def interactive() -> bool:
    return bool(sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty())


def run(ask: Optional[Callable[[str], str]] = None, say: Callable[[str], None] = print) -> bool:
    """Ask, save, and say what to do next. Returns False if the user gave up."""
    ask = ask or input
    say(MENU)
    choice = ""
    for _ in range(3):
        choice = ask("Type 1, 2 or 3: ").strip()
        if choice in ("1", "2", "3"):
            break
    else:
        say("Nothing was saved.")
        return False

    if choice == "1":
        say(CLAUDE_NOTICE)
        if ask("Type yes to continue: ").strip().lower() not in ("yes", "y", "si", "sí"):
            say("Nothing was saved.")
            return False
        say(CLAUDE_MODELS)
        model = {"2": "haiku", "3": "opus"}.get(ask("Type 1, 2 or 3, or press Enter for 1: ").strip(), "")
        say(CLAUDE_EFFORT)
        effort = {"2": "low", "3": "high"}.get(ask("Type 1, 2 or 3, or press Enter for 1: ").strip(), "")
        path = llm.save_config("claude", model, effort=effort)
        if shutil.which("claude"):
            say("Saved. If folksay says you are not signed in, run `claude`, type /login, and try again.")
        else:
            say("Saved, but Claude Code is not installed yet. Get it at https://claude.com/claude-code, "
                "then run `claude` and type /login.")
    elif choice == "2":
        base = ask("Service address (press Enter for OpenAI): ").strip() or "https://api.openai.com/v1"
        try:
            base = llm.check_base_url(base)
        except llm.LLMError as exc:
            say(f"{exc} Nothing was saved.")
            return False
        model = ""
        for _ in range(3):
            model = ask("Model name, as the service writes it (for example gpt-4o-mini): ").strip()
            if model:
                break
        else:
            say("Nothing was saved.")
            return False
        path = llm.save_config("openai", model, base)
        say("Saved. folksay never stores API keys. Put yours in the FOLKSAY_API_KEY environment variable:")
        say('  Windows (PowerShell):  setx FOLKSAY_API_KEY "your-key"   then open a new terminal')
        say('  macOS or Linux:        export FOLKSAY_API_KEY="your-key"')
        say("                         To keep it after closing the terminal, add that line to ~/.zshrc or ~/.bashrc.")
    else:
        models = llm._ollama_models()
        if models:
            say("Models found in Ollama: " + ", ".join(models))
        else:
            say("Ollama is not running or has no models yet. Install it from https://ollama.com and run `ollama pull llama3.2`.")
        default = models[0] if models else "llama3.2"
        model = ask(f"Model name [{default}]: ").strip() or default
        path = llm.save_config("ollama", model)
        say("Saved.")
    say(DEPTH)
    depth = {"1": "full", "2": "lean"}.get(ask("Type 1, 2 or 3, or press Enter for 3: ").strip(), llm.DEFAULT_DEPTH)
    if depth:
        cfg = llm.load_config()
        path = llm.save_config(cfg.get("backend", ""), cfg.get("model", ""), cfg.get("base_url", ""), cfg.get("effort", ""), depth)
    say(f"Your choice is in {path}. Change it any time with `folksay setup`.\n")
    return True


def ensure() -> None:
    """Ask once, the first time folksay runs in a terminal with nothing chosen yet."""
    if not llm.is_configured() and interactive():
        run()
