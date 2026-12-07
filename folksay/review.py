"""The review pipeline: data -> panel -> model calls -> one result dict.

review() reads top to bottom as five steps; each step is a small function above it."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Callable, List, Optional

from . import cache, i18n, llm, panel, prompts, worldbank, zone as zone_mod

MAX_TEXT = 2000
MAX_COUNTRIES = 3
Event = Callable[[str, dict], None]


class NeedInfo(Exception):
    """A question the user must answer before the review can run."""

    def __init__(self, field: str, question: str):
        super().__init__(question)
        self.field, self.question = field, question


class OutOfScope(Exception):
    pass


def _clip(value, limit: int = 600) -> str:
    return " ".join(str(value or "").split())[:limit]


def _resolve_countries(text, countries, geo, lang="en") -> List[dict]:
    _ = lambda s: i18n.tr(lang, s)  # noqa: E731
    found: List[dict] = []
    for raw in countries or []:
        c = worldbank.find_country(raw)
        if not c:
            raise NeedInfo("country", _("I could not match “{raw}” to a country. Which country do you want to sell in?").format(raw=raw))
        found.append(c)
    if not found:
        c = worldbank.find_country(text)
        if not c and geo and geo.get("country_code"):
            c = worldbank.find_country(geo["country_code"])
        if c:
            found.append(c)
    if not found:
        raise NeedInfo("country", _("Which country do you want to sell in?"))
    unique = list({c["iso3"]: c for c in found}.values())
    return unique[:MAX_COUNTRIES]


def _list(value) -> list:
    """Models sometimes return a number or an object where a list was asked for."""
    return value if isinstance(value, list) else []


def _usage(usage, sent: str, got: str) -> dict:
    """Token counts as whole numbers. A backend that reports none gets a rough estimate
    (four characters per token), so the crowd's token limit still works."""
    out = {}
    for key, text in (("input_tokens", sent), ("output_tokens", got)):
        try:
            n = int((usage or {}).get(key) or 0)
        except (TypeError, ValueError, AttributeError):
            n = 0
        out[key] = n if n > 0 else len(text or "") // 4
    return out


class Cancelled(Exception):
    """The person closed the page: stop spending their plan."""


def _ask(backend, system, prompt, tag, use_cache, calls, usable=None) -> dict:
    """One model call, answered from the cache when the same question was asked before.

    usable: a check on the parsed answer. Only an answer that passes is kept in the cache, and a
    cached one that fails is asked again: a reply that parsed but said nothing must not come back
    on every retry."""
    k = cache.key(backend.name, backend.model, getattr(backend, "effort", ""), system, prompt)
    if use_cache:
        hit = cache.get("llm", k)
        if isinstance(hit, dict) and (usable is None or usable(hit)):
            calls.append({"call": tag, "cached": True, "input_tokens": 0, "output_tokens": 0})
            return hit
    last: Optional[Exception] = None
    for _attempt in range(2):  # one repair retry if the model breaks the JSON
        text, usage = backend.complete(system, prompt, tag)
        calls.append({"call": tag, "cached": False, **_usage(usage, system + prompt, text)})
        try:
            data = llm.parse_json(text)
        except llm.LLMError as exc:
            last = exc
            continue
        if use_cache and backend.name != "demo" and (usable is None or usable(data)):
            cache.put("llm", k, data)
        return data
    raise last  # type: ignore[misc]


def _clean_people(raw: dict, people: List[dict]) -> List[dict]:
    by_id = {p["id"]: p for p in people}
    out = []
    for item in _list(raw.get("people")):
        if not isinstance(item, dict):
            continue
        base = by_id.pop(str(item.get("id", "")).strip(), None)
        if not base:
            continue  # unknown or repeated id: drop rather than guess
        stance = item.get("stance")
        out.append(
            {
                **base,
                "stance": stance if stance in prompts.STANCES else "hesitates",
                "quote": _clip(item.get("quote"), 400),
                "objection": _clip(item.get("objection"), 300),
                "detail": _clip(item.get("detail"), 300),
                "basis": "data" if item.get("basis") == "data" else "assumption",
                "evidence": _clip(item.get("evidence"), 200),
            }
        )
    out.sort(key=lambda p: -p["weight"])
    return out


MAX_CROWD = 200
def _declined(raw: dict) -> bool:
    return bool(raw.get("out_of_scope"))


def _people_usable(people: List[dict]):
    """An answer worth keeping: the model declined the plan, or spoke for at least half the people."""
    need = max(1, len(people) // 2)
    return lambda raw: _declined(raw) or len(_clean_people(raw, people)) >= need


def _experts_usable(raw: dict) -> bool:
    return _declined(raw) or any(isinstance(e, dict) and e.get("objections") for e in _list(raw.get("experts")))


def _report_usable(raw: dict) -> bool:
    return _declined(raw) or bool(_list(raw.get("tests")) or _list(raw.get("blockers")))


BATCH = 10
# Stop a crowd before it spends more than this many tokens (input plus output). A full crowd
# of 100 uses roughly a quarter of it. See "Crowd mode" in the README for what this is worth
# against a subscription limit, and why that can only be an estimate.
CROWD_BUDGET = 120_000
_RESERVE = 12_000  # kept back for the summary call


def _ask_crowd(backend, text, mode_card, facts, context, say_in, types, persons, e_prompt, use_cache, calls, budget, emit, stop):
    """Ask single people in batches of ten, three batches at a time, and count the answers per type."""
    # deal people out like cards, so every batch mixes types and near-identical people sit apart
    n_batches = max(1, -(-len(persons) // BATCH))
    batches = [persons[i::n_batches] for i in range(n_batches)]
    by_id = {p["id"]: p for p in persons}
    answers, understood, raw_experts, oos = [], "", {}, None
    failed, over_budget = 0, False

    def used() -> int:
        return sum(c.get("input_tokens", 0) + c.get("output_tokens", 0) for c in calls)

    def per_batch() -> float:
        mine = [c for c in calls if c["call"] == "crowd" and not c["cached"]]
        return sum(c["input_tokens"] + c["output_tokens"] for c in mine) / len(mine) if mine else 0

    def one(batch):
        prompt = prompts.crowd_prompt(text, mode_card, facts, context, panel.individuals_text(batch)) + say_in
        try:
            return _ask(backend, prompts.SYSTEM, prompt, "crowd", use_cache, calls, _people_usable(batch))
        except llm.LLMError as exc:  # one lost batch must not throw away the answers already paid for
            return {"failed": str(exc)}

    last_error = ""
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_experts = pool.submit(_ask, backend, prompts.SYSTEM, e_prompt, "experts", use_cache, calls, _experts_usable) if e_prompt else None
        for start in range(0, n_batches, 3):
            wave = batches[start : start + 3]
            if stop():
                break
            if start and used() + per_batch() * len(wave) + _RESERVE > budget:
                over_budget = True  # the next wave would go over: stop here and summarise what there is
                break
            for raw in pool.map(one, wave):
                if raw.get("failed"):
                    failed, last_error = failed + 1, raw["failed"]
                    continue
                if raw.get("out_of_scope"):
                    oos = raw
                    break
                understood = understood or _clip(raw.get("understood"), 400)
                for item in _list(raw.get("people")):
                    person = by_id.pop(str(item.get("id", "")).strip(), None) if isinstance(item, dict) else None
                    if person:
                        stance = item.get("stance")
                        answers.append({**person, "stance": stance if stance in prompts.STANCES else "hesitates",
                                        "quote": _clip(item.get("quote"), 240), "objection": _clip(item.get("objection"), 160)})
            if oos:
                break
            emit("crowd", {"answered": len(answers), "asked": len(persons)})
        experts_error = ""
        try:
            raw_experts = f_experts.result() if f_experts else {}
        except llm.LLMError as exc:  # the crowd is already paid for: go on without the specialists
            raw_experts, experts_error = {}, str(exc)
    if stop():
        raise Cancelled()
    if oos:
        return [], "", {"asked": len(persons), "answered": 0, "stances": {}}, oos
    if not answers and failed:
        raise llm.LLMError(last_error)

    cards = []
    for t in types:
        mine = [a for a in answers if a["type"] == t["id"]]
        if not mine:
            continue
        split = {st: sum(1 for a in mine if a["stance"] == st) for st in prompts.STANCES}
        top = max(prompts.STANCES, key=lambda st: split[st])
        voice = next(a for a in mine if a["stance"] == top)
        cards.append({**t, "weight": round(len(mine) / len(answers), 3), "stance": top, "quote": voice["quote"],
                      "objection": voice["objection"], "detail": "", "basis": "assumption", "evidence": "",
                      "asked": len(mine), "split": {k: v for k, v in split.items() if v}})
    cards.sort(key=lambda c: -c["weight"])
    info = {"asked": len(persons), "answered": len(answers), "stopped_by_limit": over_budget, "failed_batches": failed,
            "experts_error": experts_error,
            "stances": {st: sum(1 for a in answers if a["stance"] == st) for st in prompts.STANCES},
            "with_account": _yes_rate(answers, "has_account"), "online": _yes_rate(answers, "online")}
    return cards, understood, info, raw_experts


def _yes_rate(answers, flag):
    """Share saying yes (would buy or recommend) among people with and without a trait."""
    out = {}
    for value, name in ((True, "yes"), (False, "no")):
        group = [a for a in answers if a.get(flag) is value]
        if len(group) >= 5:  # smaller groups say nothing
            out[name] = {"people": len(group), "say_yes": sum(1 for a in group if a["stance"] in ("would_buy", "would_recommend"))}
    return out


@dataclass
class Options:
    """Everything a review can be told besides the idea itself. Every field has a default.

    price, times: what one customer would pay each time, in US dollars, and how many times
    a month. With them, folksay works out in code, with no model, what the plan would cost each
    kind of person as a share of their income, and how many adults that is.

    currency: "usd" (default) or "local". With "local", price and rival_price are in the money
    of the one country reviewed, and are turned into US dollars with the World Bank's official
    yearly average rate, because the income figures are in dollars.

    rival_price: what competitors charge each time, in the same money as price. folksay then
    shows, in code, how the two prices compare and who could afford each. No business is named.

    kind: one of zone.KINDS ("eat", "gym"...): which sort of place the business is. With an area
    and use_osm, the count of similar places near it (OpenStreetMap, counts only) is shown on its
    own. By itself it sends nothing to any map service. A count of zero is not shown: an empty map
    is not an empty street.

    quick: the whole review in one model call: short answers, three problems, three tests. No
    specialists, improvements or disagreements. Not used with a crowd.

    lang: interface language ("en", "es"). None keeps English labels and lets the
    model answer in the language the idea is written in.

    use_map / use_osm: nothing is sent to OpenStreetMap unless one of them is set.
    Without them the area is only text handed to the model.

    panel_size: how many kinds of people at most (default 12, ceiling 20). The number
    of model calls does not change; a bigger panel makes the answers longer.

    where: "all" (default), "city" or "countryside". Who is on the panel, for an idea that
    can only reach one half of the country. No extra model calls.

    crowd: experimental. Instead of one answer per kind of person, ask this many single
    people (10 to 200), ten per model call, and count their answers. token_budget stops
    the crowd early once that many tokens have been used (default CROWD_BUDGET)."""

    mode: str = "idea"
    countries: Optional[List[str]] = None
    zone: Optional[str] = None
    competitors: Optional[str] = None
    use_osm: bool = False
    use_map: bool = False
    experts: bool = True
    backend: Optional[llm.Backend] = None
    use_cache: bool = True
    on_event: Optional[Event] = None
    lang: Optional[str] = None
    panel_size: int = panel.MAX_TYPES
    where: str = "all"
    crowd: int = 0
    token_budget: Optional[int] = None
    cancelled: Optional[Callable[[], bool]] = None
    price: Optional[float] = None
    times: float = 1
    quick: bool = False
    currency: str = "usd"
    rival_price: Optional[float] = None
    kind: Optional[str] = None


# ---- the stages of a review, in the order they run --------------------------------------------
# Each takes what it needs and returns what it found. `warnings` is the one list they all add to,
# and `_` turns a sentence into the interface language.

def _prices(o: Options):
    """The owner's numbers, or None for anything that is not a sensible number."""
    price, times, rival_price = o.price, o.times, o.rival_price
    try:
        price = float(price) if price not in (None, "") else None
        times = float(times) if times not in (None, "") else 1.0
    except (TypeError, ValueError):
        price, times = None, 1.0
    if price is not None and not 0 < price <= 1_000_000:  # also turns away NaN
        price = None
    if not 0 < times <= 100:
        times = 1.0
    try:
        rival_price = float(rival_price) if rival_price not in (None, "") else None
    except (TypeError, ValueError):
        rival_price = None
    if rival_price is not None and not 0 < rival_price <= 1_000_000_000:
        rival_price = None
    return price, times, rival_price


def _find_area(zone: str, allowed: bool, warnings: List[str], _) -> Optional[dict]:
    """Where the area is on the map. Nothing is sent to OpenStreetMap unless it was asked for."""
    if not (zone and allowed):
        return None
    try:
        geo = zone_mod.geocode(zone)
        if not geo:
            warnings.append(_("OpenStreetMap could not find “{zone}”. The review uses it as plain text.").format(zone=zone))
        return geo
    except zone_mod.ZoneError as exc:
        warnings.append(_(str(exc)))
        return None


def _to_dollars(currency, price, rival_price, found, warnings, _):
    """Incomes are in US dollars, so a price in local money has to be turned into dollars first."""
    if not (currency == "local" and (price or rival_price)):
        return None, price, rival_price
    rate, why = None, ""
    if len(found) > 1:
        why = _("A price in local money needs one country, and this review has several. Give the price in US dollars.")
    else:
        try:
            rate = worldbank.exchange_rate(found[0])
        except worldbank.DataError:
            rate = None
        if not rate:
            why = _("The World Bank has no exchange rate for {country} right now, so the price in local money could not be used. Give it in US dollars.").format(country=found[0]["name"])
    if not rate:
        warnings.append(why)
        return None, None, None
    local = {"price": price, "rival_price": rival_price, "per_usd": rate["per_usd"], "year": rate["year"], "code": rate["code"]}
    return local, (price / rate["per_usd"] if price else None), (rival_price / rate["per_usd"] if rival_price else None)


def _build_people(found, per_country, where, zone, monthly, warnings, _):
    """The figures of each country and the kinds of people built from them, with what the plan costs each."""
    sheets, people, rest = [], [], []
    for c in found:
        sheet = worldbank.market_sheet(c)
        left: List[dict] = []
        group = panel.build_panel(sheet, per_country, where, left)
        if sheet.get("incomplete"):
            warnings.append(_("Some World Bank figures for {country} did not arrive, so the panel is coarser than usual. Run the review again to get the full panel.").format(country=sheet["name"]))
        elif any(p["key"].endswith("-typical") for p in group):
            warnings.append(_("The World Bank has no income split for {country}, so everyone on the panel has the same average income.").format(country=sheet["name"]))
        if zone or where != "all":
            warnings.append(_("The figures are for the whole of {country}, not for one city or area. A large city is usually richer and more connected than the national average.").format(country=sheet["name"]))
        panel.reach(group, sheet, monthly)
        panel.reach(left, sheet, monthly)  # not asked, but still counted among who can pay
        sheets.append(sheet)
        people.extend(group)
        rest.extend(left)
    for i, p in enumerate(people, 1):
        p["id"] = f"P{i}"
        if len(found) > 1:
            p["short"] = f"{p['short']} in {p['country']}"
    return sheets, people, rest


def _market_text(sheets, people, price, times, rival_price, local) -> str:
    """What the model is told about the market: the figures, the people, and the owner's prices."""
    market = "\n\n".join(panel.panel_text(sheet, [p for p in people if p["country"] == sheet["name"]]) for sheet in sheets)
    if price:
        # the model must know the price itself, not only what it adds up to in a month
        own = f"{local['price']:g} {local['code'] or 'in local money'} (about US${price:.2f})" if local else f"US${price:g}"
        market += (f"\n\nPRICE, as given by the owner: {own} each time, {times:g} time{'s' if times != 1 else ''} a month, "
                   f"so about US${price * times:.4g} a month for one customer. Treat it as part of the plan.")
    if rival_price:
        market += (f"\nWHAT RIVALS CHARGE, as given by the owner: about US${rival_price:.4g} each time. "
                   "Do not name or guess at any real business.")
    return market


def _count_area(use_osm, geo, kind, warnings, emit, _):
    """How many businesses of each sort are near the area, and how many are like this one."""
    counts = None
    if use_osm and geo:
        try:
            counts = zone_mod.count_businesses(geo["lat"], geo["lon"], country_code=geo.get("country_code", ""))
            emit("counts", counts)
        except zone_mod.ZoneError as exc:
            warnings.append(_("The review went ahead without area counts.") + " " + _(str(exc)))
    elif use_osm:
        warnings.append(_("Area counts need a neighbourhood or city that OpenStreetMap can find."))
    similar = None
    if kind and counts:
        label = zone_mod.KINDS[kind]
        found = counts["counts"].get(label)
        # nothing mapped is not nothing there: a zero is left out, so the report still says that
        # competition was not looked at instead of printing "0 counted"
        if found:
            similar = {"kind": kind, "label": label, "count": found, "radius_m": counts["radius_m"]}
    return counts, similar


def _owner_context(zone, competitors, rival_price, similar, geo, counts, warnings, _) -> str:
    """What the owner said about the area and the competition, fenced so it cannot pass for instructions."""
    notes = []
    if zone:
        notes.append(f"Area the owner wants to serve: {zone}")
    if competitors:
        notes.append(f"Competitors the owner already knows about: {competitors}")
    elif not rival_price and not similar:
        # the look-back test: closures caused by bigger rivals were the ones a review never named
        warnings.append(_("Competition was not looked at: you named no competitors, and folksay does not guess at real businesses. Do this first: search for your kind of business in the map app you use, count how many are within a ten-minute walk, and note what the three nearest charge. Then give that price as what rivals charge (--rival-price, or the options on the page)."))
    context = ""
    if notes:
        body = prompts.strip_tags("\n".join(notes))
        context = f"<owner_notes>\n{body}\n</owner_notes>"
    if counts:
        context += "\n" + zone_mod.counts_text(geo, counts)
    return context


def _clean_experts(raw_experts: dict, critics: List[dict]):
    names = {c["id"]: c["name"] for c in critics}
    expert_list = []
    for e in _list(raw_experts.get("experts")):
        if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] in names:
            objs = [
                {
                    "point": _clip(o.get("point"), 300),
                    "quotes_plan": _clip(o.get("quotes_plan"), 200),
                    "basis": "data" if o.get("basis") == "data" else "assumption",
                    "evidence": _clip(o.get("evidence"), 200),
                }
                for o in _list(e.get("objections"))[:3]
                if isinstance(o, dict)
            ]
            expert_list.append({"id": e["id"], "name": names[e["id"]], "objections": objs})
    adv = raw_experts.get("advocate") if isinstance(raw_experts.get("advocate"), dict) else {}
    advocate = {"case": _clip(adv.get("case"), 500), "evidence": _clip(adv.get("evidence"), 200)} if adv else None
    return expert_list, advocate


def _clean_report(raw: dict) -> dict:
    """The summary as the model wrote it, cut to the shape and length the page and the report expect."""
    def strings(key, n=6):
        return [_clip(x, 400) for x in _list(raw.get(key))[:n] if isinstance(x, (str, int, float))]

    def dicts(key, fields, n=3):
        return [{f: _clip(d.get(f), 400) for f in fields} for d in _list(raw.get(key))[:n] if isinstance(d, dict)]

    blockers = dicts("blockers", ("title", "why", "basis", "evidence", "kind"))
    for b in blockers:
        b["basis"] = "data" if b["basis"] == "data" else "assumption"
        b["kind"] = b["kind"] if b["kind"] in prompts.BLOCKER_KINDS else ""
    # what the sentence simply did not say is a question to answer, and goes after the real problems
    order = sorted(range(len(blockers)), key=lambda i: blockers[i]["kind"] == "not_stated")
    blockers = [blockers[i] for i in order]
    # the model numbered the problems in its own order: follow each one to where it now stands
    moved = {was + 1: now + 1 for now, was in enumerate(order)}
    improvements = []
    for d in _list(raw.get("improvements"))[:6]:
        if isinstance(d, dict):
            fb = d.get("for_blocker")
            if isinstance(fb, str) and fb.strip().isdigit():
                fb = int(fb)
            fb = moved.get(fb) if isinstance(fb, int) and not isinstance(fb, bool) else None
            improvements.append({"for_blocker": fb, "change": _clip(d.get("change"), 400)})
    return {
        "most_interested": strings("most_interested"),
        "least_interested": strings("least_interested"),
        "blockers": blockers,
        "improvements": improvements,
        "disagreements": strings("disagreements"),
        "tests": dicts("tests", ("who", "ask", "changes_decision_if")),
        "unknowns": strings("unknowns"),
    }


def review(text: str, options: Optional[Options] = None, **changes) -> dict:
    """Review one idea. Pass an Options, or its fields by name: review("...", price=6, times=20)."""
    o = replace(options or Options(), **changes)
    emit = o.on_event or (lambda kind, data: None)
    stop = o.cancelled or (lambda: False)
    ask_in = i18n.LANGS.get(o.lang) if o.lang else None
    lang = i18n.pick(o.lang)
    _ = lambda s: i18n.tr(lang, s)  # noqa: E731
    text = " ".join(text.split())
    if not text:
        raise NeedInfo("text", _("Tell me the idea in one sentence, the way you would tell a friend."))
    if len(text) > MAX_TEXT:
        raise NeedInfo("text", _("That is long. Can you say it in under {n} characters?").format(n=MAX_TEXT))
    mode_card = prompts.load_mode(o.mode)
    warnings: List[str] = []
    use_cache, where = o.use_cache, o.where
    price, times, rival_price = _prices(o)
    kind = o.kind if o.kind in zone_mod.KINDS else None
    use_osm = o.use_osm  # naming the kind of business sends nothing anywhere by itself: the count must be asked for

    # 1. where: the area on the map (only if asked) and the countries
    zone = _clip(o.zone, 200)
    geo = _find_area(zone, o.use_map or use_osm, warnings, _)
    if geo:
        emit("zone", geo)
    found = _resolve_countries(text + " " + zone, o.countries, geo, lang)

    # 2. who: the people, and what the plan would cost each of them. No model yet.
    crowd = max(0, min(int(o.crowd or 0), MAX_CROWD))
    panel_size = o.panel_size
    if crowd:
        crowd = max(crowd, BATCH)
        panel_size = panel.MAX_DETAILED  # single people are drawn from the finest split
    size = max(4, min(int(panel_size), panel.MAX_DETAILED))
    local, price, rival_price = _to_dollars(o.currency, price, rival_price, found, warnings, _)
    sheets, people, rest = _build_people(found, max(4, size // len(found)), where, zone, price * times if price else None, warnings, _)
    market = _market_text(sheets, people, price, times, rival_price, local)
    markets_public = [
        {"name": s["name"], "iso3": s["iso3"], "source": s["source"], "facts": panel.sheet_lines(s),
         "figures_missing": s.get("missing", []), "incomplete": bool(s.get("incomplete"))} for s in sheets
    ]
    reach = panel.reach_summary(people, price, times, rest)
    if reach is not None:
        reach["local"] = local
        reach["rival"] = panel.rival_summary(people, price, rival_price, times, rest)
    emit("market", {"markets": markets_public, "people": people, "reach": reach})

    # 3. what it is up against: counts near the area and what the owner said
    counts, similar = _count_area(use_osm, geo, kind, warnings, emit, _)
    competitors = _clip(o.competitors, 600)
    context = _owner_context(zone, competitors, rival_price, similar, geo, counts, warnings, _)

    # 4. ask the people and the specialists
    quick = bool(o.quick) and not crowd
    experts = o.experts and not quick
    backend = o.backend or llm.pick_backend()
    emit("thinking", {"backend": backend.name, "model": backend.model, "people": len(people),
                      "depth": "quick" if quick else ("full" if experts else "lean")})
    calls: List[dict] = []
    critics = prompts.load_critics()
    # an interface language other than the default overrides "answer in the language of the plan"
    say_in = f"\n\nLANGUAGE. Write every free-text value in {ask_in}, whatever language the plan is in." if ask_in else ""
    p_prompt = prompts.people_prompt(text, mode_card, market, context) + say_in
    e_prompt = prompts.experts_prompt(text, mode_card, market, context, critics) + say_in

    crowd_info = None
    if crowd:
        facts = "\n".join(f"MARKET: {sh['name']}. Source: {sh['source']}.\n" + "\n".join(f"- {x}" for x in panel.sheet_lines(sh)) for sh in sheets)
        voices, understood, crowd_info, raw_experts = _ask_crowd(
            backend, text, mode_card, facts, context, say_in, people, panel.individuals(people, sheets, crowd),
            e_prompt if experts else None, use_cache, calls,
            CROWD_BUDGET if o.token_budget is None else max(0, int(o.token_budget)), emit, stop,
        )
        if crowd_info.get("stopped_by_limit"):
            warnings.append(_("The crowd stopped at {a} of {n} people to stay under the token limit.").format(
                a=crowd_info["answered"], n=crowd_info["asked"]))
        elif crowd_info["answered"] < crowd_info["asked"]:
            warnings.append(_("{a} of {n} people in the crowd answered. The model skipped the rest.").format(
                a=crowd_info["answered"], n=crowd_info["asked"]))
        if crowd_info.pop("experts_error", ""):
            warnings.append(_("The specialists could not be asked, so this review has only the people."))
        raw_people = {"people": [
            {"id": v["id"], "who": v["label"], "share_of_people_asked": v["weight"], "answers": v["split"],
             "typical": v["quote"], "main_objection": v["objection"]} for v in voices
        ]}
    else:
        if stop():
            raise Cancelled()
        # The two panels never see each other, so they can run side by side.
        with ThreadPoolExecutor(max_workers=2) as pool:
            if quick:
                q_prompt = prompts.quick_prompt(text, mode_card, market, context) + say_in
                f_people = pool.submit(_ask, backend, prompts.SYSTEM, q_prompt, "quick", use_cache, calls,
                                       lambda raw: _people_usable(people)(raw) and _report_usable(raw))
            else:
                f_people = pool.submit(_ask, backend, prompts.SYSTEM, p_prompt, "people", use_cache, calls, _people_usable(people))
            f_experts = pool.submit(_ask, backend, prompts.SYSTEM, e_prompt, "experts", use_cache, calls, _experts_usable) if experts else None
            raw_people = f_people.result()
            raw_experts = f_experts.result() if f_experts else {}
        voices = _clean_people(raw_people, people)
        # the countryside cannot be reached: say so once, and say how to leave it out
        far = [v for v in voices if v["key"].startswith("rural-")]
        near = [v for v in voices if v["key"].startswith("urban-")]
        if where == "all" and far and near and all(v["stance"] == "no_need" for v in far) and any(v["stance"] != "no_need" for v in near):
            warnings.append(_("People in the countryside ({pct}% of the panel) all said it does not reach them. To ask only city people, choose \"City people only\" (--where city) and run it again.").format(pct=round(100 * sum(v["weight"] for v in far))))
        understood = _clip(raw_people.get("understood"), 400)

    for raw in (raw_people, raw_experts):
        if raw.get("out_of_scope"):
            raise OutOfScope(_clip(raw.get("reason")) or "This is outside what folksay reviews.")
    if not voices:
        raise llm.LLMError(_("The model did not answer for any of the people types. Try again or use a larger model."))
    emit("people", {"understood": understood, "people": voices, "crowd": crowd_info})

    expert_list, advocate = _clean_experts(raw_experts, critics)
    if experts:
        emit("experts", {"experts": expert_list, "advocate": advocate})

    # 5. the summary: problems, changes and the three tests with real people
    if stop():
        raise Cancelled()
    if quick:
        # one call already wrote the problems and the tests; who leans which way is counted here
        yes = [v["id"] for v in voices if v["stance"] in ("would_buy", "would_recommend")]
        raw = {**raw_people, "most_interested": yes[:3], "least_interested": [v["id"] for v in voices if v["stance"] == "no_need"][:3]}
    else:
        # the summary reads the cleaned answers, not the raw ones: shorter, and bounded if a model rambles
        if crowd:
            said = raw_people["people"]
        else:
            said = [{"id": v["id"], "stance": v["stance"], "quote": v["quote"], "objection": v["objection"],
                     "detail": v["detail"], **({"evidence": v["evidence"]} if v["basis"] == "data" else {})} for v in voices]
        spec = {"experts": [{"id": e["id"], "objections": [
                    {"point": o["point"], **({"evidence": o["evidence"]} if o["basis"] == "data" else {})} for o in e["objections"]]}
                for e in expert_list], "advocate": advocate or {}}
        s_prompt = prompts.synthesis_prompt(text, mode_card, market, context, {"people": said}, spec) + say_in
        raw = _ask(backend, prompts.SYSTEM, s_prompt, "synthesis", use_cache, calls, _report_usable)
    report = _clean_report(raw)
    emit("report", report)

    usage = {
        "calls": len([c for c in calls if not c["cached"]]),
        "cached_calls": len([c for c in calls if c["cached"]]),
        "input_tokens": sum(c.get("input_tokens", 0) for c in calls),
        "output_tokens": sum(c.get("output_tokens", 0) for c in calls),
        "by_call": calls,
    }
    result = {
        "text": text,
        "lang": lang,
        "mode": {"id": mode_card["id"], "title": mode_card["title"], "detail_label": mode_card["detail_label"]},
        "understood": understood,
        "markets": markets_public,
        "where": where if where in panel.WHERE else "all",
        "zone": geo,
        "zone_text": zone,
        "competitors": competitors,
        "counts": counts,
        "similar": similar,
        "people": voices,
        "reach": reach,
        "depth": "quick" if quick else ("full" if experts else "lean"),
        "crowd": crowd_info,
        "experts": expert_list,
        "advocate": advocate,
        "report": report,
        "warnings": warnings,
        "backend": {"name": backend.name, "model": backend.model or getattr(backend, "answered_by", ""),
                    "effort": getattr(backend, "effort", "")},
        "usage": usage,
    }
    emit("done", {"usage": usage, "warnings": warnings, "backend": result["backend"]})
    return result


def compare(text_a: str, text_b: str, **kwargs) -> dict:
    """Review two versions against the same panel and list where people changed their mind."""
    a = review(text_a, **kwargs)
    b = review(text_b, **kwargs)
    by_key = {p["key"] + p["country"]: p for p in b["people"]}
    changed, same = [], 0
    for p in a["people"]:
        q = by_key.get(p["key"] + p["country"])
        if not q:
            continue
        if p["stance"] != q["stance"]:
            changed.append({"label": p["label"], "country": p["country"], "weight": p["weight"],
                            "a": p["stance"], "b": q["stance"], "quote_a": p["quote"], "quote_b": q["quote"]})
        else:
            same += 1
    return {"a": a, "b": b, "changed": changed, "unchanged": same}
