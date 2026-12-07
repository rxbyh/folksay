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

  // rest: an array that receives the types left out of the panel, so head counts can still include them
  function buildPanel(fig, where, rest) {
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
    let left = kept.length ? people.filter((p) => p.weight < floor) : [];
    const sorted = (kept.length ? kept : people).map((p, i) => [p, i]).sort((a, b) => b[0].weight - a[0].weight || a[1] - b[1]).map((x) => x[0]);
    people = sorted.slice(0, MAX_TYPES);
    left = sorted.slice(MAX_TYPES).concat(left);
    // the real share, not rescaled to add up to 1: the types left out must not be credited to the others
    const within = places.reduce((t, x) => t + x[2], 0) || 1;  // 1 for the whole country, else that half's share
    people.concat(left).forEach((p) => { p.weight = pyRound(p.weight / within, 3); if (scope !== "all") p.scope = scope; });
    if (rest) left.forEach((p) => rest.push(p));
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

  function summary(asked, price, times, rest) {
    const people = asked.concat(rest || []);
    if (!people.some((p) => p.adults)) return null;
    const out = { price_usd: price || null, times_per_month: price ? times : null, monthly_cost_usd: price ? pyRound(price * times, 2) : null,
                  adults: people.reduce((s, p) => s + (p.adults || 0), 0), bands: null };
    if (price && people.some((p) => p.band)) {
      out.bands = BANDS.map(([b, lo, hi]) => ({ band: b, from_pct: lo, to_pct: hi,
        adults: people.filter((p) => p.band === b).reduce((s, p) => s + (p.adults || 0), 0), types: asked.filter((p) => p.band === b).length }));
    }
    return out;
  }

  function rival(people, price, rivalPrice, times, rest) {
    people = people.concat(rest || []);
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
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  // numbers the way the reader's language writes them, always with Western digits
  function nf(v, digits) {
    try { return new Intl.NumberFormat(lang === "ar" ? "ar-u-nu-latn" : lang, { maximumFractionDigits: digits == null ? 2 : digits }).format(v); }
    catch (e) { return String(Math.round(v * 100) / 100); }
  }
  function units(v, word) {
    for (const [unit, name] of (has(I18N, lang) && I18N[lang].big) || []) {
      const n = v * (word === "billion" ? 1e9 : 1e6) / unit;
      if (n >= 1) return nf(n, n < 10 ? 2 : 0) + " " + name;
    }
    return nf(v, 1) + " " + T(word);
  }
  function headCount(n) {
    if (n >= 1e9) return units(n / 1e9, "billion");
    if (n >= 1e6) return units(n / 1e6, "million");
    return nf(n >= 1e4 ? Math.round(n / 1000) * 1000 : Math.round(n), 0);
  }
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  function shortName(p) {
    const w = has(I18N, lang) && I18N[lang].people;
    if (!w) return p.short;
    const [place, age, tier] = p.key.split("-");
    return fill(fill(fill(w.short, "age", w.age[age] || w.age.adult), "place", w.place[place] || ""), "income", w.income[tier] || "").replace(/\s+/g, " ").trim();
  }
  const BAND = {
    light: ["Easy to pay", "Under 5% of their monthly income: about {n} adults"],
    heavy: ["A stretch", "Between 5% and 15% of their monthly income: about {n} adults"],
    out: ["Out of reach", "Over 15% of their monthly income: about {n} adults"],
  };

  async function get(path) {
    const stop = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = stop ? setTimeout(() => stop.abort(), 15000) : null;
    try {
      const res = await fetch(API + path, { credentials: "omit", referrerPolicy: "no-referrer", signal: stop ? stop.signal : undefined });
      if (!res.ok) throw new Error("http " + res.status);
      const data = await res.json();
      if (!Array.isArray(data) || data.length < 2) throw new Error("unexpected reply");
      return data[1];
    } finally { if (timer) clearTimeout(timer); }
  }
  async function latest(code, iso3) {
    const path = "/country/" + iso3 + "/indicator/" + code + "?format=json&mrnev=1";
    let rows;
    try { rows = await get(path); } catch (e) { rows = await get(path); }  // one more try: a single slow answer should not lose the table
    const row = rows && rows[0];
    return row && row.value != null ? { value: Number(row.value), year: String(row.date || "") } : null;
  }
  const sheets = {}, rates = {};
  function figures(iso3) {
    if (!sheets[iso3]) {
      sheets[iso3] = (async () => {
        const fig = {};
        await Promise.all(Object.entries(INDICATORS).map(async ([code, name]) => { const v = await latest(code, iso3); if (v) fig[name] = v; }));
        return fig;
      })();
      sheets[iso3].catch(() => { delete sheets[iso3]; });
    }
    return sheets[iso3];
  }
  function rate(iso3) {
    if (!rates[iso3]) {
      rates[iso3] = (async () => {
        if (CURRENCY[iso3] === "USD") return { per_usd: 1, year: "" };
        // euro countries use the euro-area rate: a country's own series can still be in the money it had before
        const found = await latest(RATE, CURRENCY[iso3] === "EUR" ? "EMU" : iso3);
        if (!found || !(found.value > 0)) return null;
        if (/^\d+$/.test(found.year) && Number(found.year) < new Date().getFullYear() - RATE_MAX_AGE) return null;
        return { per_usd: found.value, year: found.year };
      })();
      rates[iso3].catch(() => { delete rates[iso3]; });
    }
    return rates[iso3];
  }

  // "4,50", "4.50" and "1,234.50" are numbers; "abc", "0" and "-5" are not. Digits of other scripts count.
  function readNumber(id) {
    const box = $(id);
    let raw = box.value.trim().replace(/\s/g, "");
    raw = raw.replace(/[٠-٩]/g, (d) => d.charCodeAt(0) - 0x660).replace(/[۰-۹]/g, (d) => d.charCodeAt(0) - 0x6f0).replace(/[०-९]/g, (d) => d.charCodeAt(0) - 0x966);
    box.removeAttribute("aria-invalid");
    if (!raw) return { value: null, ok: true };
    let v = NaN;
    if (/^\d+([.,]\d{1,2})?$/.test(raw)) v = parseFloat(raw.replace(",", "."));
    else if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(raw)) v = parseFloat(raw.replace(/,/g, ""));
    else if (/^\d{1,3}(\.\d{3})+(,\d+)?$/.test(raw)) v = parseFloat(raw.replace(/\./g, "").replace(",", "."));
    else if (/^\d+[.,]\d+$/.test(raw)) v = parseFloat(raw.replace(",", "."));
    if (!(v > 0) || !isFinite(v) || v > 1e9) { box.setAttribute("aria-invalid", "true"); return { value: null, ok: false }; }
    return { value: v, ok: true };
  }

  let turn = 0, shown = false;
  function status(text, cls) { const out = $("out"); clear(out); const p = out.appendChild(el("p", cls || "note", text)); if (cls === "error") p.setAttribute("role", "alert"); }
  function tenths(parts) {  // three shares as whole numbers out of 10 that add up to 10
    const total = parts.reduce((s, x) => s + x, 0) || 1;
    const exact = parts.map((x) => 10 * x / total), out = exact.map(Math.floor);
    let left = 10 - out.reduce((s, x) => s + x, 0);
    exact.map((x, i) => [x - Math.floor(x), i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left > 0) { out[i] += 1; left -= 1; } });
    return out;
  }

  async function show() {
    const mine = ++turn;
    const sel = $("country"), iso3 = sel.value, name = sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : "";
    if (!iso3) return;
    const p = readNumber("price"), r = readNumber("rival");
    if (!p.ok || !r.ok) { status(T("Type a number, like 120 or 4.50."), "error"); $(!p.ok ? "price" : "rival").focus(); return; }
    let price = p.value, other = r.value;
    // "only once" sets one payment against one month of income
    const once = $("times").value === "once", times = once ? 1 : Number($("times").value) || 1, local = $("currency").value === "local";
    remember();
    status(T("Looking up public figures"));
    $("out").setAttribute("aria-busy", "true");
    let fig, fx = null;
    try {
      fig = await figures(iso3);
      if (local) fx = await rate(iso3);
    } catch (e) {
      if (mine === turn) { $("out").removeAttribute("aria-busy"); status(T("The World Bank did not answer. Try again in a moment."), "error"); }
      return;
    }
    if (mine !== turn) return;
    const out = $("out");
    out.removeAttribute("aria-busy");
    clear(out);
    shown = true;
    if (local && !fx) {
      if (price || other) out.appendChild(el("p", "error", T("The World Bank has no exchange rate for {country} right now, so the price in local money could not be used. Give it in US dollars.", { country: name })));
      price = other = null;
    }
    const per = local && fx ? fx.per_usd : 1, code = local && fx ? (CURRENCY[iso3] || T("in local money")) : "";
    // amounts are shown in the money the person typed; the sums are done in US dollars
    const cash = (usd) => { const v = usd * per; return code ? nf(v, v >= 100 ? 0 : 2) + " " + code : "US$" + nf(v, v >= 100 ? 0 : 2); };
    if (price) price /= per;
    if (other) other /= per;
    const rest = [];
    const people = buildPanel(fig, $("where").value, rest);
    reach(people, fig, price ? price * times : null);
    reach(rest, fig, price ? price * times : null);
    const sum = summary(people, price, times, rest);
    if (!sum) { out.appendChild(el("p", "error", T("The World Bank has too few figures for this country to count its adults."))); return; }
    const box = out.appendChild(el("div", "reach"));
    const title = box.appendChild(el("h2", null, T("Who could afford it")));
    title.tabIndex = -1;
    if (price && !sum.bands) box.appendChild(el("p", "error", T("The World Bank has no income figure for {country}, so the price could not be compared with what people earn.", { country: name })));
    if (sum.bands) {
      const [a, b, c] = tenths(sum.bands.map((x) => x.adults));
      const lead = a === 10 ? "Nearly all adults in {country} could pay this easily." : c === 10 ? "For nearly all adults in {country} this is out of reach."
        : "Out of every 10 adults in {country}, about {a} could pay this easily, for {b} it would be a stretch, and for {c} it is out of reach.";
      box.appendChild(el("p", "lead", T(lead, { country: name, a, b, c })));
      const bar = box.appendChild(el("div", "bar"));
      bar.setAttribute("aria-hidden", "true");
      sum.bands.forEach((x) => { if (x.adults) { const seg = bar.appendChild(el("i", x.band)); seg.style.flexGrow = String(x.adults); } });
      const ul = box.appendChild(el("ul", "bands"));
      sum.bands.forEach((x) => {
        const li = ul.appendChild(el("li", x.band));
        li.appendChild(el("strong", null, T(BAND[x.band][0])));
        li.appendChild(el("span", null, T(BAND[x.band][1], { n: headCount(x.adults) })));
      });
      box.appendChild(el("p", "note", T(once ? "One payment of {cost}, set against what each person earns in a month." : "One customer would spend about {cost} a month.", { cost: cash(price * times) }) + " " +
        T("The 5% and 15% lines are a reading aid, not a rule. What people will pay for depends on what it replaces.")));
    } else if (!price) {
      box.appendChild(el("p", "note", T("Give a price to see what share of each group's income it would take.")));
    }
    const fold = box.appendChild(el("details", "fold"));
    fold.open = !sum.bands;
    fold.appendChild(el("summary", null, T("See each kind of person")));
    const rows = fold.appendChild(el("ul", "rows"));
    people.filter((x) => x.adults).forEach((x) => {
      const vars = { who: cap(shortName(x)), n: headCount(x.adults), income: x.monthly_income_usd ? cash(x.monthly_income_usd) : "", pct: x.cost_pct != null ? nf(x.cost_pct, 1) : "" };
      const li = rows.appendChild(el("li", x.band || "", x.cost_pct != null ? T("{who}: about {n} adults, earning about {income} a month each. Your price would take {pct}% of that", vars)
        : x.monthly_income_usd ? T("{who}: about {n} adults, earning about {income} a month each", vars) : T("{who}: about {n} adults", vars)));
      if (x.band) li.appendChild(el("span", "tag " + x.band, T(BAND[x.band][0])));  // the band in words, not only as a colour
    });
    if (!people.some((x) => x.monthly_income_usd && !x.key.endsWith("-typical")) && people.some((x) => x.monthly_income_usd)) {
      fold.appendChild(el("p", "note", T("The World Bank has no income split for {country}, so everyone on the panel has the same average income.", { country: name })));
    }
    const rv = rival(people, price, other, times, rest);
    if (rv) {
      const d = rv.difference_pct;
      const text = d == null ? "Others charge about {rival}." : Math.abs(d) < 5 ? "Others charge about {rival}, about the same as you."
        : d > 0 ? "Others charge about {rival}: your price is {pct}% higher." : "Others charge about {rival}: your price is {pct}% lower.";
      const rb = out.appendChild(el("div", "reach"));
      rb.appendChild(el("h2", null, T("What it is up against")));
      const ul = rb.appendChild(el("ul"));
      ul.appendChild(el("li", null, T(text, { rival: cash(rv.price_usd), pct: d == null ? "" : nf(Math.abs(d), 0) })));
      if (rv.bands) {
        const same = sum.bands && rv.bands.every((x, i) => x.adults === sum.bands[i].adults);
        const [a, b, c] = rv.bands.map((x) => headCount(x.adults));
        ul.appendChild(el("li", null, same ? T("At their price the same groups could pay, so the difference in price shuts nobody out.")
          : T("At their price: easy to pay for about {a} adults, a stretch for {b}, out of reach for {c}.", { a, b, c })));
      }
    }
    const notes = out.appendChild(el("ul", "note small caveats"));
    [T("These are country averages. Your neighbourhood may be richer or poorer."), T("Income is per person. A household with several earners can pay more.")]
      .concat(local && fx && fx.year ? [T("Amounts in {code} use the World Bank's official exchange rate for {year}, a yearly average. It is not today's rate.", { code, year: fx.year })] : [])
      .forEach((x) => notes.appendChild(el("li", null, x)));
    const years = Object.values(fig).map((v) => v.year).filter(Boolean).sort();
    out.appendChild(el("p", "note small", T("Worked out from World Bank figures, with no AI.") + " " + T("Sources") + ": The World Bank: World Development Indicators (data.worldbank.org), CC BY 4.0. " +
      T("Figures from {from} to {to}. Shares of adults assume age, place and income are independent. They are rough.", { from: years[0] || "", to: years[years.length - 1] || "" })));
    const share = out.appendChild(el("button", "share", T("Copy a link to this result")));
    share.type = "button";
    share.addEventListener("click", () => {
      const done = () => { share.textContent = T("Link copied"); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(location.href).then(done, () => {});
    });
    if (!(navigator.clipboard && navigator.clipboard.writeText)) share.hidden = true;  // the address bar holds the same link
    title.focus({ preventScroll: true });
  }

  // The address holds what was typed, so a result can be sent to someone else. Numbers and choices only.
  const FIELDS = { country: "country", price: "price", times: "times", rival: "rival", currency: "money", where: "who" };
  function remember() {
    const q = new URLSearchParams();
    Object.entries(FIELDS).forEach(([id, key]) => { const v = $(id).value.trim(); if (v) q.set(key, v); });
    try { history.replaceState(null, "", location.pathname + "?" + q.toString()); } catch (e) { /* a file opened from disk */ }
  }
  function recall() {
    const q = new URLSearchParams(location.search);
    let any = false;
    Object.entries(FIELDS).forEach(([id, key]) => {
      const v = q.get(key), box = $(id);
      if (v == null || id === "country") return;
      if (box.tagName === "SELECT") { if (Array.from(box.options).some((o) => o.value === v)) box.value = v; }
      else if (/^[\d.,]{1,14}$/.test(v)) { box.value = v; any = any || id === "price"; }
    });
    return any;
  }

  function moneyLabel() {
    const code = CURRENCY[$("country").value], opt = $("currency").options[0];
    opt.textContent = T(opt.dataset.en) + (code ? " (" + code + ")" : "");
  }
  function applyLang() {
    document.documentElement.lang = lang;
    document.documentElement.dir = has(I18N, lang) ? I18N[lang].dir : "ltr";
    document.querySelectorAll("[data-i18n]").forEach((n) => {
      if (!n.dataset.en) n.dataset.en = n.textContent;
      n.textContent = T(n.dataset.en);
    });
    document.title = "folksay: " + T("Who could afford your price?");
    $("langs").setAttribute("aria-label", T("Language"));
    moneyLabel();
  }

  async function countries() {
    const sel = $("country");
    if (!shown) status(T("Looking up public figures"));
    try {
      // the World Bank lists country names in a few languages; any trouble and the English list is used
      const local = { es: "/es", ar: "/ar", zh: "/zh" }[lang] || "";
      let rows = null;
      if (local) { try { rows = await get(local + "/country?format=json&per_page=400"); } catch (e) { rows = null; } }
      if (!rows || rows.length < 100) rows = await get("/country?format=json&per_page=400");
      const list = rows.filter((r) => r.id && r.name && (r.region || {}).id !== "NA" && (r.region || {}).value !== "Aggregates").sort((a, b) => a.name.localeCompare(b.name, lang));
      const before = sel.value;
      clear(sel);
      list.forEach((r) => { const o = el("option", null, r.name); o.value = r.id; sel.appendChild(o); });
      // start on the country in the address, else the one the browser's language names (es-CL: Chile)
      const want = (new URLSearchParams(location.search).get("country") || "").toUpperCase();
      const region = ((navigator.language || "").split("-")[1] || "").toUpperCase();
      const first = list.find((r) => r.id === before) || list.find((r) => r.id === want) || list.find((r) => region && r.iso2Code === region);
      if (first) sel.value = first.id;
      moneyLabel();
      $("go").disabled = false;
      if (!shown) clear($("out"));
      if (!shown && want && first && first.id === want && recall()) show();  // opened from a shared link
    } catch (e) {
      const out = $("out");
      status(T("The World Bank did not answer. Try again in a moment."), "error");
      const again = out.appendChild(el("button", "again", T("Try again")));
      again.type = "button";
      again.addEventListener("click", countries);
    }
  }

  function start() {
    const pick = $("langs");
    [["en", "English"]].concat(Object.entries(I18N).map(([code, t]) => [code, t.name])).forEach(([code, name]) => {
      const o = el("option", null, name); o.value = code; o.selected = code === lang; pick.appendChild(o);
    });
    pick.addEventListener("change", () => {
      lang = pick.value;
      try { localStorage.setItem("folksay.lang", lang); } catch (e) { /* private mode */ }
      applyLang();
      countries().then(() => { if (shown) show(); });
    });
    $("country").addEventListener("change", moneyLabel);
    applyLang();
    $("form").addEventListener("submit", (e) => { e.preventDefault(); show(); });
    countries();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})(typeof window !== "undefined" ? window : globalThis);
