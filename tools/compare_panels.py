"""Compare panel sizes and models on one idea.

    python tools/compare_panels.py "Healthy lunches for offices in Mexico City, 6 dollars each" \
        --run claude:haiku --run claude:sonnet --people 12 20

Add `--crowd 100` to also run the experimental crowd (100 individual people, ten per
call) next to the normal panels:

    python tools/compare_panels.py "your idea" --run claude:sonnet --people 12 --crowd 100

Each combination is one full review (three model calls, never cached), so the
example above makes 12 calls on your own plan. Results go to a table on screen
and to folksay-compare.json, with every review in full so the answers can be
read side by side. The numbers describe the text; they do not say which review
is right. Only testing with real people does that.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from folksay import llm, review as rv  # noqa: E402

YES = ("would_buy", "would_recommend")


def _words(text: str) -> set:
    return set(re.findall(r"[^\W\d_]{4,}", text.lower()))


def measure(result: dict, idea: str, seconds: float) -> dict:
    people, report, usage = result["people"], result["report"], result["usage"]
    quotes = [_words(p["quote"]) for p in people]
    pairs = [len(a & b) / len(a | b) for a, b in itertools.combinations(quotes, 2) if a | b]
    plan = idea.lower()
    quoted = sum(
        1 for b in report["blockers"]
        if any(q.strip().lower() in plan for q in re.findall(r"[\"“]([^\"”]{4,})[\"”]", b["why"]))
    )
    crowd = result.get("crowd")
    if crowd:
        yes = round(100 * sum(crowd["stances"].get(s, 0) for s in YES) / max(1, crowd["answered"]))
    else:
        yes = round(100 * sum(p["weight"] for p in people if p["stance"] in YES))
    return {
        "people": crowd["answered"] if crowd else len(people),
        "calls": usage["calls"],
        "seconds": round(seconds),
        "tokens_in": usage["input_tokens"],
        "tokens_out": usage["output_tokens"],
        "stances_used": len({p["stance"] for p in people}),
        "says_yes_pct": yes,
        "answers_alike_pct": round(100 * sum(pairs) / len(pairs)) if pairs else 0,
        "people_backed_by_data": sum(1 for p in people if p["basis"] == "data"),
        "blockers": len(report["blockers"]),
        "blockers_backed_by_data": sum(1 for b in report["blockers"] if b["basis"] == "data"),
        "blockers_quoting_the_plan": quoted,
        "tests": len(report["tests"]),
    }


COLUMNS = [
    ("people", "people"), ("calls", "calls"), ("seconds", "sec"), ("tokens_in", "tokens in"), ("tokens_out", "tokens out"),
    ("stances_used", "stances (of 5)"), ("says_yes_pct", "say yes %"), ("answers_alike_pct", "answers alike %"),
    ("blockers_backed_by_data", "blockers with data"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("idea")
    ap.add_argument("--run", action="append", required=True, metavar="BACKEND:MODEL",
                    help="for example claude:haiku, claude:sonnet, ollama:llama3.2. Repeat for each model")
    ap.add_argument("--people", type=int, nargs="+", default=[12, 20], help="panel sizes to compare (default: 12 20)")
    ap.add_argument("--crowd", type=int, nargs="*", default=[], metavar="N",
                    help="experimental: also run a crowd of N individual people for each model, for example --crowd 100")
    ap.add_argument("--max-tokens", type=int, default=None, help="token limit for each crowd run (default 120000)")
    ap.add_argument("--country", action="append")
    ap.add_argument("--zone")
    ap.add_argument("--competitors")
    ap.add_argument("-o", "--output", default="folksay-compare.json")
    a = ap.parse_args()
    if not a.crowd and any(w == "--crowd" for w in sys.argv[1:]):
        a.crowd = [100]  # `--crowd` with no number means the default size

    rows, full = [], []
    plan = [(spec, size, 0) for spec, size in itertools.product(a.run, a.people)]
    plan += [(spec, 20, n) for spec, n in itertools.product(a.run, a.crowd)]
    for spec, size, crowd in plan:
        backend_name, _, model = spec.partition(":")
        label = f"{spec} · crowd of {crowd}" if crowd else f"{spec} · {size}"
        print(f"running {label} ...", file=sys.stderr, flush=True)
        start = time.monotonic()
        try:
            result = rv.review(
                a.idea, countries=a.country, zone=a.zone, competitors=a.competitors,
                backend=llm.pick_backend(backend_name, model or None), use_cache=False, panel_size=size,
                crowd=crowd, token_budget=a.max_tokens,
            )
        except Exception as exc:  # one failed combination must not lose the others
            print(f"  failed: {exc}", file=sys.stderr)
            rows.append({"run": label, "error": str(exc)})
            continue
        m = {"run": label, **measure(result, a.idea, time.monotonic() - start)}
        rows.append(m)
        full.append({"run": label, "result": result})
        Path(a.output).write_text(json.dumps({"idea": a.idea, "rows": rows, "reviews": full}, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n| run | " + " | ".join(h for _, h in COLUMNS) + " |")
    print("| --- |" + " ---: |" * len(COLUMNS))
    for r in rows:
        if "error" in r:
            print(f"| {r['run']} | failed: {r['error'][:80]} |")
        else:
            print(f"| {r['run']} | " + " | ".join(str(r[k]) for k, _ in COLUMNS) + " |")
    print(f"\nFull answers saved to {a.output}")
    print("say yes %: share of adults whose person would buy or recommend. Very high is a sign of flattery.")
    if a.crowd:
        print("crowd rows: people = individual people who answered; say yes % counts individual answers. "
              "answers alike % compares one sample answer per kind of person.")
    print("answers alike %: how much the people repeat each other's words. Lower means more varied voices.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
