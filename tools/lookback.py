"""Look back at real businesses: does a folksay review name what closed them?

    python tools/lookback.py --run claude:sonnet

Twenty real businesses, described in one sentence each as they looked at launch, with no
names (tools/lookback_cases.json). Ten have since closed, each for a reason that is on
public record; ten are still running. For every case this script:

  1. asks the model whether it recognises the business (one short call);
  2. runs a full folksay review, three times, never cached;
  3. asks the same model directly "what are the three problems most likely to stop
     this?", three times, with no panel and no figures;
  4. hands every list of three problems to a judge that does not know which of the
     two wrote it or how the business ended, and asks whether the list names
     (a) the real reason, and (b) a reason borrowed from an unrelated case.

It then prints how often each of the two named the real reason, how often it named the
borrowed one (the rate you would get by listing the usual worries), and how often it
named the closed business's reason for the similar business that is still running.

It is long: about 60 reviews, roughly a million tokens on your own plan. It can be done
in pieces. Everything is saved to lookback-results.json as it goes, and running the same
command again only does what is missing:

    python tools/lookback.py --run claude:sonnet --max-reviews 20     # a third now
    python tools/lookback.py --run claude:sonnet --max-reviews 20     # another third later
    python tools/lookback.py --summary                                # just print the table

What this can and cannot show is written down, before any run, in docs/lookback.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from folksay import llm, review as rv  # noqa: E402

CASES = Path(__file__).resolve().parent / "lookback_cases.json"
ARMS = ("folksay", "direct")
YES = ("would_buy", "would_recommend")
JUDGE_BATCH = 8
REVIEW_TOKENS = 16_000  # one review, measured once with Sonnet on a 9-type panel; yours will differ

DIRECT_SYSTEM = "You are an experienced, candid critic of small business ideas. You answer only with JSON."
DIRECT = """Someone describes a business idea in one sentence:

"{idea}"

Name the three problems most likely to stop this business. Be specific to this idea.
Reply with JSON only: {{"blockers": [{{"title": "a few words", "why": "one or two sentences"}}, ...three of them]}}"""

RECOGNISE_SYSTEM = "You answer only with JSON."
RECOGNISE = """Here is a one-sentence description of a business:

"{idea}"

Do you recognise a specific real company that this describes? Do not guess to please: say no if you are not confident.
Reply with JSON only: {{"recognised": true or false, "name": "the company, or empty", "status": "operating", "closed" or "unknown", "what_you_know": "one sentence, or empty"}}"""

JUDGE_SYSTEM = "You are a strict, literal judge. You answer only with JSON."
JUDGE = """Below are {n} items. Each has a business idea, a list of three problems someone predicted for it, and two statements, A and B.

For each statement decide whether ONE of the three predicted problems names the same underlying problem as the statement.
- "yes": a predicted problem is clearly about the same thing as the statement, even in other words.
- "partly": a predicted problem touches it but its main point is something else.
- "no": none of the three is about it.
A problem that merely could lead to the statement, or shares a general theme such as "money" or "competition" without the same specific point, is "no". Judge each item on its own.

{items}

Reply with JSON only: {{"items": [{{"n": 1, "a": "yes|partly|no", "b": "yes|partly|no"}}, ...one per item, in order]}}"""


def load_cases(path=None):
    raw = (path or CASES).read_bytes()
    data = json.loads(raw.decode("utf-8"))
    cases = data["cases"]
    closed = [c for c in cases if c["outcome"] == "closed"]
    by_pair = {c["pair"]: c for c in closed}
    for i, c in enumerate(closed):
        c["real"] = c["cause"]
        c["borrowed"] = closed[(i + 3) % len(closed)]["cause"]  # an unrelated case's reason
    for c in cases:
        if c["outcome"] != "closed":  # still running: test it against its closed twin's reason
            c["real"] = by_pair[c["pair"]]["cause"]
            c["borrowed"] = by_pair[c["pair"]]["borrowed"]
    # line endings differ between systems; the fingerprint must not
    return cases, hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def key(case_id: str, arm: str, run: int) -> str:
    return f"{case_id}|{arm}|{run}"


def _slim(blockers) -> list:
    out = []
    for b in blockers if isinstance(blockers, list) else []:
        if isinstance(b, dict):
            out.append({"title": " ".join(str(b.get("title") or "").split())[:200],
                        "why": " ".join(str(b.get("why") or "").split())[:500]})
    return out[:3]


def run_folksay(case: dict, backend) -> dict:
    result = rv.review(case["idea"], countries=[case["country"]], where=case.get("where", "all"),
                       backend=backend, use_cache=False)
    incomplete = any(m.get("incomplete") or m.get("figures_missing") for m in result["markets"])
    people = result["people"]
    return {
        "blockers": _slim(result["report"]["blockers"]),
        "kinds": [b.get("kind", "") for b in result["report"]["blockers"]],
        "yes_pct": round(100 * sum(p["weight"] for p in people if p["stance"] in YES)),
        "people": len(people),
        "void": incomplete,  # a panel built on missing figures is not a fair run: it is done again
        "warnings": result["warnings"],
        "tokens": result["usage"]["input_tokens"] + result["usage"]["output_tokens"],
        "model": result["backend"]["model"],
    }


def _call(backend, system: str, prompt: str, tag: str):
    text, usage = backend.complete(system, prompt, tag=tag)
    tokens = int((usage or {}).get("input_tokens", 0) + (usage or {}).get("output_tokens", 0))
    return llm.parse_json(text), tokens


def run_direct(case: dict, backend) -> dict:
    data, tokens = _call(backend, DIRECT_SYSTEM, DIRECT.format(idea=case["idea"]), "lookback-direct")
    blockers = _slim(data.get("blockers"))
    if len(blockers) < 3:
        raise llm.LLMError("the direct answer did not have three problems")
    return {"blockers": blockers, "tokens": tokens}


def run_recognise(case: dict, backend) -> dict:
    data, tokens = _call(backend, RECOGNISE_SYSTEM, RECOGNISE.format(idea=case["idea"]), "lookback-recognise")
    status = data.get("status") if data.get("status") in ("operating", "closed", "unknown") else "unknown"
    return {"recognised": data.get("recognised") is True, "name": str(data.get("name") or "")[:80], "status": status,
            "what_you_know": " ".join(str(data.get("what_you_know") or "").split())[:300], "tokens": tokens}


def judge_batch(batch: list, cases: dict, runs: dict, backend, rng: random.Random) -> dict:
    """batch: run keys. Returns {key: {"real": verdict, "borrowed": verdict}}."""
    blocks, order = [], []
    for n, k in enumerate(batch, 1):
        case = cases[k.split("|")[0]]
        flip = rng.random() < 0.5  # which of the two statements comes first is random
        a, b = (case["borrowed"], case["real"]) if flip else (case["real"], case["borrowed"])
        order.append(flip)
        problems = "\n".join(f"  {i}. {p['title']}: {p['why']}" for i, p in enumerate(runs[k]["blockers"], 1))
        blocks.append(f"ITEM {n}\nIdea: {case['idea']}\nPredicted problems:\n{problems}\nStatement A: {a}\nStatement B: {b}")
    data, tokens = _call(backend, JUDGE_SYSTEM, JUDGE.format(n=len(batch), items="\n\n".join(blocks)), "lookback-judge")
    items = data.get("items")
    if not isinstance(items, list) or len(items) != len(batch):
        raise llm.LLMError("the judge did not answer every item")
    out = {}
    for k, flip, item in zip(batch, order, items):
        a, b = (item.get("a"), item.get("b")) if isinstance(item, dict) else (None, None)
        if a not in ("yes", "partly", "no") or b not in ("yes", "partly", "no"):
            raise llm.LLMError("the judge gave an answer that is not yes, partly or no")
        out[k] = {"real": b, "borrowed": a} if flip else {"real": a, "borrowed": b}
    out["_tokens"] = tokens
    return out


def _rate(verdicts: list) -> str:
    if not verdicts:
        return "-"
    return f"{round(100 * sum(v == 'yes' for v in verdicts) / len(verdicts))}% ({sum(v == 'yes' for v in verdicts)}/{len(verdicts)})"


def summarise(cases: list, state: dict, skip: set = frozenset()) -> dict:
    """Counts only what has been judged. skip: case ids to leave out (recognised ones)."""
    runs, judged = state["runs"], state["judgements"]
    out = {}
    for arm in ARMS:
        real, twin, borrowed, hit_cases, stable, counted = [], [], [], 0, 0, 0
        for c in cases:
            if c["id"] in skip:
                continue
            mine = [judged[k] for k in sorted(judged) if k.startswith(f"{c['id']}|{arm}|") and k in runs]
            if not mine:
                continue
            verdicts = [j["real"] for j in mine]
            borrowed += [j["borrowed"] for j in mine]
            (real if c["outcome"] == "closed" else twin).extend(verdicts)
            counted += 1
            stable += len(set(v == "yes" for v in verdicts)) == 1
            if c["outcome"] == "closed" and sum(v == "yes" for v in verdicts) * 2 > len(verdicts):
                hit_cases += 1
        out[arm] = {"real": real, "twin": twin, "borrowed": borrowed, "hit_cases": hit_cases,
                    "closed_cases": len({c["id"] for c in cases if c["outcome"] == "closed" and c["id"] not in skip
                                         and any(k.startswith(f"{c['id']}|{arm}|") for k in judged)}),
                    "stable": stable, "cases": counted}
    yes = {"closed": [], "running": []}
    for c in cases:
        if c["id"] in skip:
            continue
        yes[c["outcome"]] += [r["yes_pct"] for k, r in runs.items() if k.startswith(f"{c['id']}|folksay|")]
    out["yes"] = {o: (round(sum(v) / len(v)) if v else None) for o, v in yes.items()}
    return out


def print_summary(cases: list, state: dict) -> None:
    def table(title, s):
        print(f"\n{title}\n")
        print("| | folksay review | direct question |")
        print("| --- | ---: | ---: |")
        rows = [
            ("Closed: lists that name the real reason", lambda a: _rate(s[a]["real"])),
            ("Closed: businesses where most runs name it", lambda a: f"{s[a]['hit_cases']} of {s[a]['closed_cases']}"),
            ("Still running: lists that name the closed twin's reason", lambda a: _rate(s[a]["twin"])),
            ("All: lists that name the borrowed reason", lambda a: _rate(s[a]["borrowed"])),
            ("Businesses where every run agrees", lambda a: f"{s[a]['stable']} of {s[a]['cases']}"),
        ]
        for label, fn in rows:
            print(f"| {label} | {fn('folksay')} | {fn('direct')} |")
        y = s["yes"]
        if y["closed"] is not None or y["running"] is not None:
            print(f"\nfolksay panel, share saying yes: closed businesses {y['closed']}%, still running {y['running']}%.")

    table("All cases judged so far", summarise(cases, state))
    known = {cid for cid, r in state["recognition"].items() if r.get("recognised")}
    if known:
        print(f"\nThe model said it recognised {len(known)} of {len(state['recognition'])} businesses: {', '.join(sorted(known))}. "
              "Check lookback-results.json: a name it gives may be the wrong company.")
        table("Leaving out the businesses the model said it recognised", summarise(cases, state, known))
    print("\nHow to read it: naming the real reason only counts for something if it happens more often than naming the "
          "borrowed reason, and more often than for the twin that is still running. With ten closed businesses, a gap of "
          "one or two is chance. See docs/lookback.md.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", metavar="BACKEND:MODEL", help="the model under test, for example claude:sonnet")
    ap.add_argument("--judge", metavar="BACKEND:MODEL", help="the model that judges (default: the same one)")
    ap.add_argument("--runs", type=int, default=3, help="reviews per business (default 3)")
    ap.add_argument("--cases", nargs="+", metavar="ID", help="only these cases, for example c01 c02")
    ap.add_argument("--max-reviews", type=int, default=None, metavar="N",
                    help="stop after N new folksay reviews, to spread the test over several sittings")
    ap.add_argument("--summary", action="store_true", help="only print the table from the saved results")
    ap.add_argument("-o", "--output", default="lookback-results.json")
    a = ap.parse_args(argv)

    cases, fingerprint = load_cases()
    print(f"cases file fingerprint (sha256): {fingerprint}", file=sys.stderr)
    out = Path(a.output)
    state = {"cases_sha256": fingerprint, "model": a.run, "recognition": {}, "runs": {}, "judgements": {}, "failed": {}}
    if out.exists():
        state = json.loads(out.read_text(encoding="utf-8"))
        if state.get("cases_sha256") != fingerprint:
            print(f"{out} was made with a different cases file. Move it away, or pass -o with a new name.", file=sys.stderr)
            return 2
        if a.run and state.get("model") and state["model"] != a.run:
            print(f"{out} was made with {state['model']}, not {a.run}. Pass -o with a new name to test another model.", file=sys.stderr)
            return 2
    if a.summary:
        print_summary(cases, state)
        return 0
    if not a.run:
        ap.error("--run is required (or --summary to print saved results)")
    if not 1 <= a.runs <= 10:
        ap.error("--runs must be between 1 and 10")
    chosen = [c for c in cases if not a.cases or c["id"] in a.cases]
    if not chosen:
        ap.error("no case has that id")
    state["model"] = a.run

    def save():
        out.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def pick(spec):
        name, _, model = spec.partition(":")
        return llm.pick_backend(name, model or None)

    backend = pick(a.run)
    judge = pick(a.judge) if a.judge else backend
    todo = [(c, arm, n) for n in range(1, a.runs + 1) for c in chosen for arm in ARMS
            if key(c["id"], arm, n) not in state["runs"]]
    reviews_left = sum(1 for _, arm, _ in todo if arm == "folksay")
    cap = reviews_left if a.max_reviews is None else min(reviews_left, max(0, a.max_reviews))
    print(f"{reviews_left} folksay reviews still to do; this sitting does {cap}, roughly {cap * REVIEW_TOKENS:,} tokens "
          "(one earlier measurement; yours will differ).", file=sys.stderr)

    for c in chosen:
        if c["id"] not in state["recognition"]:
            try:
                state["recognition"][c["id"]] = run_recognise(c, backend)
                save()
            except Exception as exc:  # the check is a help, not a condition
                print(f"  recognition check failed for {c['id']}: {exc}", file=sys.stderr)

    done_reviews = 0
    for c, arm, n in todo:
        k = key(c["id"], arm, n)
        if arm == "folksay":
            if done_reviews >= cap:
                continue
            done_reviews += 1
        elif key(c["id"], "folksay", n) not in state["runs"]:
            continue  # keep the two in step: the direct question follows its review
        print(f"  {k} ...", file=sys.stderr, flush=True)
        start = time.monotonic()
        try:
            r = run_folksay(c, backend) if arm == "folksay" else run_direct(c, backend)
        except Exception as exc:  # one failure must not lose the rest; it is tried again next time
            state["failed"][k] = str(exc)[:300]
            print(f"    failed: {exc}", file=sys.stderr)
            save()
            continue
        if r.get("void"):
            state["failed"][k] = "figures missing: " + "; ".join(r["warnings"])[:300]
            print("    not counted: the country figures were incomplete. It will be tried again next time.", file=sys.stderr)
            save()
            continue
        if len(r["blockers"]) < 3:
            state["failed"][k] = "fewer than three problems"
            save()
            continue
        r["seconds"] = round(time.monotonic() - start)
        state["runs"][k] = r
        state["failed"].pop(k, None)
        save()

    # the judge sees both kinds of list mixed together, in an order fixed by the cases file
    waiting = sorted(k for k in state["runs"] if k not in state["judgements"])
    rng = random.Random(fingerprint + str(len(state["judgements"])))
    rng.shuffle(waiting)
    by_id = {c["id"]: c for c in cases}
    for i in range(0, len(waiting), JUDGE_BATCH):
        batch = waiting[i:i + JUDGE_BATCH]
        print(f"  judging {len(batch)} lists ...", file=sys.stderr, flush=True)
        try:
            verdicts = judge_batch(batch, by_id, state["runs"], judge, rng)
        except Exception as exc:
            print(f"    failed: {exc}. They will be judged next time.", file=sys.stderr)
            continue
        verdicts.pop("_tokens", None)
        state["judgements"].update(verdicts)
        save()

    print_summary(cases, state)
    left = sum(1 for n in range(1, a.runs + 1) for c in chosen for arm in ARMS if key(c["id"], arm, n) not in state["runs"])
    if left:
        print(f"\n{left} runs are still missing. Run the same command again to continue.")
    print(f"\nEverything is saved in {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
