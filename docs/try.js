"use strict";
// folksay in the browser: the table of who could afford a price, with no AI and nothing installed.
// The arithmetic below is the same as folksay/panel.py (a test in the repository compares the two).
// The only request this page makes is to the World Bank's public API, for the figures of one country.
(function (root) {
  const API = "https://api.worldbank.org/v2";
  const INDICATORS = {
    "SP.POP.TOTL": "population", "SP.POP.0014.TO.ZS": "age_0_14_pct", "SP.POP.1564.TO.ZS": "age_15_64_pct",
    "SP.POP.65UP.TO.ZS": "age_65_up_pct", "SP.URB.TOTL.IN.ZS": "urban_pct", "NY.GNP.PCAP.CD": "gni_per_person_usd",
    "SI.DST.FRST.20": "income_share_q1", "SI.DST.02ND.20": "income_share_q2", "SI.DST.03RD.20": "income_share_q3",
    "SI.DST.04TH.20": "income_share_q4", "SI.DST.05TH.20": "income_share_q5",
  };
  const RATE = "PA.NUS.FCRF", RATE_MAX_AGE = 3;
  const TIERS = [["low", 0.40, ["income_share_q1", "income_share_q2"]], ["middle", 0.40, ["income_share_q3", "income_share_q4"]], ["high", 0.20, ["income_share_q5"]]];
  const FIFTHS = [["q1", 0.20, ["income_share_q1"]], ["q2", 0.20, ["income_share_q2"]], ["q3", 0.20, ["income_share_q3"]],
                  ["q4", 0.20, ["income_share_q4"]], ["q5", 0.20, ["income_share_q5"]]];
  const SHORT_TIER = { low: "lower-income", middle: "middle-income", high: "higher-income", q1: "poorest-fifth", q2: "second-fifth",
                       q3: "middle-fifth", q4: "fourth-fifth", q5: "richest-fifth" };
  const SHORT_PLACE = { urban: "city", rural: "rural" }, SHORT_AGE = { working: "adults", senior: "over-65s", adult: "adults" };
  const BANDS = [["light", 0, 5], ["heavy", 5, 15], ["out", 15, null]];
  const MAX_TYPES = 12, MIN_WEIGHT = 0.01;

  // Python rounds halves to the even neighbour; do the same so both give the same table
  function pyRound(x, digits) {
    const m = Math.pow(10, digits || 0), v = x * m, f = Math.floor(v), d = v - f;
    const r = Math.abs(d - 0.5) < 1e-9 ? (f % 2 === 0 ? f : f + 1) : Math.round(v);
    return r / m;
  }
  const val = (fig, k) => (fig[k] ? fig[k].value : null);

  function buildPanel(fig, where) {
    const f = (k) => val(fig, k);
    const work = f("age_15_64_pct"), old = f("age_65_up_pct");
    const ages = work == null || old == null ? [["adult", 1]] : [["working", work / (work + old)], ["senior", old / (work + old)]];
    const urban = f("urban_pct");
    let places = urban == null ? [["any", "any", 1]] : [["urban", "city", urban / 100], ["rural", "countryside", 1 - urban / 100]];
    const scope = (where === "city" || where === "countryside") && urban != null ? where : "all";
    if (scope !== "all") places = places.filter((p) => p[1] === scope);
    const gni = f("gni_per_person_usd");
    const sharesOk = TIERS.every((t) => t[2].every((k) => f(k) != null));
    const split = (table) => table.map(([id, pop, keys]) => {
      const share = keys.reduce((s, k) => s + f(k), 0) / 100;
      return [id, pop, gni ? pyRound(gni * share / pop / 12) : null];
    });
    let tiers, fine;
    if (sharesOk) { tiers = split(TIERS); fine = scope !== "all" ? split(FIFTHS) : tiers; }
    else { tiers = fine = [["typical", 1, gni ? pyRound(gni / 12) : null]]; }
    let people = [];
    for (const [aid, aw] of ages) for (const [pid, , pw] of places) for (const [tid, tw, monthly] of (aid === "senior" ? tiers : fine)) {
      const short = [SHORT_TIER[tid] || "", SHORT_PLACE[pid] || "", SHORT_AGE[aid] || "adults"].filter(Boolean).join(" ");
      people.push({ key: pid + "-" + aid + "-" + tid, short, weight: aw * pw * tw, monthly_income_usd: monthly });
    }
    const floor = scope !== "all" ? MIN_WEIGHT / 5 : MIN_WEIGHT;
    const kept = people.filter((p) => p.weight >= floor);
    people = (kept.length ? kept : people).map((p, i) => [p, i]).sort((a, b) => b[0].weight - a[0].weight || a[1] - b[1]).map((x) => x[0]).slice(0, MAX_TYPES);
    const total = people.reduce((s, p) => s + p.weight, 0);
    people.forEach((p) => { p.weight = pyRound(p.weight / total, 3); if (scope !== "all") p.scope = scope; });
    return people;
  }

  const bandOf = (pct) => BANDS.find(([, lo, hi]) => pct >= lo && (hi == null || pct < hi))[0];

  function reach(people, fig, monthlyCost) {
    const pop = val(fig, "population"), kids = val(fig, "age_0_14_pct"), urban = val(fig, "urban_pct");
    let adults = pop != null && kids != null ? pop * (1 - kids / 100) : null;
    const scope = people.length ? people[0].scope : null;
    if (adults != null && scope && urban != null) adults *= scope === "city" ? urban / 100 : 1 - urban / 100;
    people.forEach((p) => {
      p.adults = adults != null ? pyRound(adults * p.weight) : null;
      p.cost_pct = monthlyCost && p.monthly_income_usd ? pyRound(100 * monthlyCost / p.monthly_income_usd, 1) : null;
      p.band = p.cost_pct != null ? bandOf(p.cost_pct) : null;
    });
  }

  function summary(people, price, times) {
    if (!people.some((p) => p.adults)) return null;
    const out = { price_usd: price || null, times_per_month: price ? times : null, monthly_cost_usd: price ? pyRound(price * times, 2) : null,
                  adults: people.reduce((s, p) => s + (p.adults || 0), 0), bands: null };
    if (price && people.some((p) => p.band)) {
      out.bands = BANDS.map(([b, lo, hi]) => ({ band: b, from_pct: lo, to_pct: hi,
        adults: people.filter((p) => p.band === b).reduce((s, p) => s + (p.adults || 0), 0), types: people.filter((p) => p.band === b).length }));
    }
    return out;
  }

  function rival(people, price, rivalPrice, times) {
    if (!rivalPrice) return null;
    const out = { price_usd: rivalPrice, monthly_cost_usd: pyRound(rivalPrice * times, 2), difference_pct: price ? pyRound(100 * (price - rivalPrice) / rivalPrice) : null, bands: null };
    const counted = people.filter((p) => p.adults && p.monthly_income_usd);
    if (counted.length) {
      const placed = counted.map((p) => [bandOf(100 * rivalPrice * times / p.monthly_income_usd), p.adults]);
      out.bands = BANDS.map(([b, lo, hi]) => ({ band: b, from_pct: lo, to_pct: hi, adults: placed.filter((x) => x[0] === b).reduce((s, x) => s + x[1], 0) }));
    }
    return out;
  }

  // everything above is plain arithmetic; a test runs it outside a browser
  const core = { buildPanel, reach, summary, rival, pyRound, INDICATORS };
  if (typeof module !== "undefined" && module.exports) { module.exports = core; return; }
  root.folksayTry = core;

  // ---------------------------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);
  const I18N = root.FOLKSAY_I18N || {};
  const CURRENCY = root.FOLKSAY_CURRENCY || {};  // ISO codes, only to label an amount; from folksay/worldbank.py
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  function stored() { try { return localStorage.getItem("folksay.lang"); } catch (e) { return null; } }
  function browserLang() {
    for (const want of navigator.languages || [navigator.language || "en"]) {
      const code = String(want).toLowerCase().split("-")[0];
      if (code === "en" || has(I18N, code)) return code;
    }
    return "en";
  }
  let lang = stored() || browserLang();
  if (lang !== "en" && !has(I18N, lang)) lang = "en";
  const fill = (s, k, v) => s.replace("{" + k + "}", () => String(v));
  function T(s, vars) {
    const table = has(I18N, lang) ? I18N[lang].strings : null;
    let out = (table && has(table, s) && table[s]) || s;
    if (vars) for (const [k, v] of Object.entries(vars)) out = fill(out, k, v);
    return out;
  }
  function el(tag, cls, txt) { const n = document.createElement(tag); if (cls) n.className = cls; if (txt != null) n.textContent = txt; return n; }
  function units(num, word) {
    for (const [unit, name] of (has(I18N, lang) && I18N[lang].big) || []) {
      const n = Number(num) * (word === "billion" ? 1e9 : 1e6) / unit;
      if (n >= 1) return (n < 10 ? String(Math.round(n * 100) / 100) : String(Math.round(n))) + " " + name;
    }
    return num + " " + T(word);
  }
  function headCount(n) {
    if (n >= 1e9) return units((n / 1e9).toFixed(1), "billion");
    if (n >= 1e6) return units((n / 1e6).toFixed(1), "million");
    return (n >= 1e4 ? Math.round(n / 1000) * 1000 : Math.round(n)).toLocaleString("en-US");
  }
  const money = (v) => Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  function shortName(p) {
    const w = has(I18N, lang) && I18N[lang].people;
    if (!w) return p.short;
    const [place, age, tier] = p.key.split("-");
    return fill(fill(fill(w.short, "age", w.age[age] || w.age.adult), "place", w.place[place] || ""), "income", w.income[tier] || "").replace(/\s+/g, " ").trim();
  }
  const BAND = {
    light: "Under 5% of their monthly income: about {n} adults",
    heavy: "Between 5% and 15% of their monthly income: about {n} adults",
    out: "Over 15% of their monthly income: about {n} adults",
  };

  async function get(path) {
    const res = await fetch(API + path, { credentials: "omit", referrerPolicy: "no-referrer" });
    if (!res.ok) throw new Error("http " + res.status);
    const data = await res.json();
    if (!Array.isArray(data) || data.length < 2) throw new Error("unexpected reply");
    return data[1];
  }
  async function latest(code, iso3) {
    const rows = await get("/country/" + iso3 + "/indicator/" + code + "?format=json&mrnev=1");
    const row = rows && rows[0];
    return row && row.value != null ? { value: Number(row.value), year: String(row.date || "") } : null;
  }
  const sheets = {};
  async function figures(iso3) {
    if (sheets[iso3]) return sheets[iso3];
    const fig = {};
    await Promise.all(Object.entries(INDICATORS).map(async ([code, name]) => { const v = await latest(code, iso3); if (v) fig[name] = v; }));
    sheets[iso3] = fig;
    return fig;
  }
  async function rate(iso3) {
    if (CURRENCY[iso3] === "USD") return { per_usd: 1, year: "" };
    // euro countries use the euro-area rate: a country's own series can still be in the money it had before
    const found = await latest(RATE, CURRENCY[iso3] === "EUR" ? "EMU" : iso3);
    if (!found || !(found.value > 0)) return null;
    if (/^\d+$/.test(found.year) && Number(found.year) < new Date().getFullYear() - RATE_MAX_AGE) return null;
    return { per_usd: found.value, year: found.year };
  }

  const num = (id) => { const v = parseFloat($(id).value.trim().replace(",", ".")); return v > 0 && isFinite(v) ? v : null; };
  let turn = 0;
  function note(text, cls) { const out = $("out"); out.replaceChildren(el("p", cls || "note", text)); }

  async function show() {
    const mine = ++turn;
    const iso3 = $("country").value, name = $("country").selectedOptions[0] ? $("country").selectedOptions[0].textContent : "";
    if (!iso3) return;
    note(T("Looking up public figures"));
    let fig, fx = null;
    let price = num("price"), other = num("rival");
    const times = Math.min(num("times") || 1, 100), local = $("currency").value === "local";
    try {
      fig = await figures(iso3);
      if (local && (price || other)) fx = await rate(iso3);
    } catch (e) {
      if (mine === turn) note(T("The World Bank did not answer. Try again in a moment."), "error");
      return;
    }
    if (mine !== turn) return;
    const out = $("out");
    out.replaceChildren();
    const typed = price;
    if (local && (price || other)) {
      if (fx) { price = price ? price / fx.per_usd : null; other = other ? other / fx.per_usd : null; }
      else {
        out.appendChild(el("p", "error", T("The World Bank has no exchange rate for {country} right now, so the price in local money could not be used. Give it in US dollars.", { country: name })));
        price = other = null;
      }
    }
    const people = buildPanel(fig, $("where").value);
    reach(people, fig, price ? price * times : null);
    const sum = summary(people, price, times);
    if (!sum) { out.appendChild(el("p", "error", T("The World Bank has too few figures for this country to count its adults."))); return; }
    const box = out.appendChild(el("div", "reach"));
    box.appendChild(el("h2", null, T("Who could afford it")));
    let lead = T("Worked out by folksay from World Bank figures, with no AI involved. National averages in US dollars: rough, and the same every time you run it.");
    if (local && fx && typed) {
      lead += " " + T("{amount} {code} each time is about US${usd}, at the World Bank's average official rate for {year}. A yearly average, not today's rate.",
        { amount: money(typed), code: CURRENCY[iso3] || T("in local money"), usd: money(price), year: fx.year });
    }
    lead += " " + (sum.monthly_cost_usd
      ? T("One customer would pay about US${cost} a month (US${price}, {times} a month).", { cost: money(sum.monthly_cost_usd), price: money(sum.price_usd), times: money(times) })
      : T("Give a price to see what share of each group's income it would take."));
    box.appendChild(el("p", "note", lead));
    if (!people.some((p) => p.monthly_income_usd && !p.key.endsWith("-typical"))) {
      box.appendChild(el("p", "note", T("The World Bank has no income split for {country}, so everyone on the panel has the same average income.", { country: name })));
    }
    if (sum.bands) {
      const ul = box.appendChild(el("ul", "bands"));
      sum.bands.forEach((b) => ul.appendChild(el("li", b.band, T(BAND[b.band], { n: headCount(b.adults) }))));
    }
    const rows = box.appendChild(el("ul", "rows"));
    people.filter((p) => p.adults).forEach((p) => {
      const vars = { who: cap(shortName(p)), n: headCount(p.adults), income: p.monthly_income_usd ? p.monthly_income_usd.toLocaleString("en-US") : "", pct: p.cost_pct };
      rows.appendChild(el("li", p.band || "", p.cost_pct != null ? T("{who}: about {n} adults, about US${income} a month each. This would take {pct}% of it", vars)
        : p.monthly_income_usd ? T("{who}: about {n} adults, about US${income} a month each", vars) : T("{who}: about {n} adults", vars)));
    });
    if (sum.bands) box.appendChild(el("p", "note", T("The 5% and 15% lines are a reading aid, not a rule. What people will pay for depends on what it replaces.")));
    const r = rival(people, price, other, times);
    if (r) {
      const d = r.difference_pct;
      const text = d == null ? "Rivals charge about US${rival} each time."
        : Math.abs(d) < 5 ? "Rivals charge about US${rival} each time, about the same as you."
        : d > 0 ? "Rivals charge about US${rival} each time: your price is {pct}% higher." : "Rivals charge about US${rival} each time: your price is {pct}% lower.";
      const rb = out.appendChild(el("div", "reach"));
      rb.appendChild(el("h2", null, T("What it is up against")));
      const ul = rb.appendChild(el("ul"));
      ul.appendChild(el("li", null, T(text, { rival: money(r.price_usd), pct: d == null ? "" : Math.abs(d) })));
      if (r.bands) {
        const [a, b, c] = r.bands.map((x) => headCount(x.adults));
        ul.appendChild(el("li", null, T("At their price, about {a} adults would spend under 5% of their income on it, {b} between 5% and 15%, and {c} more than 15%.", { a, b, c })));
      }
    }
    const years = Object.values(fig).map((v) => v.year).filter(Boolean).sort();
    out.appendChild(el("p", "note small", T("Sources") + ": The World Bank: World Development Indicators (data.worldbank.org), CC BY 4.0. " +
      T("Figures from {from} to {to}. Shares of adults assume age, place and income are independent. They are rough.", { from: years[0] || "", to: years[years.length - 1] || "" })));
  }

  function applyLang() {
    document.documentElement.lang = lang;
    document.documentElement.dir = has(I18N, lang) ? I18N[lang].dir : "ltr";
    document.querySelectorAll("[data-i18n]").forEach((n) => {
      if (!n.dataset.en) n.dataset.en = n.textContent;
      n.textContent = T(n.dataset.en);
    });
  }

  async function start() {
    const pick = $("langs");
    [["en", "English"]].concat(Object.entries(I18N).map(([code, t]) => [code, t.name])).forEach(([code, name]) => {
      const o = el("option", null, name); o.value = code; o.selected = code === lang; pick.appendChild(o);
    });
    pick.addEventListener("change", () => { lang = pick.value; try { localStorage.setItem("folksay.lang", lang); } catch (e) { /* private mode */ } applyLang(); if ($("out").children.length) show(); });
    applyLang();
    $("form").addEventListener("submit", (e) => { e.preventDefault(); show(); });
    try {
      const rows = await get("/country?format=json&per_page=400");
      const list = rows.filter((r) => (r.region || {}).value !== "Aggregates").sort((a, b) => a.name.localeCompare(b.name));
      const sel = $("country");
      list.forEach((r) => { const o = el("option", null, r.name); o.value = r.id; sel.appendChild(o); });
      const want = new URLSearchParams(location.search).get("country");
      if (want && list.some((r) => r.id === want.toUpperCase())) sel.value = want.toUpperCase();
      $("go").disabled = false;
    } catch (e) {
      note(T("The World Bank did not answer. Try again in a moment."), "error");
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})(typeof window !== "undefined" ? window : globalThis);
