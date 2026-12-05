"""Turn a review result into Markdown or a single self-contained HTML file."""

from __future__ import annotations

import copy
from html import escape
from typing import List

from . import i18n, panel

STANCE_LABEL = {
    "would_buy": "Would buy",
    "hesitates": "Not sure",
    "uses_something_else": "Uses something else",
    "would_recommend": "Would recommend it",
    "no_need": "Not for me",
}
DISCLAIMER = i18n.DISCLAIMER["en"]
SHARE = {
    None: "about {pct}% of adults in {country}",
    "city": "about {pct}% of city adults in {country}",
    "countryside": "about {pct}% of countryside adults in {country}",
}
FIND_OUT = "Not in your sentence: find out first"
EMPTY = "The model did not name any. Send the idea again."
REACH = "Who could afford it"
REACH_NOTE = "Worked out by folksay from World Bank figures, with no AI involved. National averages in US dollars: rough, and the same every time you run it."
REACH_COST = "One customer would pay about US${cost} a month (US${price}, {times} a month)."
REACH_NO_PRICE = "Give a price to see what share of each group's income it would take (--price, or the options on the page)."
REACH_ROW = "{who}: about {n} adults, about US${income} a month each"
REACH_ROW_COST = "{who}: about {n} adults, about US${income} a month each. This would take {pct}% of it"
REACH_ROW_PLAIN = "{who}: about {n} adults"
BAND = {
    "light": "Under 5% of their monthly income: about {n} adults",
    "heavy": "Between 5% and 15% of their monthly income: about {n} adults",
    "out": "Over 15% of their monthly income: about {n} adults",
}
LOCAL = "{amount} {code} each time is about US${usd}, at the World Bank's average official rate for {year}. A yearly average, not today's rate."
LOCAL_MONEY = "in local money"
RIVALS = "What it is up against"
RIVALS_NOTE = "Worked out by folksay from what you told it, with no AI involved. No business is named or looked up."
RIVAL_HIGHER = "Rivals charge about US${rival} each time: your price is {pct}% higher."
RIVAL_LOWER = "Rivals charge about US${rival} each time: your price is {pct}% lower."
RIVAL_SAME = "Rivals charge about US${rival} each time, about the same as you."
RIVAL_ONLY = "Rivals charge about US${rival} each time."
RIVAL_BANDS = "At their price, about {a} adults would spend under 5% of their income on it, {b} between 5% and 15%, and {c} more than 15%."
SIMILAR = "{n} {kind} counted within {m} m of the centre of your area, from OpenStreetMap. Coverage is uneven, so treat it as a minimum."
BAND_NOTE = "The 5% and 15% lines are a reading aid, not a rule. What people will pay for depends on what it replaces."
TALLY = "Tick a box for each person you ask. Fill it in when they give the answer that changes the plan."
TYPICAL = "Problems of the kind that stop businesses like this one. They are not a forecast."
WB_NOTE = "Income per person is folksay's own estimate from World Bank figures, not a World Bank figure."


MAX_PEOPLE, MAX_NAME, MAX_TEXT = 40, 80, 4000


def _readable(result: dict) -> dict:
    """Copy of the result in the interface language, where ids the model wrote
    (P1, P2...) read as short names."""
    lang = i18n.pick(result.get("lang"))
    # A saved result can come back through the page, so its size is bounded here: names are
    # swapped into every text, and without a limit a crafted file could grow without end.
    people = [
        {**p, "short": str(i18n.person_short(p, lang))[:MAX_NAME], "label": str(i18n.person_label(p, lang))[:MAX_NAME * 2]}
        for p in result["people"][:MAX_PEOPLE]
    ]

    def walk(x):
        if isinstance(x, str):
            return panel.readable(x[:MAX_TEXT], people)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            keep = ("most_interested", "least_interested", "id", "key", "short", "label", "country")
            return {k: (v if k in keep else walk(v)) for k, v in x.items()}
        return x

    out = copy.copy(result)
    out["lang"] = lang
    out["people"] = walk(people)
    for part in ("experts", "advocate", "report"):
        out[part] = walk(result.get(part))
    return out


def _label(result: dict, pid: str) -> str:
    for p in result["people"]:
        if p["id"] == pid:
            return p.get("short") or p["label"]
    for e in result["experts"]:
        if e["id"] == pid:
            return i18n.tr(result.get("lang", "en"), e["name"])
    return pid


def sources(result: dict) -> List[str]:
    out = sorted({m["source"] for m in result["markets"]})
    if result.get("zone") or result.get("counts"):
        out.append(
            i18n.tr(
                i18n.pick(result.get("lang")),
                "Map and area counts © OpenStreetMap contributors (ODbL), openstreetmap.org/copyright",
            )
        )
    return out


class _Words:
    """Shared wording for both renderers, in the result's language."""

    def __init__(self, result: dict):
        self.lang = result["lang"]
        self.r = result

    def __call__(self, text: str, **kw) -> str:
        out = i18n.tr(self.lang, text)
        if not kw:
            return out
        try:
            return out.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text.format(**kw)  # a translation with a wrong placeholder falls back to English

    def share(self, p: dict) -> str:
        if p.get("asked"):
            split = ", ".join(f"{n} {self(STANCE_LABEL[st]).lower()}" for st, n in p["split"].items())
            return self("{k} of the {n} people asked", k=p["asked"], n=(self.r.get("crowd") or {}).get("answered", p["asked"])) + f" ({split})"
        return self(SHARE.get(p.get("scope"), SHARE[None]), pct=f"{p['weight'] * 100:.0f}", country=p["country"])

    def reach(self):
        """(lead lines, one line per kind of person, band lines). Empty when nothing could be counted."""
        r = self.r.get("reach")
        if not r:
            return [], [], []
        n = lambda v: i18n.number(v, self.lang)  # noqa: E731
        g = lambda v: f"{v:,.2f}".rstrip("0").rstrip(".")  # noqa: E731
        lead = [self(REACH_NOTE)]
        loc = r.get("local")
        if loc and loc.get("price") and r.get("price_usd"):
            lead.append(self(LOCAL, amount=g(loc["price"]), code=loc.get("code") or self(LOCAL_MONEY), usd=g(r["price_usd"]), year=loc.get("year") or ""))
        if r.get("monthly_cost_usd"):
            lead.append(self(REACH_COST, cost=g(r["monthly_cost_usd"]), price=g(r["price_usd"]), times=g(r["times_per_month"])))
        else:
            lead.append(self(REACH_NO_PRICE))
        rows = []
        for p in self.r["people"]:
            if not p.get("adults"):
                continue
            who = p.get("short") or p["label"]
            who = who[:1].upper() + who[1:]
            if p.get("cost_pct") is not None:
                rows.append(self(REACH_ROW_COST, who=who, n=n(p["adults"]), income=f"{p['monthly_income_usd']:,}", pct=f"{p['cost_pct']:g}"))
            elif p.get("monthly_income_usd"):
                rows.append(self(REACH_ROW, who=who, n=n(p["adults"]), income=f"{p['monthly_income_usd']:,}"))
            else:
                rows.append(self(REACH_ROW_PLAIN, who=who, n=n(p["adults"])))
        bands = [self(BAND[b["band"]], n=n(b["adults"])) for b in r.get("bands") or [] if b.get("band") in BAND]
        if bands:
            bands.append(self(BAND_NOTE))
        return lead, rows, bands

    def rivals(self) -> List[str]:
        """Lines on the competition, from the rivals' price and the count of similar places. No model."""
        out = []
        n = lambda v: i18n.number(v, self.lang)  # noqa: E731
        g = lambda v: f"{v:,.2f}".rstrip("0").rstrip(".")  # noqa: E731
        rival = (self.r.get("reach") or {}).get("rival")
        if rival:
            d = rival.get("difference_pct")
            text = RIVAL_ONLY if d is None else RIVAL_SAME if abs(d) < 5 else RIVAL_HIGHER if d > 0 else RIVAL_LOWER
            out.append(self(text, rival=g(rival["price_usd"]), pct=abs(d) if d is not None else ""))
            if rival.get("bands"):
                a, b, c = (x["adults"] for x in rival["bands"])
                out.append(self(RIVAL_BANDS, a=n(a), b=n(b), c=n(c)))
        s = self.r.get("similar")
        if s and s.get("count") is not None:
            out.append(self(SIMILAR, n=f"{s['count']:,}", kind=self(s["label"]), m=s["radius_m"]))
        return out

    def basis(self, item: dict) -> str:
        if item.get("basis") == "data" and item.get("evidence"):
            return f"{self('Data')}: {item['evidence']}"
        return self("Assumption, not backed by a figure")

    def note(self) -> str:
        if self.r.get("crowd"):
            return self("A simulated crowd of {n} individual people, asked ten at a time. Each card is one kind of person: how its people answered, and one of their answers. An experiment, not a survey.", n=self.r["crowd"]["answered"])
        return self("Simulated people, each answering alone. They did not talk to each other.")

    def unknowns(self) -> List[str]:
        r = self.r
        out = list(r["report"]["unknowns"])
        if r.get("crowd"):
            out.append(self("The crowd is one model writing many short answers. A hundred answers are not a hundred opinions, and the counts are not a poll."))
        for m in r["markets"]:
            facts = "; ".join(i18n.fact(f, self.lang) for f in m["facts"])
            lead = self("Figures for {country} are national averages and hide differences inside the country", country=m["name"])
            out.append(f"{lead}: {facts}")
        out.append(self("Shares of adults assume age, place and income are independent. They are rough."))
        out.append(self(WB_NOTE))
        if r.get("counts"):
            c = r["counts"]
            rows = ", ".join(f"{self(k)}: {v}" for k, v in c["counts"].items())
            out.append(f"{self('Mapped places within {m} m (OpenStreetMap, a lower bound)', m=c['radius_m'])}: {rows}")
        return out + list(r["warnings"])

    def disclaimer(self) -> str:
        return i18n.DISCLAIMER.get(self.lang) or i18n.DISCLAIMER["en"]

    def model_line(self) -> str:
        r, u = self.r, self.r["usage"]
        effort = f" ({r['backend']['effort']})" if r["backend"].get("effort") else ""
        return (
            f"{self('Model')}: {r['backend']['name']} {r['backend']['model']}{effort} · {u['calls']} {self('calls')} · "
            f"{u['input_tokens']:,} {self('tokens in')}, {u['output_tokens']:,} {self('out')}"
        )


def to_markdown(result: dict) -> str:
    result = _readable(result)
    _ = _Words(result)
    r = result["report"]
    L: List[str] = [f"# folksay · {_(result['mode']['title'])}", "", f"> {result['text']}", ""]
    L += [f"## {_('Your idea, as we understood it')}", "", result["understood"] or f"_{_('(the model gave no summary)')}_", ""]
    lead, rows, bands = _.reach()
    if rows:
        L += [f"## {_(REACH)}", "", f"_{' '.join(lead)}_", ""] + [f"- {x}" for x in bands[:-1]]
        L += ([""] if bands else []) + [f"- {x}" for x in rows] + ([""] + [f"_{bands[-1]}_"] if bands else []) + [""]
    rivals = _.rivals()
    if rivals:
        L += [f"## {_(RIVALS)}", "", f"_{_(RIVALS_NOTE)}_", ""] + [f"- {x}" for x in rivals] + [""]
    # the tests come before the problems: they are what the owner can act on this week
    if r["tests"]:
        L += [f"## {_('Three tests for this week')}", "", f"_{_(TALLY)}_", ""]
    for i, t in enumerate(r["tests"], 1):
        L.append(
            f"{i}. **{_('Who')}:** {t['who']}  \n   **{_('Ask')}:** {t['ask']}  \n"
            f"   **{_('Change the plan if')}:** {t['changes_decision_if']}  \n   {'☐ ' * 10}".rstrip()
        )
    if r["tests"]:
        L.append("")
    L += [f"## {_('What can stop it')}", "", f"_{_(TYPICAL)}_", ""]
    for i, b in enumerate(r["blockers"], 1):
        tag = f" _{_(FIND_OUT)}._" if b.get("kind") == "not_stated" else ""
        L.append(f"{i}. **{b['title']}.**{tag} {b['why']} _({_.basis(b)})_")
    if not r["blockers"]:
        L.append(f"_{_(EMPTY)}_")
    if r["improvements"]:
        L += ["", f"## {_('Concrete improvements')}", ""]
    for imp in r["improvements"]:
        ref = f" ({_('for problem {n}', n=imp['for_blocker'])})" if imp.get("for_blocker") else ""
        L.append(f"- {imp['change']}{ref}")
    if r["disagreements"]:
        L += ["", f"## {_('Where opinions differ')}", ""] + [f"- {d}" for d in r["disagreements"]]
    # the people come after the answer: what to test and what can stop it are what the reader came for
    L += ["", f"## {_('What people said')}", "", f"_{_.note()}_", ""]
    for p in result["people"]:
        L.append(f"**{p['short']}** ({p['label']}) · {_.share(p)} · _{_(STANCE_LABEL[p['stance']])}_")
        L.append(f"> “{p['quote']}”")
        if p["objection"]:
            L.append(f"- {_('What holds me back')}: {p['objection']}")
        if p["detail"]:
            L.append(f"- {_(result['mode']['detail_label'])}: {p['detail']}")
        L.append(f"- {_.basis(p)}")
        L.append("")
    if r["most_interested"] or r["least_interested"]:
        L += [f"## {_('Who would want it most and least')}", "", f"_{_('Hypotheses to test, not findings.')}_", ""]
        if r["most_interested"]:
            L.append(f"- {_('Most')}: " + "; ".join(_label(result, i) for i in r["most_interested"]))
        if r["least_interested"]:
            L.append(f"- {_('Least')}: " + "; ".join(_label(result, i) for i in r["least_interested"]))
        L.append("")
    if result["experts"]:
        L += [f"## {_('What the specialists saw')}", ""]
        for e in result["experts"]:
            L.append(f"**{_(e['name'])}**")
            L += [f"- {o['point']} _({_.basis(o)})_" for o in e["objections"]]
            L.append("")
        if result.get("advocate") and result["advocate"]["case"]:
            L += [f"**{_('The case for it')}:** {result['advocate']['case']}", ""]
    L += [f"## {_('What this review does not know')}", ""]
    L += [f"- {u}" for u in _.unknowns()]
    L += ["", "---", "", _.disclaimer(), "", f"{_('Sources')}: " + " · ".join(sources(result))]
    L.append("\n" + _.model_line())
    return "\n".join(L) + "\n"


CSS = """
:root{--bg:#faf8f5;--card:#fff;--ink:#1f1d1a;--soft:#6b665e;--line:#e7e2da;--accent:#d93a2b}
@media(prefers-color-scheme:dark){:root{--bg:#171614;--card:#201f1c;--ink:#ece8e1;--soft:#a39d92;--line:#33312d;--accent:#ff6b5e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:760px;margin:0 auto;padding:40px 20px 80px}h1{font-size:1.1rem;color:var(--soft);font-weight:500;margin:0}
h2{font-size:1.05rem;margin:2.2em 0 .7em}blockquote{margin:.6em 0 0;font-size:1.5rem;line-height:1.3;font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.who{font-size:.8rem;color:var(--soft)}.quote{margin:.5em 0;font-size:1.02rem}.meta{font-size:.82rem;color:var(--soft);margin:.25em 0 0}
.tag{display:inline-block;font-size:.72rem;padding:2px 8px;border-radius:99px;border:1px solid var(--line);color:var(--soft);margin-inline-start:6px}
.tag.would_buy,.tag.would_recommend{color:var(--accent);border-color:var(--accent)}
.tally{display:flex;gap:8px;margin:.6em 0 .2em}.tally i{width:18px;height:18px;border:1.5px solid var(--soft);border-radius:4px;display:block}
.kit li{margin-bottom:1.1em}@media print{body{background:#fff}.card{break-inside:avoid}}
li{margin:.45em 0}.note{color:var(--soft);font-size:.85rem}footer{margin-top:3em;border-top:1px solid var(--line);padding-top:1em;color:var(--soft);font-size:.82rem}
"""


def to_html(result: dict) -> str:
    e = escape
    result = _readable(result)
    _ = _Words(result)
    r = result["report"]
    note = _.note()
    H: List[str] = [
        f"<!doctype html><html lang='{_.lang}' dir='{i18n.direction(_.lang)}'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>folksay · {e(result['text'][:60])}</title><style>{CSS}</style></head><body><main>",
        f"<h1>folksay · {e(_(result['mode']['title']))}</h1><blockquote>{e(result['text'])}</blockquote>",
        f"<h2>{e(_('Your idea, as we understood it'))}</h2><p>{e(result['understood'] or _('(the model gave no summary)'))}</p>",
    ]
    P: List[str] = [f"<h2>{e(_('What people said'))}</h2><p class='note'>{e(note)}</p><div class='grid'>"]
    for p in result["people"]:
        P.append(
            f"<div class='card'><div class='who'><strong>{e(p['short'])}</strong>"
            f"<span class='tag {p['stance']}'>{e(_(STANCE_LABEL[p['stance']]))}</span></div>"
            f"<p class='quote'>“{e(p['quote'])}”</p>"
            + (f"<p class='meta'>{e(_('What holds me back'))}: {e(p['objection'])}</p>" if p["objection"] else "")
            + (f"<p class='meta'>{e(_(result['mode']['detail_label']))}: {e(p['detail'])}</p>" if p["detail"] else "")
            + f"<p class='meta'>{e(_.share(p))} · {e(p['label'])}</p><p class='meta'>{e(_.basis(p))}</p></div>"
        )
    P.append("</div>")
    if r["most_interested"] or r["least_interested"]:
        P.append(f"<h2>{e(_('Who would want it most and least'))}</h2><p class='note'>{e(_('Hypotheses to test, not findings.'))}</p><ul>")
        if r["most_interested"]:
            P.append(f"<li>{e(_('Most'))}: " + e("; ".join(_label(result, i) for i in r["most_interested"])) + "</li>")
        if r["least_interested"]:
            P.append(f"<li>{e(_('Least'))}: " + e("; ".join(_label(result, i) for i in r["least_interested"])) + "</li>")
        P.append("</ul>")
    lead, rows, bands = _.reach()
    if rows:
        H.append(f"<h2>{e(_(REACH))}</h2><p class='note'>{e(' '.join(lead))}</p>")
        if bands:
            H.append("<ul class='bands'>" + "".join(f"<li><strong>{e(x)}</strong></li>" for x in bands[:-1]) + "</ul>")
        H.append("<ul>" + "".join(f"<li>{e(x)}</li>" for x in rows) + "</ul>")
        if bands:
            H.append(f"<p class='note'>{e(bands[-1])}</p>")
    rivals = _.rivals()
    if rivals:
        H.append(f"<h2>{e(_(RIVALS))}</h2><p class='note'>{e(_(RIVALS_NOTE))}</p><ul>" + "".join(f"<li>{e(x)}</li>" for x in rivals) + "</ul>")
    if r["tests"]:
        H.append(f"<h2>{e(_('Three tests for this week'))}</h2><p class='note'>{e(_(TALLY))}</p><ol class='kit'>")
        H += [
            f"<li><strong>{e(t['who'])}</strong><br>{e(t['ask'])}<br>"
            f"<span class='note'>{e(_('Change the plan if'))}: {e(t['changes_decision_if'])}</span>"
            f"<div class='tally' aria-hidden='true'>{'<i></i>' * 10}</div></li>"
            for t in r["tests"]
        ]
        H.append("</ol>")
    H.append(f"<h2>{e(_('What can stop it'))}</h2><p class='note'>{e(_(TYPICAL))}</p>")
    if r["blockers"]:
        H.append("<ol>")
        H += [f"<li><strong>{e(b['title'])}.</strong>" + (f" <span class='tag'>{e(_(FIND_OUT))}</span>" if b.get("kind") == "not_stated" else "")
              + f" {e(b['why'])} <span class='note'>({e(_.basis(b))})</span></li>" for b in r["blockers"]]
        H.append("</ol>")
    else:
        H.append(f"<p class='note'>{e(_(EMPTY))}</p>")
    if r["improvements"]:
        H.append(f"<h2>{e(_('Concrete improvements'))}</h2><ul>")
        H += [f"<li>{e(i['change'])}</li>" for i in r["improvements"]]
        H.append("</ul>")
    if r["disagreements"]:
        H.append(f"<h2>{e(_('Where opinions differ'))}</h2><ul>" + "".join(f"<li>{e(d)}</li>" for d in r["disagreements"]) + "</ul>")
    H += P
    if result["experts"]:
        H.append(f"<h2>{e(_('What the specialists saw'))}</h2>")
        for ex in result["experts"]:
            H.append(f"<p><strong>{e(_(ex['name']))}</strong></p><ul>")
            H += [f"<li>{e(o['point'])} <span class='note'>({e(_.basis(o))})</span></li>" for o in ex["objections"]]
            H.append("</ul>")
        if result.get("advocate") and result["advocate"]["case"]:
            H.append(f"<p><strong>{e(_('The case for it'))}:</strong> {e(result['advocate']['case'])}</p>")
    H.append(f"<h2>{e(_('What this review does not know'))}</h2><ul>")
    H += [f"<li>{e(u)}</li>" for u in _.unknowns()]
    H.append(
        f"</ul><footer><p>{e(_.disclaimer())}</p><p>{e(_('Sources'))}: {e(' · '.join(sources(result)))}</p>"
        f"<p>{e(_.model_line())}</p></footer></main></body></html>"
    )
    return "".join(H)
