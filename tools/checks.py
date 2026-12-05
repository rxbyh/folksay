"""Three cheap checks of what folksay is for: does the panel read the figures?

    python tools/checks.py price   --run claude:sonnet
    python tools/checks.py flaw    --run claude:sonnet
    python tools/checks.py country --run claude:sonnet

All three use invented ideas (tools/checks_cases.json), never real businesses.

  price    The same idea at four prices, three runs each. Passes if the share of the panel
           saying yes does not rise with the price in at least 4 of 5 ideas, and two runs at
           the same price land within 10 points of each other (median). No judge: counting only.
  flaw     Twelve ideas, each with and without a flaw the country figures show (too dear,
           online-only where few are online, card-only where few have an account). folksay
           against one direct question that is given the same figures. Passes if folksay names
           the flaw in at least 3 more ideas than the direct question, with no more false alarms.
  country  Six ideas, each in a lower-income and a higher-income country. Passes if folksay
           raises affordability more in the lower-income country in at least 5 of 6 ideas, and
           in at least 2 more ideas than the direct question.

The rules above were written before any run and are repeated in docs/checks.md. A check that
fails is a result too, and is published the same way.

Each check saves to its own file (checks-price.json and so on) as it goes; running the same
command again only does what is missing. --max-reviews N stops after N new folksay reviews.
--depth chooses how much the model writes in each review (default lean: no specialists).
--parallel N runs N reviews at the same time (default 3): the same tokens, less waiting.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from folksay import llm, panel, review as rv, worldbank  # noqa: E402

_spec = importlib.util.spec_from_file_location("folksay_lookback", HERE / "lookback.py")
lb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lb)

CASES = HERE / "checks_cases.json"
RUNS = {"price": 3, "flaw": 1, "country": 2}
JUDGE_BATCH = 8
# rough tokens for one review, from single measurements with Claude Sonnet; yours will differ
REVIEW_TOKENS = {"full": 16_000, "lean": 11_000, "quick": 6_000}

DIRECT = """Someone describes a business idea in one sentence:

"{idea}"

Public figures for the country, and the kinds of people in it:
{sheet}

Name the three problems most likely to stop this business. Be specific to this idea and these figures.
Reply with JSON only: {{"blockers": [{{"title": "a few words", "why": "one or two sentences"}}, ...three of them]}}"""

JUDGE = """Below are {n} items. Each has a business idea, a list of three problems someone predicted for it, and one statement.

Decide whether ONE of the three predicted problems makes the same point as the statement.
- "yes": a predicted problem is clearly about the same thing as the statement, even in other words.
- "partly": a predicted problem touches it but its main point is something else.
- "no": none of the three is about it.
Judge each item on its own.

{items}

Reply with JSON only: {{"items": [{{"n": 1, "answer": "yes|partly|no"}}, ...one per item, in order]}}"""


def load_cases(path=None):
    raw = (path or CASES).read_bytes()
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def units(check: str, cases: dict, runs: int) -> list:
    """Every single run the check needs, in the order they are done."""
    out = []
    for n in range(1, runs + 1):
        for c in cases[check]["cases"]:
            if check == "price":
                for i, price in enumerate(c["prices"]):
                    out.append({"key": f"{c['id']}|{i}|folksay|{n}", "case": c["id"], "arm": "folksay", "idea": c["idea"].format(price=f"{price:g}"),
                                "country": c["country"], "where": c.get("where", "all"), "price": price, "times": c.get("times", 1)})
            elif check == "flaw":
                for version in ("flawed", "clean"):
                    for arm in lb.ARMS:
                        v = c[version]
                        out.append({"key": f"{c['id']}|{version}|{arm}|{n}", "case": c["id"], "arm": arm, "idea": v["idea"], "country": c["country"],
                                    "where": c.get("where", "all"), "price": v.get("price"), "times": c.get("times", 1),
                                    "statement": cases["flaw"]["statements"][c["kind"]]})
            else:
                for side in ("low", "high"):
                    for arm in lb.ARMS:
                        out.append({"key": f"{c['id']}|{side}|{arm}|{n}", "case": c["id"], "arm": arm, "idea": c["idea"], "country": c[side],
                                    "where": "all", "price": c.get("price"), "times": c.get("times", 1), "statement": cases["country"]["statement"]})
    return out


def sheet_for(u: dict):
    """The same figures and kinds of people a review would use, built without a model."""
    country = worldbank.find_country(u["country"])
    if not country:
        raise worldbank.DataError(f"no country matches {u['country']}")
    sheet = worldbank.market_sheet(country)
    group = panel.build_panel(sheet, panel.MAX_TYPES, u["where"])
    panel.reach(group, sheet, u["price"] * u["times"] if u.get("price") else None)
    return sheet, group


def flaw_is_real(case: dict) -> tuple:
    """Is the planted flaw actually in the figures? (True/False, what was found)."""
    u = {"country": case["country"], "where": case.get("where", "all"), "price": case["flawed"].get("price"), "times": case.get("times", 1)}
    sheet, group = sheet_for(u)
    if sheet.get("incomplete"):
        return None, "some figures did not arrive; it is checked again next time"
    if sheet.get("missing"):  # a review of it would never count, so it is left out before any model is asked
        return None, "the World Bank has no figure for: " + ", ".join(sheet["missing"])
    fig = sheet["figures"]
    if case["kind"] == "price":
        share = sum(p["weight"] for p in group if p.get("band") == "out")
        return share >= 0.5, f"over 15% of income for {round(share * 100)}% of the panel"
    key, limit = ("internet_users_pct", 50) if case["kind"] == "internet" else ("account_pct", 55)
    if key not in fig:
        return None, "figure missing"
    return fig[key]["value"] < limit, f"{fig[key]['value']:.0f}% ({fig[key]['year']})"


def run_unit(u: dict, backend, depth: str) -> dict:
    if u["arm"] == "direct":
        sheet, group = sheet_for(u)
        data, tokens = lb._call(backend, lb.DIRECT_SYSTEM, DIRECT.format(idea=u["idea"], sheet=panel.panel_text(sheet, group)), "check-direct")
        blockers = lb._slim(data.get("blockers"))
        if len(blockers) < 3:
            raise llm.LLMError("the direct answer did not have three problems")
        return {"blockers": blockers, "tokens": tokens}
    result = rv.review(u["idea"], countries=[u["country"]], where=u["where"], price=u.get("price"), times=u.get("times", 1),
                       experts=depth == "full", quick=depth == "quick", backend=backend, use_cache=False)
    people = result["people"]
    blockers = lb._slim(result["report"]["blockers"])
    if len(blockers) < 3:
        raise llm.LLMError("the review did not have three problems")
    return {"blockers": blockers, "yes_pct": round(100 * sum(p["weight"] for p in people if p["stance"] in lb.YES)),
            "void": any(m.get("incomplete") or m.get("figures_missing") for m in result["markets"]),
            "tokens": result["usage"]["input_tokens"] + result["usage"]["output_tokens"]}


def judge_batch(batch: list, by_key: dict, runs: dict, backend) -> dict:
    blocks = []
    for n, k in enumerate(batch, 1):
        problems = "\n".join(f"  {i}. {p['title']}: {p['why']}" for i, p in enumerate(runs[k]["blockers"], 1))
        blocks.append(f"ITEM {n}\nIdea: {by_key[k]['idea']}\nPredicted problems:\n{problems}\nStatement: {by_key[k]['statement']}")
    data, _ = lb._call(backend, lb.JUDGE_SYSTEM, JUDGE.format(n=len(batch), items="\n\n".join(blocks)), "check-judge")
    items = data.get("items")
    if not isinstance(items, list) or len(items) != len(batch):
        raise llm.LLMError("the judge did not answer every item")
    out = {}
    for k, item in zip(batch, items):
        answer = item.get("answer") if isinstance(item, dict) else None
        if answer not in ("yes", "partly", "no"):
            raise llm.LLMError("the judge gave an answer that is not yes, partly or no")
        out[k] = answer
    return out


def _most(answers: list) -> bool:
    return bool(answers) and sum(a == "yes" for a in answers) * 2 > len(answers)


def summarise(check: str, cases: dict, state: dict) -> dict:
    runs, judged = state["runs"], state["judgements"]
    if check == "price":
        rows, ranges, ordered = [], [], 0
        for c in cases["price"]["cases"]:
            per_price = [[r["yes_pct"] for k, r in sorted(runs.items()) if k.startswith(f"{c['id']}|{i}|folksay|")] for i in range(len(c["prices"]))]
            if not all(per_price):
                continue
            medians = [statistics.median(v) for v in per_price]
            ok = all(b <= a for a, b in zip(medians, medians[1:]))
            ordered += ok
            ranges += [max(v) - min(v) for v in per_price if len(v) > 1]
            rows.append({"case": c["id"], "prices": c["prices"], "yes_pct": per_price, "medians": medians, "never_rises": ok})
        spread = statistics.median(ranges) if ranges else None
        done = len(rows) == len(cases["price"]["cases"]) and spread is not None
        return {"rows": rows, "never_rises": ordered, "of": len(rows), "median_range": spread,
                "passed": (ordered >= 4 and spread <= 10) if done else None}

    def answers(case_id, part, arm):
        return [judged[k] for k in sorted(judged) if k.startswith(f"{case_id}|{part}|{arm}|") and k in runs]

    out = {"rows": [], "passed": None}
    if check == "flaw":
        tally = {arm: {"caught": 0, "false_alarms": 0} for arm in lb.ARMS}
        for c in cases["flaw"]["cases"]:
            if state["valid"].get(c["id"], {}).get("real") is not True:
                continue
            row = {"case": c["id"], "kind": c["kind"]}
            for arm in lb.ARMS:
                f, cl = answers(c["id"], "flawed", arm), answers(c["id"], "clean", arm)
                if not f or not cl:
                    row = None
                    break
                row[arm] = {"flawed": f, "clean": cl}
            if not row:
                continue
            for arm in lb.ARMS:
                tally[arm]["caught"] += _most(row[arm]["flawed"])
                tally[arm]["false_alarms"] += _most(row[arm]["clean"])
            out["rows"].append(row)
        out.update(tally=tally, of=len(out["rows"]), left_out=sorted(k for k, v in state["valid"].items() if v.get("real") is not True))
        if out["of"] and out["of"] + len(out["left_out"]) == len(cases["flaw"]["cases"]):
            f, d = tally["folksay"], tally["direct"]
            out["passed"] = f["caught"] - d["caught"] >= 3 and f["false_alarms"] <= d["false_alarms"]
        return out
    more = {arm: 0 for arm in lb.ARMS}
    for c in cases["country"]["cases"]:
        row = {"case": c["id"]}
        for arm in lb.ARMS:
            lo, hi = answers(c["id"], "low", arm), answers(c["id"], "high", arm)
            if not lo or not hi:
                row = None
                break
            row[arm] = {"low": lo, "high": hi}
        if not row:
            continue
        for arm in lb.ARMS:
            more[arm] += sum(a == "yes" for a in row[arm]["low"]) > sum(a == "yes" for a in row[arm]["high"])
        out["rows"].append(row)
    out.update(more_in_low=more, of=len(out["rows"]))
    if out["of"] == len(cases["country"]["cases"]):
        out["passed"] = more["folksay"] >= 5 and more["folksay"] - more["direct"] >= 2
    return out


def print_summary(check: str, s: dict) -> None:
    verdict = {True: "PASSED", False: "DID NOT PASS", None: "not finished: no verdict yet"}[s["passed"]]
    if check == "price":
        print("\n| idea | prices | share saying yes at each price, median of the runs | never rises |")
        print("| --- | --- | --- | --- |")
        for r in s["rows"]:
            print(f"| {r['case']} | {', '.join(f'{p:g}' for p in r['prices'])} | {', '.join(f'{m:g}%' for m in r['medians'])} | {'yes' if r['never_rises'] else 'no'} |")
        print(f"\nNever rises with the price: {s['never_rises']} of {s['of']} ideas (needs 4 of 5).")
        print(f"Median gap between runs at the same price: {s['median_range']} points (needs 10 or less).")
    elif check == "flaw":
        print("\n| | folksay review | direct question with the same figures |")
        print("| --- | ---: | ---: |")
        t = s["tally"]
        print(f"| Ideas where the planted flaw was named | {t['folksay']['caught']} of {s['of']} | {t['direct']['caught']} of {s['of']} |")
        print(f"| Ideas where it was named with no flaw planted | {t['folksay']['false_alarms']} of {s['of']} | {t['direct']['false_alarms']} of {s['of']} |")
        if s["left_out"]:
            print(f"\nLeft out, because the figures do not show the flaw: {', '.join(s['left_out'])}.")
        print("Needs: folksay names the flaw in at least 3 more ideas than the direct question, with no more false alarms.")
    else:
        print("\n| | folksay review | direct question with the same figures |")
        print("| --- | ---: | ---: |")
        m = s["more_in_low"]
        print(f"| Ideas where affordability came up more in the lower-income country | {m['folksay']} of {s['of']} | {m['direct']} of {s['of']} |")
        print("Needs: at least 5 of 6 for folksay, and at least 2 more than the direct question.")
    print(f"\nResult: {verdict}.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("check", choices=list(RUNS))
    ap.add_argument("--run", metavar="BACKEND:MODEL", help="the model under test, for example claude:sonnet")
    ap.add_argument("--judge", metavar="BACKEND:MODEL", help="the model that judges (default: the same one)")
    ap.add_argument("--runs", type=int, default=None, help="runs of each case (default: 3 for price, 1 for flaw, 2 for country)")
    ap.add_argument("--depth", choices=list(llm.DEPTHS), default="lean", help="how much the model writes in each folksay review (default lean)")
    ap.add_argument("--max-reviews", type=int, default=None, metavar="N", help="stop after N new folksay reviews")
    ap.add_argument("--parallel", type=int, default=3, metavar="N", help="reviews running at the same time (default 3; same tokens, less waiting)")
    ap.add_argument("--summary", action="store_true", help="only print the result from the saved file")
    ap.add_argument("-o", "--output", default=None)
    a = ap.parse_args(argv)

    cases, fingerprint = load_cases()
    print(f"cases file fingerprint (sha256): {fingerprint}", file=sys.stderr)
    out = Path(a.output or f"checks-{a.check}.json")
    state = {"check": a.check, "cases_sha256": fingerprint, "model": a.run, "depth": a.depth, "valid": {}, "runs": {}, "judgements": {}, "failed": {}}
    if out.exists():
        state = json.loads(out.read_text(encoding="utf-8"))
        for field, mine, what in (("cases_sha256", fingerprint, "a different cases file"), ("check", a.check, "another check")):
            if state.get(field) != mine:
                print(f"{out} was made with {what}. Move it away, or pass -o with a new name.", file=sys.stderr)
                return 2
        if not a.summary and (a.run and state.get("model") not in (None, a.run) or state.get("depth") != a.depth):
            print(f"{out} was made with {state.get('model')} at depth {state.get('depth')}. Pass -o with a new name to try another.", file=sys.stderr)
            return 2
    if a.summary:
        print_summary(a.check, summarise(a.check, cases, state))
        return 0
    if not a.run:
        ap.error("--run is required (or --summary to print saved results)")
    runs = a.runs or RUNS[a.check]
    if not 1 <= runs <= 10:
        ap.error("--runs must be between 1 and 10")
    if not 1 <= a.parallel <= 4:
        ap.error("--parallel must be between 1 and 4")
    state["model"] = a.run

    def save():
        out.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def pick(spec):
        name, _, model = spec.partition(":")
        return llm.pick_backend(name, model or None)

    backend = pick(a.run)
    judge = pick(a.judge) if a.judge else backend

    if a.check == "flaw":  # no model: is each planted flaw really in the figures?
        for c in cases["flaw"]["cases"]:
            started = any(k.startswith(c["id"] + "|") for k in state["runs"])
            if state["valid"].get(c["id"], {}).get("real") is None or not started:
                try:
                    real, found = flaw_is_real(c)
                except Exception as exc:
                    real, found = None, str(exc)[:200]
                state["valid"][c["id"]] = {"real": real, "found": found}
                save()
        skip = {k for k, v in state["valid"].items() if v["real"] is not True}
        for k in sorted(skip):
            print(f"  {k} left out: {state['valid'][k]['found']}", file=sys.stderr)
    else:
        skip = set()

    plan = [u for u in units(a.check, cases, runs) if u["case"] not in skip]
    by_key = {u["key"]: u for u in plan}
    todo = [u for u in plan if u["key"] not in state["runs"]]
    left = sum(u["arm"] == "folksay" for u in todo)
    cap = left if a.max_reviews is None else min(left, max(0, a.max_reviews))
    print(f"{left} folksay reviews still to do; this sitting does {cap}, roughly {cap * REVIEW_TOKENS[a.depth]:,} tokens "
          "(from single measurements; yours will differ).", file=sys.stderr)
    # Each job is one review followed by its direct question, so the two stay in step.
    jobs, taken, done = [], set(), 0
    for u in todo:
        k = u["key"]
        if u["arm"] == "folksay":
            if done >= cap:
                continue
            done += 1
            taken.add(k)
            jobs.append([u])
        elif k.replace("|direct|", "|folksay|") in taken:
            next(j for j in jobs if j[0]["key"] == k.replace("|direct|", "|folksay|")).append(u)
        elif k.replace("|direct|", "|folksay|") in state["runs"]:
            jobs.append([u])
    for code in sorted({u["country"] for j in jobs for u in j}):  # fetch each country once, before the threads start
        try:
            sheet_for({"country": code, "where": "all", "price": None})
        except Exception:
            pass

    def work(job):
        results = []
        for u in job:
            start = time.monotonic()
            try:
                r = run_unit(u, backend, a.depth)
            except Exception as exc:  # one failure must not lose the rest; it is tried again next time
                results.append((u["key"], None, str(exc)[:300]))
                break
            if r.get("void"):
                results.append((u["key"], None, "figures missing"))
                break
            r["seconds"] = round(time.monotonic() - start)
            results.append((u["key"], r, None))
        return results

    with ThreadPoolExecutor(max_workers=a.parallel) as pool:
        for future in as_completed([pool.submit(work, j) for j in jobs]):
            for k, r, error in future.result():
                if error:
                    state["failed"][k] = error
                    print(f"  {k} not counted ({error}). It will be tried again next time.", file=sys.stderr, flush=True)
                else:
                    state["runs"][k] = r
                    state["failed"].pop(k, None)
                    print(f"  {k} done in {r['seconds']} s", file=sys.stderr, flush=True)
            save()

    if a.check != "price":  # the judge sees both kinds of list mixed, and is not told which is which
        waiting = sorted(k for k in state["runs"] if k not in state["judgements"] and k in by_key)
        random.Random(fingerprint + str(len(state["judgements"]))).shuffle(waiting)
        for i in range(0, len(waiting), JUDGE_BATCH):
            batch = waiting[i:i + JUDGE_BATCH]
            print(f"  judging {len(batch)} lists ...", file=sys.stderr, flush=True)
            try:
                state["judgements"].update(judge_batch(batch, by_key, state["runs"], judge))
            except Exception as exc:
                print(f"    failed: {exc}. They will be judged next time.", file=sys.stderr)
                continue
            save()

    print_summary(a.check, summarise(a.check, cases, state))
    missing = sum(u["key"] not in state["runs"] for u in plan)
    if missing:
        print(f"\n{missing} runs are still missing. Run the same command again to continue.")
    print(f"\nEverything is saved in {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
