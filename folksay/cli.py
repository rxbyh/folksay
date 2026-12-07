"""Command line: `folksay "your idea in one sentence"`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, i18n, llm, panel, prompts, report, review as rv, setup, worldbank, zone

COMMANDS = ("compare", "web", "setup")


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("-m", "--mode", default="idea", choices=prompts.modes(), help="what to review (default: idea)")
    p.add_argument("-c", "--country", action="append", help="country name or ISO code; repeat for up to 3")
    p.add_argument("-z", "--zone", help="neighbourhood or city you want to serve")
    p.add_argument("--competitors", help="competitors you already know, in your own words")
    p.add_argument("--map", action="store_true", help="look the area up on OpenStreetMap (sends the place name to its public server)")
    p.add_argument("--osm", action="store_true", help="experimental: also count nearby businesses with OpenStreetMap")
    p.add_argument("--people", type=int, default=12, metavar="N", help="how many kinds of people at most: 4 to 20 (default 12). Above 12, income is split in fifths")
    p.add_argument("--where", choices=list(panel.WHERE), default="all",
                   help="who is on the panel (default all: the whole country). city or countryside asks only that half, "
                        "for an idea that can only reach one of them")
    p.add_argument("--crowd", type=int, nargs="?", const=100, default=0, metavar="N", help="experimental: ask N individual people (default 100), ten per model call, and count their answers")
    p.add_argument("--max-tokens", type=int, default=None, metavar="N", help="with --crowd: stop the crowd before using more than N tokens (default 120000)")
    p.add_argument("--price", type=float, metavar="AMOUNT", help="what one customer would pay each time, in US dollars unless you add --currency local. folksay then works out, "
                   "with no AI involved, what share of each kind of person's income that is and how many adults they are")
    p.add_argument("--times", type=float, default=1, metavar="N", help="with --price: how many times a month one customer would pay (default 1)")
    p.add_argument("--currency", choices=["usd", "local"], default="usd",
                   help="the money --price and --rival-price are in: usd (default) or local, the money of the country. Local prices are turned "
                        "into dollars with the World Bank's average official rate for the latest year, because incomes are in dollars")
    p.add_argument("--rival-price", type=float, metavar="AMOUNT", help="what competitors charge each time, in the same money as --price. "
                   "folksay shows how the two compare and who could afford each. No AI, and no business is named")
    p.add_argument("--kind", choices=list(zone.KINDS), default=None,
                   help="what sort of place your business is. With --zone, counts similar places near it on OpenStreetMap (turns --osm on)")
    p.add_argument("--depth", choices=list(llm.DEPTHS), default=None,
                   help="how much the AI writes: full = people, specialists and summary (3 model calls); lean = no specialists (2 calls); "
                        "quick = short answers, three problems and three tests (1 call, the cheapest). "
                        "Default: the one chosen in `folksay setup`, else quick")
    p.add_argument("--no-experts", action="store_true", help="same as --depth lean")
    p.add_argument("--backend", choices=["auto", "claude", "openai", "ollama", "demo"], default=None,
                   help="which AI to use for this run (default: the one chosen in `folksay setup`). demo gives canned answers")
    p.add_argument("--model", help="model name for the chosen backend")
    p.add_argument("--effort", choices=list(llm.EFFORTS), default=None,
                   help="with Claude Code: how much the model thinks before answering. low uses less of your plan, "
                        "high uses more (default: the one chosen in `folksay setup`, else Claude Code's own)")
    p.add_argument("--no-cache", action="store_true", help="always ask the model again")
    p.add_argument("--lang", choices=list(i18n.LANGS), default=None, help="language of the report headings and answers (default: headings in English, answers in the language of your idea)")


def _kwargs(a) -> dict:
    asked = a.depth or ("lean" if a.no_experts else None)
    depth = llm.pick_depth(asked)
    if not llm.depth_was_chosen(asked) and not getattr(a, "_told_depth", False):
        a._told_depth = True
        print("folksay: quick review (one request to the AI), the default. For specialists and suggested changes "
              "add --depth full, or choose once with `folksay setup`.", file=sys.stderr)
    return dict(
        mode=a.mode, countries=a.country, zone=a.zone, competitors=a.competitors, use_osm=a.osm or bool(a.kind), use_map=a.map,  # --kind turns --osm on, as its help says
        experts=depth == "full", quick=depth == "quick", price=a.price, times=a.times, currency=a.currency, rival_price=a.rival_price, kind=a.kind, backend=llm.pick_backend(a.backend, a.model, a.effort), use_cache=not a.no_cache,
        lang=a.lang, panel_size=a.people, where=a.where, crowd=a.crowd, token_budget=a.max_tokens,
    )


def _run(fn, text_args, a):
    """Run a review, asking for the one thing we cannot guess: the country."""
    while True:
        try:
            return fn(*text_args, **_kwargs(a))
        except rv.NeedInfo as need:
            if need.field != "country" or not sys.stdin.isatty():
                raise SystemExit(f"folksay: {need.question} (use --country)")
            a.country = [input(need.question + " ").strip()]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["web"]  # plain `folksay` opens the page: the easiest way in
    for i, word in enumerate(argv):  # `--crowd "my idea"` means a crowd of the default size
        if word == "--crowd" and (i + 1 == len(argv) or not argv[i + 1].lstrip("-").isdigit()):
            argv[i] = "--crowd=100"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = argv[0] if argv and argv[0] in COMMANDS else "review"
    if cmd != "review":
        argv = argv[1:]
    p = argparse.ArgumentParser(
        prog="folksay" if cmd == "review" else f"folksay {cmd}",
        description="A panel of everyday people, built from public data, tells you what they think of your business idea.",
        epilog="Other commands: folksay web (chat interface) · folksay compare \"version A\" \"version B\" · "
               "folksay setup (choose the model)",
    )
    p.add_argument("--version", action="version", version=f"folksay {__version__}")
    if cmd == "setup":
        p.description = "Choose which model folksay uses: your Claude subscription, an API key or a local model."
        p.parse_args(argv)
        try:
            return 0 if setup.run() else 1
        except (EOFError, KeyboardInterrupt):
            print("\nNothing was saved.")
            return 1
    if cmd == "web":
        p.add_argument("--port", type=int, default=8642)
        p.add_argument("--no-browser", action="store_true")
        p.add_argument("--backend", choices=["auto", "claude", "openai", "ollama", "demo"], default=None)
        p.add_argument("--model")
        a = p.parse_args(argv)
        try:
            if not a.backend:
                setup.ensure()
        except (EOFError, KeyboardInterrupt):
            print("\nNothing was saved.")
            return 1
        from . import server

        return server.serve(a.port, not a.no_browser, a.backend, a.model)
    if cmd == "compare":
        p.add_argument("a", help="first version, in one sentence")
        p.add_argument("b", help="second version")
    else:
        p.add_argument("idea", help="your idea in one sentence, as you would tell a friend")
        p.add_argument("-o", "--output", help="write the report to this file (.md, .html or .json)")
        p.add_argument("--json", action="store_true", help="print the raw result as JSON")
    _common(p)
    a = p.parse_args(argv)

    try:
        if not a.backend:
            setup.ensure()
        if cmd == "compare":
            out = _run(rv.compare, (a.a, a.b), a)
            print(f"{out['unchanged']} people types kept their position. {len(out['changed'])} changed:\n")
            for ch in out["changed"]:
                print(f"- {ch['label']} ({ch['country']}, ~{ch['weight'] * 100:.0f}% of adults): "
                      f"{report.STANCE_LABEL[ch['a']]} -> {report.STANCE_LABEL[ch['b']]}")
                print(f"    A: “{ch['quote_a']}”\n    B: “{ch['quote_b']}”")
            for name, res in (("A", out["a"]), ("B", out["b"])):
                print(f"\nWhat can stop version {name}:")
                for i, b in enumerate(res["report"]["blockers"], 1):
                    print(f"  {i}. {b['title']}. {b['why']}")
            print("\n" + report.DISCLAIMER)
            return 0
        result = _run(rv.review, (a.idea,), a)
    except rv.OutOfScope as exc:
        print(f"folksay only reviews business decisions. {exc}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt, rv.Cancelled):
        print("\nStopped.", file=sys.stderr)
        return 1
    except (llm.LLMError, worldbank.DataError, zone.ZoneError, ValueError) as exc:
        print(f"folksay: {exc}", file=sys.stderr)
        return 1

    if a.output:
        path = Path(a.output)
        if path.suffix == ".html":
            body = report.to_html(result)
        elif path.suffix == ".json":
            body = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            body = report.to_markdown(result)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        except OSError as exc:
            print(f"folksay: could not write {path}: {exc}", file=sys.stderr)
            return 1
        print(f"Report written to {path}")
    elif a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(report.to_markdown(result))
    return 0
