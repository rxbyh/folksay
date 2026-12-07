"""Build the panel of everyday people from a market sheet.

People types are defined by figures (age band, city or countryside, income
tier), never by character traits attributed to a nationality. Each type carries
the share of the adult population it stands for.

Simplification, stated in every report: shares are multiplied as if age, place
and income were independent, which they are not. Treat weights as rough.
"""

from __future__ import annotations

import re
from typing import List, Optional

AGES = [("working", "15–64"), ("senior", "65+")]
PLACES = [("urban", "city"), ("rural", "countryside")]
# (id, label, share of people, quintile keys)
TIERS = [
    ("low", "lower income (bottom 40%)", 0.40, ("income_share_q1", "income_share_q2")),
    ("middle", "middle income (middle 40%)", 0.40, ("income_share_q3", "income_share_q4")),
    ("high", "higher income (top 20%)", 0.20, ("income_share_q5",)),
]
# short everyday names, used wherever a report would otherwise show an id like "P3"
# Finer panel: one tier per fifth of the population, from the same World Bank income shares.
FIFTHS = [
    ("q1", "income in the poorest fifth", 0.20, ("income_share_q1",)),
    ("q2", "income in the second fifth", 0.20, ("income_share_q2",)),
    ("q3", "income in the middle fifth", 0.20, ("income_share_q3",)),
    ("q4", "income in the fourth fifth", 0.20, ("income_share_q4",)),
    ("q5", "income in the richest fifth", 0.20, ("income_share_q5",)),
]
SHORT_TIER = {"low": "lower-income", "middle": "middle-income", "high": "higher-income",
              "q1": "poorest-fifth", "q2": "second-fifth", "q3": "middle-fifth", "q4": "fourth-fifth", "q5": "richest-fifth"}
SHORT_PLACE = {"urban": "city", "rural": "rural"}
SHORT_AGE = {"working": "adults", "senior": "over-65s", "adult": "adults"}
MAX_TYPES = 12  # default panel
MAX_DETAILED = 20  # the most the public figures can tell apart
MIN_WEIGHT = 0.01


def _val(sheet: dict, key: str) -> Optional[float]:
    fig = sheet["figures"].get(key)
    return fig["value"] if fig else None


def short_label(key: str) -> str:
    """'urban-working-low' -> 'lower-income city adults'."""
    place, age, tier = (key.split("-") + ["", "", ""])[:3]
    words = [SHORT_TIER.get(tier, ""), SHORT_PLACE.get(place, ""), SHORT_AGE.get(age, "adults")]
    return " ".join(w for w in words if w)


def readable(text: str, people: List[dict]) -> str:
    """Swap people ids the model wrote (P1, P2...) for their short names."""
    names = {p["id"]: p.get("short") or p["label"] for p in people}

    def swap(m):
        name = names.get(m.group(0))
        if not name:
            return m.group(0)
        start = m.start() == 0 or text[: m.start()].rstrip()[-1:] in ".!?:"
        return name[0].upper() + name[1:] if start else name

    return re.sub(r"(?<![A-Za-z0-9])P\d{1,2}(?![A-Za-z0-9])", swap, text or "")


WHERE = ("all", "city", "countryside")


def build_panel(sheet: dict, size: int = MAX_TYPES, where: str = "all", rest: Optional[List[dict]] = None) -> List[dict]:
    """Up to `size` people types, largest share of adults first.

    Each weight is the type's real share of the adults in scope. Types that do not fit in
    the panel are not asked, but they are still people: pass a list as `rest` to receive
    them, so that head counts can include them instead of crediting them to the others.

    Up to 12, income is split in three tiers. Above 12 it is split in fifths, which is
    the finest split the World Bank figures support (2 ages x 2 places x 5 fifths = 20).
    More "people" than that would be copies of the same figures, so 20 is the ceiling.

    where: "city" or "countryside" keeps only that half of the country, for an idea that
    can only reach one of them. The freed places go to a finer income split of working-age
    adults. Shares are then shares of that group, and each person carries a "scope".
    """
    size = max(1, min(int(size), MAX_DETAILED))
    detailed = size > MAX_TYPES
    f = lambda k: _val(sheet, k)  # noqa: E731
    a_work, a_old = f("age_15_64_pct"), f("age_65_up_pct")
    if a_work is None or a_old is None:
        ages = [("adult", "adult", 1.0)]
    else:
        total = a_work + a_old
        ages = [("working", "15–64", a_work / total), ("senior", "65+", a_old / total)]
    urban = f("urban_pct")
    if urban is None:
        places = [("any", "city or countryside", 1.0)]
    else:
        places = [("urban", "city", urban / 100), ("rural", "countryside", 1 - urban / 100)]
    scope = where if where in ("city", "countryside") and urban is not None else "all"
    if scope != "all":
        places = [p for p in places if p[1] == scope]

    gni = f("gni_per_person_usd")
    shares_ok = all(f(k) is not None for t in TIERS for k in t[3])

    def split(table):
        out = []
        for tid, label, pop, keys in table:
            share = sum(f(k) for k in keys) / 100
            out.append((tid, label, pop, round(gni * share / pop / 12) if gni else None))
        return out

    if shares_ok:
        tiers = split(FIFTHS if detailed else TIERS)
        # one half of the country: working-age adults get the finer split, older adults do not,
        # or a group of a few percent would take half the places
        fine = split(FIFTHS) if scope != "all" else tiers
    else:
        # national income divided by people: an average, which sits above what most people earn
        tiers = fine = [("typical", "average income", 1.0, round(gni / 12) if gni else None)]

    people = []
    for aid, alabel, aw in ages:
        for pid, plabel, pw in places:
            for tid, tlabel, tw, monthly in (tiers if aid == "senior" else fine):
                account = None
                if tid in ("low", "q1", "q2"):
                    account = f("account_poorest40_pct")
                elif tid in ("middle", "high", "q3", "q4", "q5"):
                    account = f("account_richest60_pct")
                if account is None:
                    account = f("account_pct")
                people.append(
                    {
                        "key": f"{pid}-{aid}-{tid}",
                        "label": f"{plabel}, age {alabel}, {tlabel}",
                        "short": short_label(f"{pid}-{aid}-{tid}"),
                        "weight": aw * pw * tw,
                        "monthly_income_usd": monthly,
                        "account_pct": round(account, 1) if account is not None else None,
                    }
                )
    floor = MIN_WEIGHT / 5 if detailed or scope != "all" else MIN_WEIGHT
    left = [p for p in people if p["weight"] < floor] if any(p["weight"] >= floor for p in people) else []
    people = [p for p in people if p["weight"] >= floor] or people
    people.sort(key=lambda p: -p["weight"])
    people, left = people[:size], people[size:] + left
    for i, p in enumerate(people, 1):
        p["id"] = f"P{i}"
    within = sum(pw for _pid, _plabel, pw in places) or 1  # 1 for the whole country, else that half's share
    for p in people + left:
        # the real share, not rescaled to add up to 1: a panel of six must not stand for everyone
        p["weight"] = round(p["weight"] / within, 3)
        p["country"] = sheet["name"]
        if scope != "all":
            p["scope"] = scope
    if rest is not None:
        rest.extend(left)
    return people


# How heavy a monthly cost is for someone, as a share of their monthly income. The cut-offs are a
# reading aid chosen by folksay, not a finding: they are shown next to every table that uses them.
BANDS = (("light", 0, 5), ("heavy", 5, 15), ("out", 15, None))


def reach(group: List[dict], sheet: dict, monthly_cost: Optional[float] = None) -> None:
    """Add to each person, with no model involved: how many adults the type stands for, and,
    when the owner gave a price, what the plan would cost them as a share of monthly income."""
    pop, kids, urban = _val(sheet, "population"), _val(sheet, "age_0_14_pct"), _val(sheet, "urban_pct")
    adults = pop * (1 - kids / 100) if pop is not None and kids is not None else None
    scope = group[0].get("scope") if group else None
    if adults is not None and scope and urban is not None:
        adults *= urban / 100 if scope == "city" else 1 - urban / 100
    for p in group:
        p["adults"] = int(round(adults * p["weight"])) if adults is not None else None
        income = p.get("monthly_income_usd")
        p["cost_pct"] = round(100 * monthly_cost / income, 1) if monthly_cost and income else None
        p["band"] = next((b for b, lo, hi in BANDS if p["cost_pct"] >= lo and (hi is None or p["cost_pct"] < hi)), None) \
            if p["cost_pct"] is not None else None


def reach_summary(people: List[dict], price: Optional[float], times: float, rest: Optional[List[dict]] = None) -> Optional[dict]:
    """Totals for the table: adults in each band. None when nothing can be counted.
    `rest` is the people types left out of the panel: they are counted here, never asked."""
    asked, people = people, people + (rest or [])
    if not any(p.get("adults") for p in people):
        return None
    out = {"price_usd": price, "times_per_month": times if price else None,
           "monthly_cost_usd": round(price * times, 2) if price else None,
           "adults": sum(p["adults"] or 0 for p in people), "bands": None}
    if price and any(p.get("band") for p in people):
        out["bands"] = [{"band": b, "from_pct": lo, "to_pct": hi,
                         "adults": sum(p["adults"] or 0 for p in people if p.get("band") == b),
                         "types": sum(1 for p in asked if p.get("band") == b)} for b, lo, hi in BANDS]
    return out


def rival_summary(people: List[dict], price: Optional[float], rival_price: Optional[float], times: float,
                  rest: Optional[List[dict]] = None) -> Optional[dict]:
    """What the same people could afford at the price rivals charge, next to the owner's price.
    Arithmetic only: no model, and nothing about any real business."""
    people = people + (rest or [])
    if not rival_price:
        return None
    out = {"price_usd": rival_price, "monthly_cost_usd": round(rival_price * times, 2), "difference_pct": None, "bands": None}
    if price:
        out["difference_pct"] = round(100 * (price - rival_price) / rival_price)
    counted = [p for p in people if p.get("adults") and p.get("monthly_income_usd")]
    if counted:
        def band(p):
            pct = 100 * rival_price * times / p["monthly_income_usd"]
            return next(b for b, lo, hi in BANDS if pct >= lo and (hi is None or pct < hi))
        placed = [(band(p), p["adults"]) for p in counted]
        out["bands"] = [{"band": b, "from_pct": lo, "to_pct": hi, "adults": sum(n for x, n in placed if x == b)} for b, lo, hi in BANDS]
    return out


def _fmt_num(n: float) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f} billion"
    if n >= 1e6:
        return f"{n / 1e6:.1f} million"
    return f"{n:,.0f}"


def sheet_lines(sheet: dict) -> List[str]:
    """Human-readable facts with their year. Used in the prompt and the report."""
    fig = sheet["figures"]
    spec = [
        ("population", "population", lambda v: _fmt_num(v)),
        ("age_0_14_pct", "under 15", lambda v: f"{v:.0f}%"),
        ("age_65_up_pct", "65 or older", lambda v: f"{v:.0f}%"),
        ("urban_pct", "live in cities", lambda v: f"{v:.0f}%"),
        ("gni_per_person_usd", "national income per person per year", lambda v: f"US${v:,.0f}"),
        ("gni_per_person_ppp", "same, adjusted for local prices (PPP)", lambda v: f"${v:,.0f}"),
        ("internet_users_pct", "use the internet", lambda v: f"{v:.0f}%"),
        ("account_pct", "adults with a bank or mobile-money account", lambda v: f"{v:.0f}%"),
    ]
    out = []
    for key, label, fmt in spec:
        if key in fig:
            out.append(f"{label}: {fmt(fig[key]['value'])} ({fig[key]['year']})")
    return out


def panel_text(sheet: dict, people: List[dict]) -> str:
    """Compact block handed to the model."""
    lines = [f"MARKET: {sheet['name']} ({sheet['iso3']}). Source: {sheet['source']}."]
    lines += [f"- {x}" for x in sheet_lines(sheet)]
    scope = people[0].get("scope") if people else None
    of = {"city": "share of city adults", "countryside": "share of countryside adults"}.get(scope, "share of adults")
    if scope:
        lines.append(f"The panel is only {scope} people, because the plan can only reach them. The figures above are for the whole country, not for one place.")
    priced = any(p.get("cost_pct") is not None for p in people)
    cost_col = " | what the plan would cost them a month, as a share of that income" if priced else ""
    lines.append(f"PEOPLE TYPES (id | who | {of} | rough income per person per month | has an account{cost_col}):")
    for p in people:
        inc = f"~US${p['monthly_income_usd']:,}" if p["monthly_income_usd"] else "unknown"
        acc = f"~{p['account_pct']:.0f}%" if p["account_pct"] is not None else "unknown"
        cost = (f" | {p['cost_pct']:g}%" if p.get("cost_pct") is not None else " | unknown") if priced else ""
        lines.append(f"{p['id']} | {p['label']} | {p['weight'] * 100:.0f}% | {inc} | {acc}{cost}")
    if priced:
        lines.append("The last column was computed from the price the owner gave. It is arithmetic, not an estimate: "
                     "a person's answer must be consistent with it.")
    return "\n".join(lines)


def individuals(types: List[dict], sheets: List[dict], n: int) -> List[dict]:
    """`n` single people, spread over the people types in proportion to their weight.

    Within a type, people differ only by two things the public figures give a rate for:
    having an account and using the internet. Nothing is drawn at random, so the same
    panel always gives the same people. Like the weights, this treats the rates as
    independent of each other, which they are not.
    """
    n = max(1, int(n))
    online = {}
    for sh in sheets:
        fig = sh["figures"].get("internet_users_pct")
        online[sh["name"]] = fig["value"] / 100 if fig else None
    total = sum(t["weight"] for t in types) or 1
    exact = [t["weight"] / total * n for t in types]
    counts = [int(x) for x in exact]
    for i in sorted(range(len(types)), key=lambda i: exact[i] - counts[i], reverse=True)[: n - sum(counts)]:
        counts[i] += 1
    out: List[dict] = []
    carry = {"acc": 0.5, "net": 0.5}  # leftovers pass from one type to the next, so small groups do not all round the same way

    def share(k: int, rate, which: str):
        if rate is None:
            return None
        exact = k * rate + carry[which]
        whole = max(0, min(k, int(exact)))
        carry[which] = exact - whole
        return whole

    for t, k in zip(types, counts):
        acc = t["account_pct"] / 100 if t.get("account_pct") is not None else None
        net = online.get(t["country"])
        with_acc = share(k, acc, "acc")
        with_net = share(k, net, "net")
        step = next((s for s in (3, 5, 7, 11, 13) if k % s), 1)
        for j in range(k):
            out.append(
                {
                    "id": f"N{len(out) + 1}",
                    "type": t["id"],
                    "label": t["label"],
                    "country": t["country"],
                    "monthly_income_usd": t["monthly_income_usd"],
                    "has_account": None if with_acc is None else j < with_acc,
                    # walk the group in a different order from the account flag, so the two do not always go together
                    "online": None if with_net is None else (j * step + 1) % k < with_net,
                }
            )
    return out


def individuals_text(people: List[dict]) -> str:
    yn = {True: "yes", False: "no", None: "unknown"}
    lines = ["PEOPLE (id | who | country | rough income per month | has an account | uses the internet):"]
    for p in people:
        inc = f"~US${p['monthly_income_usd']:,}" if p["monthly_income_usd"] else "unknown"
        lines.append(f"{p['id']} | {p['label']} | {p['country']} | {inc} | {yn[p['has_account']]} | {yn[p['online']]}")
    return "\n".join(lines)
