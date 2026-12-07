"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), form = $("composer"), text = $("text"), send = $("send");
  const STANCE = { would_buy: "Would buy", hesitates: "Not sure", uses_something_else: "Uses something else",
                   would_recommend: "Would recommend it", no_need: "Not for me" };
  const PLACEHOLDER = {
    idea: "Healthy lunches for offices in Mexico City, 6 dollars each",
    name: "A bakery in Lyon, France. Names: Mie Dorée, Crumb & Co, Le Four",
    price: "Dog walking in Nairobi, Kenya: 3 dollars or 5 dollars a walk?",
  };
  const EXAMPLES = [
    "Healthy lunches for offices in Mexico City, 6 dollars each",
    "A mobile bike repair van in Rotterdam, Netherlands, 25 euros a visit",
    "Online English classes for nurses in the Philippines, 40 dollars a month",
  ];
  const MODES = [["idea", "Idea"], ["name", "Name"], ["price", "Price"]];
  const DETAIL = { idea: "What I would pay", name: "What I think it is", price: "Fair price for me" };
  // strongest interest first; the same order drives the summary bar and the cards
  const ORDER = ["would_buy", "would_recommend", "hesitates", "uses_something_else", "no_need"];
  const DOTS = ["#FF4B3E", "#FFA06B", "#C9562B", "#FF6B74"];
  const I18N = window.FOLKSAY_I18N || {};  // one entry per language, built by the server from folksay/lang
  let peopleStart = null, reportStart = null;
  let mode = "idea", busy = false, pending = null, lastResult = null, map = null, layer = null, panelPeople = [];
  let tiles = "https://tile.openstreetmap.org/{z}/{x}/{y}.png", info = null;

  // ---- language: the browser's, unless the person picked one before
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  function storedLang() { try { return localStorage.getItem("folksay.lang"); } catch (e) { return null; } }
  function browserLang() {
    for (const want of navigator.languages || [navigator.language || "en"]) {
      const code = String(want).toLowerCase().split("-")[0];
      if (code === "en" || has(I18N, code)) return code;
    }
    return "en";
  }
  let lang = storedLang() || browserLang();
  if (lang !== "en" && !has(I18N, lang)) lang = "en";
  // values go in through a function, so a "$&" inside a value is never read as a pattern
  const fill = (s, k, v) => s.replace("{" + k + "}", () => String(v));
  function T(s, vars) {
    const table = has(I18N, lang) ? I18N[lang].strings : null;
    let out = (table && has(table, s) && table[s]) || s;
    if (vars) for (const [k, v] of Object.entries(vars)) out = fill(out, k, v);
    return out;
  }
  // punctuation between pieces the page joins itself: each language has its own
  const COLON = () => T(": "), COMMA = () => T(", "), STOP = () => T(". ");

  // every piece of model or user text goes through textContent, never innerHTML
  function el(tag, cls, txt) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt != null) {
      n.textContent = txt;
      // answers can be in another language than the page: let each line find its own direction
      if (tag === "p" || tag === "li") n.dir = "auto";
    }
    return n;
  }
  function add(node) { chat.appendChild(node); node.scrollIntoView({ block: "end" }); return node; }
  function bot() { return add(el("div", "msg bot")); }
  function say(txt, cls) { const b = bot(); b.appendChild(el("p", cls, txt)); return b; }
  function list(parent, tag, items, render) {
    const l = parent.appendChild(el(tag));
    items.forEach((it) => render(l.appendChild(el("li")), it));
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const pct = (w) => Math.round(w * 100) + "%";
  const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
  const manyCountries = () => new Set(panelPeople.map((p) => p.country)).size > 1;
  // people types are named from their key (place-age-income), so they never depend on the server's wording
  const words = () => (has(I18N, lang) && I18N[lang].people) || null;
  function shortName(p) {
    const w = words();
    if (!w || !p.key) return p.short || p.label;
    const [place, age, tier] = p.key.split("-");
    const name = fill(fill(fill(w.short, "age", w.age[age] || w.age.adult), "place", w.place[place] || ""), "income", w.income[tier] || "")
      .replace(/\s+/g, " ").trim();
    return manyCountries() ? fill(fill(w.in_country, "name", name), "country", p.country) : name;
  }
  function fullLabel(p) {
    const w = words();
    if (!w || !p.key) return p.label;
    const [place, age, tier] = p.key.split("-");
    return [w.place_noun[place] || w.place_noun.any, w.age_band[age] || w.age_band.adult, w.income_label[tier] || w.income_label[""]].join(w.label_sep);
  }

  // the model refers to people by id (P1, P2...); show their everyday name instead
  function readable(x) {
    if (typeof x === "string") {
      // no lookbehind here: older Safari cannot parse it and would show a blank page
      return x.replace(/(^|[^A-Za-z0-9])(P\d{1,2})(?![A-Za-z0-9])/g, (all, pre, id, at) => {
        const p = panelPeople.find((q) => q.id === id);
        if (!p) return all;
        const before = x.slice(0, at + pre.length).trimEnd();
        return pre + (!before || ".!?:".includes(before.slice(-1)) ? cap(shortName(p)) : shortName(p));
      });
    }
    if (Array.isArray(x)) return x.map(readable);
    if (x && typeof x === "object") {
      const out = {};
      for (const [k, v] of Object.entries(x)) out[k] = ["id", "key", "label", "short", "country"].includes(k) ? v : readable(v);
      return out;
    }
    return x;
  }
  function badge(x) {
    const data = x.basis === "data" && x.evidence;
    const wrap = el("p", "basis");
    wrap.appendChild(el("span", "badge " + (data ? "data" : "guess"), T(data ? "Backed by data" : "Assumption")));
    wrap.appendChild(document.createTextNode(data ? x.evidence : T("Not backed by a figure. Check it.")));
    return wrap;
  }
  function numbered(parent, n) {
    const c = parent.appendChild(el("div", "card"));
    c.appendChild(el("span", "num", String(n)));
    return c.appendChild(el("div", "body"));
  }

  let status = null;
  // the wait can pass a minute: show that time is moving, and say so when it is long
  let waitFrom = 0, ticker = null;
  function setStatus(txt) {
    if (status) status.remove();
    clearInterval(ticker);
    if (!txt) { status = null; return; }  // the clock keeps running until the whole review ends
    waitFrom = waitFrom || Date.now();
    status = add(el("div", "msg status"));
    const paint = () => {
      const secs = Math.round((Date.now() - waitFrom) / 1000);
      status.textContent = txt + " · " + T("{s} s", { s: secs }) + (secs >= 90 ? " · " + T("Still working. Slow models can take a few minutes.") : "");
    };
    paint();
    ticker = setInterval(paint, 1000);
  }

  function showMap(z) {
    const typed = (z.typed || "").trim();
    $("place").textContent = typed || z.name.split(",").slice(0, 2).join(",");
    $("place").title = z.name;
    $("side").hidden = false;
    if (!tiles) return; // the map service is turned off on this computer
    $("map").hidden = false;
    if (!map) {
      map = L.map("map", { zoomControl: false, scrollWheelZoom: false });
      L.tileLayer(tiles, { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map);
    }
    if (layer) layer.remove();
    layer = L.layerGroup([
      L.circle([z.lat, z.lon], { radius: 800, weight: 1, color: "#FF4B3E", fillOpacity: 0.12 }),
      L.circleMarker([z.lat, z.lon], { radius: 5, weight: 0, fillColor: "#FF4B3E", fillOpacity: 1 }),
    ]).addTo(map);
    map.setView([z.lat, z.lon], 14);
    setTimeout(() => map.invalidateSize(), 50);
  }
  function showCounts(c) {
    const box = $("counts");
    box.replaceChildren();
    Object.entries(c.counts).forEach(([k, v]) => box.appendChild(el("span", "chip static", v + " " + T(k))));
    box.appendChild(el("p", "note", T("Mapped places within {m} m. OpenStreetMap coverage is uneven, so these are minimums.", { m: c.radius_m })));
  }

  // large numbers in the language's own units where it has them (亿, करोड़)
  function units(num, word) {
    for (const [unit, name] of (has(I18N, lang) && I18N[lang].big) || []) {
      const n = Number(num) * (word === "billion" ? 1e9 : 1e6) / unit;
      if (n >= 1) return (n < 10 ? String(Math.round(n * 100) / 100) : String(Math.round(n))) + " " + name;
    }
    return num + " " + T(word);
  }
  // a head-count in words, the same way the saved report writes it
  function headCount(n) {
    if (n >= 1e9) return units((n / 1e9).toFixed(1), "billion");
    if (n >= 1e6) return units((n / 1e6).toFixed(1), "million");
    return (n >= 1e4 ? Math.round(n / 1000) * 1000 : Math.round(n)).toLocaleString("en-US");
  }
  const KIND = { eat: "places to eat or drink", food: "food shops", shop: "all shops", beauty: "hair and beauty", health: "health and pharmacy",
    school: "schools and colleges", gym: "gyms and sports", stay: "places to stay", office: "offices" };
  const money = (v) => Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const BAND = {
    light: "Under 5% of their monthly income: about {n} adults",
    heavy: "Between 5% and 15% of their monthly income: about {n} adults",
    out: "Over 15% of their monthly income: about {n} adults",
  };

  // who could afford it: arithmetic done by the program before any model is asked
  function reachBlock(people, reach) {
    const rows = people.filter((p) => p.adults);
    if (!reach || !rows.length) return null;
    const box = el("div", "reach");
    box.appendChild(el("h2", null, T("Who could afford it")));
    let lead = T("Worked out by folksay from World Bank figures, with no AI involved. National averages in US dollars: rough, and the same every time you run it.");
    if (reach.local && reach.local.price && reach.price_usd) {
      lead += " " + T("{amount} {code} each time is about US${usd}, at the World Bank's average official rate for {year}. A yearly average, not today's rate.",
        { amount: money(reach.local.price), code: reach.local.code || T("in local money"), usd: money(reach.price_usd), year: reach.local.year || "" });
    }
    lead += " " + (reach.monthly_cost_usd
      ? T("One customer would pay about US${cost} a month (US${price}, {times} a month).", { cost: money(reach.monthly_cost_usd), price: money(reach.price_usd), times: money(reach.times_per_month) })
      : T("Give a price to see what share of each group's income it would take (--price, or the options on the page)."));
    box.appendChild(el("p", "note", lead));
    if (reach.bands) {
      const ul = box.appendChild(el("ul", "bands"));
      reach.bands.forEach((b) => { if (has(BAND, b.band)) ul.appendChild(el("li", b.band, T(BAND[b.band], { n: headCount(b.adults) }))); });
    }
    const fold = box.appendChild(el("details", "fold"));
    fold.open = !reach.bands;
    fold.appendChild(el("summary", null, T("See each kind of person")));
    list(fold, "ul", rows, (li, p) => {
      const who = cap(shortName(p));
      const vars = { who, n: headCount(p.adults), income: p.monthly_income_usd ? p.monthly_income_usd.toLocaleString("en-US") : "", pct: p.cost_pct };
      li.textContent = p.cost_pct != null ? T("{who}: about {n} adults, about US${income} a month each. This would take {pct}% of it", vars)
        : p.monthly_income_usd ? T("{who}: about {n} adults, about US${income} a month each", vars) : T("{who}: about {n} adults", vars);
    });
    if (reach.bands) box.appendChild(el("p", "note", T("The 5% and 15% lines are a reading aid, not a rule. What people will pay for depends on what it replaces.")));
    return box;
  }

  // The competition, from the rivals' price and the count of similar places. Arithmetic, no AI.
  function rivalLines(reach, similar) {
    const out = [];
    const rival = reach && reach.rival;
    if (rival) {
      const d = rival.difference_pct;
      const text = d == null ? "Rivals charge about US${rival} each time."
        : Math.abs(d) < 5 ? "Rivals charge about US${rival} each time, about the same as you."
        : d > 0 ? "Rivals charge about US${rival} each time: your price is {pct}% higher." : "Rivals charge about US${rival} each time: your price is {pct}% lower.";
      out.push(T(text, { rival: money(rival.price_usd), pct: d == null ? "" : Math.abs(d) }));
      if (rival.bands) {
        const [a, b, c] = rival.bands.map((x) => headCount(x.adults));
        out.push(T("At their price, about {a} adults would spend under 5% of their income on it, {b} between 5% and 15%, and {c} more than 15%.", { a, b, c }));
      }
    }
    if (similar && similar.count != null) {
      out.push(T("{n} {kind} counted within {m} m of the centre of your area, from OpenStreetMap. Coverage is uneven, so treat it as a minimum.",
        { n: similar.count.toLocaleString("en-US"), kind: T(similar.label), m: similar.radius_m }));
    }
    return out;
  }
  function rivalBlock(lines) {
    if (!lines.length) return null;
    const box = el("div", "reach rivals");
    box.appendChild(el("h2", null, T("What it is up against")));
    box.appendChild(el("p", "note", T("Worked out by folksay from what you told it, with no AI involved. No business is named or looked up.")));
    list(box, "ul", lines, (li, x) => { li.textContent = x; });
    return box;
  }

  function factParts(f) {
    const i = f.lastIndexOf(": ");
    let value = f.slice(i + 2).replace(/(\d[\d.]{0,11}) (million|billion)\b/, (all, num, word) => units(num, word));
    const m = /^(.*) \((\d{4})\)$/.exec(value);
    return { label: cap(T(f.slice(0, i))), value: m ? m[1] : value, year: m ? m[2] : "" };
  }
  function showFacts(markets) {
    const box = $("facts");
    box.replaceChildren();
    markets.forEach((m) => {
      box.appendChild(el("h3", null, T("{name} at a glance", { name: m.name })));
      const dl = box.appendChild(el("dl"));
      m.facts.forEach((f) => {
        const p = factParts(f);
        dl.appendChild(el("dt", null, p.label));
        const dd = dl.appendChild(el("dd", null, p.value));
        if (p.year) dd.appendChild(el("span", "yr", " " + p.year));
      });
    });
    box.appendChild(el("p", "note", T("World Bank national averages. They hide differences inside the country.")));
    $("side").hidden = false;
  }

  // share of adults behind each answer, as one stacked bar with a written legend
  function standing(people, crowd) {
    const total = people.reduce((t, p) => t + p.weight, 0) || 1;
    const box = el("div", "stand");
    box.appendChild(el("h3", null, T("Where people stand")));
    const bar = box.appendChild(el("div", "bar"));
    bar.setAttribute("role", "img");
    const legend = box.appendChild(el("ul", "legend"));
    const parts = [];
    ORDER.forEach((st) => {
      const w = people.filter((p) => p.stance === st).reduce((t, p) => t + p.weight, 0) / total;
      if (!w) return;
      bar.appendChild(el("span", "seg " + st)).style.flexGrow = String(w);
      const li = legend.appendChild(el("li"));
      li.appendChild(el("span", "sw " + st));
      li.appendChild(el("span", "lab", T(STANCE[st])));
      // a crowd counts single answers; a panel counts kinds of people, because one run of a
      // model moves the share of adults by tens of points and a percentage would look exact
      const shown = crowd ? pct(w) : String(people.filter((p) => p.stance === st).length);
      li.appendChild(el("strong", null, shown));
      parts.push(T(STANCE[st]) + " " + shown);
    });
    bar.setAttribute("aria-label", parts.join(COMMA()));
    box.appendChild(el("p", "note", crowd
      ? T("Share of the simulated crowd giving each answer. Not a poll and not a forecast.")
      : T("How many of the {n} kinds of people gave each answer. The bar is sized by the adults they stand for. Another run can change it: it is not a forecast.", { n: people.length })));
    return box;
  }

  function personCard(p, i, detailLabel, crowd) {
    const v = el("div", "msg voice " + p.stance);
    const who = v.appendChild(el("div", "who"));
    who.appendChild(el("span", "dot")).style.background = DOTS[i % DOTS.length];
    who.appendChild(el("span", "name", cap(shortName(p))));
    who.appendChild(el("span", "tag " + p.stance, T(STANCE[p.stance] || p.stance)));
    v.appendChild(el("p", "quote", "“" + p.quote + "”"));
    if (p.objection) v.appendChild(el("p", "meta", T("What holds me back") + COLON() + p.objection));
    if (p.detail) v.appendChild(el("p", "meta", detailLabel + COLON() + p.detail));
    if (crowd && p.asked) {
      const split = Object.keys(p.split).map((st) => p.split[st] + " " + T(STANCE[st]).toLowerCase()).join(COMMA());
      v.appendChild(el("p", "meta", T("{k} of the {n} people asked", { k: p.asked, n: crowd.answered }) + " (" + split + ") · " + fullLabel(p)));
    } else {
      const of = p.scope === "city" ? "Stands for about {pct} of city adults in {country}"
        : p.scope === "countryside" ? "Stands for about {pct} of countryside adults in {country}" : "Stands for about {pct} of adults in {country}";
      v.appendChild(el("p", "meta", T(of, { pct: pct(p.weight), country: p.country }) + " · " + fullLabel(p)));
    }
    v.appendChild(badge(p));
    return v;
  }

  async function showPeople(d, detailLabel) {
    panelPeople = d.people;
    d = readable(d);
    const crowd = d.crowd || null;
    // crowd bars count single answers; cards show the most common answer of each kind of person
    const tally = crowd ? ORDER.map((st) => ({ stance: st, weight: crowd.stances[st] || 0 })) : d.people;
    const b = bot();
    b.appendChild(el("h2", null, T("How I understood it")));
    b.appendChild(el("p", null, d.understood));
    b.appendChild(standing(tally, crowd)).classList.add("inchat");
    $("stand").replaceChildren(standing(tally, crowd));
    $("side").hidden = false;
    // a separate block: when the summary arrives it is placed above this one, so what can stop the idea is read first
    const pb = peopleStart = bot();
    pb.appendChild(el("h2", null, T("What people said")));
    pb.appendChild(el("p", "note", crowd
      ? T("A simulated crowd of {n} individual people, asked ten at a time. Each card is one kind of person: how its people answered, and one of their answers. An experiment, not a survey.", { n: crowd.answered })
      : T("Simulated people, not real ones. Their answers are written by an AI model. Each one answered alone, in a single pass. They did not talk to each other.")));
    const ranked = d.people.map((p, i) => [p, i]).sort((x, y) =>
      ORDER.indexOf(x[0].stance) - ORDER.indexOf(y[0].stance) || y[0].weight - x[0].weight);
    const out = ranked.filter(([p]) => p.stance === "no_need");
    const shown = out.length > 1 ? ranked.filter(([p]) => p.stance !== "no_need") : ranked;
    for (const [p, i] of shown) { add(personCard(p, i, detailLabel, crowd)); await sleep(140); }
    if (out.length > 1) {
      const fold = add(el("details", "msg fold others"));
      const share = out.reduce((t, [p]) => t + p.weight, 0);
      fold.appendChild(el("summary", null, crowd
        ? T("{n} more kinds of people mostly said it is not for them ({pct} of the crowd)", { n: out.length, pct: pct(share) })
        : T("{n} more kinds of people said it is not for them (about {pct} of adults)", { n: out.length, pct: pct(share) })));
      out.forEach(([p, i]) => fold.appendChild(personCard(p, i, detailLabel, crowd)));
    }
  }

  function showExperts(d) {
    if (!d.experts.length && !d.advocate) return;
    d = readable(d);
    const b = bot();
    const fold = b.appendChild(el("details", "fold"));
    fold.appendChild(el("summary", null, T("What the specialists saw")));
    d.experts.forEach((e) => {
      fold.appendChild(el("p", null, T(e.name))).style.fontWeight = "600";
      list(fold, "ul", e.objections, (li, o) => {
        li.appendChild(document.createTextNode(o.point));
        li.appendChild(badge(o));
      });
    });
    if (d.advocate && d.advocate.case) {
      fold.appendChild(el("p", null, T("The case for it"))).style.fontWeight = "600";
      fold.appendChild(el("p", null, d.advocate.case));
    }
  }

  function showReport(r) {
    r = readable(r);
    const b = bot();
    if (peopleStart && peopleStart.parentNode === chat) chat.insertBefore(b, peopleStart);
    reportStart = b;
    // the tests come first: they are what the owner can act on this week
    if (r.tests.length) {
      b.appendChild(el("h2", null, T("Three tests for this week")));
      b.appendChild(el("p", "note", T("Save the report to print them with boxes to tick as you ask.")));
    }
    r.tests.forEach((t, i) => {
      const c = numbered(b, i + 1);
      c.appendChild(el("p", "title", t.who));
      c.appendChild(el("p", null, t.ask));
      const ch = c.appendChild(el("p", "fix"));
      ch.appendChild(el("strong", null, T("Change the plan if: ")));
      ch.appendChild(document.createTextNode(t.changes_decision_if));
    });
    b.appendChild(el("h2", null, T("What can stop it")));
    b.appendChild(el("p", "note", T("Problems of the kind that stop businesses like this one. They are not a forecast.")));
    const used = new Set();
    r.blockers.forEach((x, i) => {
      const c = numbered(b, i + 1);
      c.appendChild(el("p", "title", x.title));
      if (x.kind === "not_stated") c.appendChild(el("p", "findout", T("Not in your sentence: find out first")));
      c.appendChild(el("p", null, x.why));
      c.appendChild(badge(x));
      r.improvements.forEach((imp, j) => {
        if (imp.for_blocker !== i + 1 || used.has(j)) return;
        used.add(j);
        const fix = c.appendChild(el("p", "fix"));
        fix.appendChild(el("strong", null, T("What I would change: ")));
        fix.appendChild(document.createTextNode(imp.change));
      });
    });
    const rest = r.improvements.filter((_, j) => !used.has(j));
    if (rest.length) {
      b.appendChild(el("h2", null, T("What else I would change")));
      list(b, "ul", rest, (li, x) => (li.textContent = x.change));
    }
    if (r.disagreements.length) {
      b.appendChild(el("h2", null, T("Where opinions differ")));
      list(b, "ul", r.disagreements, (li, x) => (li.textContent = x));
    }
    if (r.unknowns.length) {
      b.appendChild(el("h2", null, T("What this review does not know")));
      list(b, "ul", r.unknowns, (li, x) => (li.textContent = x));
    }
    b.scrollIntoView({ block: "start" });
  }

  function showDone(result) {
    lastResult = result;
    const b = bot(), u = result.usage;
    result.warnings.forEach((w) => b.appendChild(el("p", "note", w)));
    const src = result.markets.map((m) => m.source).filter((s, i, a) => a.indexOf(s) === i);
    if (result.zone) src.push("© OpenStreetMap contributors (ODbL)");
    b.appendChild(el("p", "note",
      T("This does not predict success or replace talking to customers. Legal, tax and money points are things to check with a professional, not advice.") +
      " " + T("Sources") + COLON() + src.join(" · ") + STOP() +
      T("{calls} model calls, {tokens} tokens", { calls: u.calls, tokens: (u.input_tokens + u.output_tokens).toLocaleString() }) +
      (u.cached_calls ? T(" ({n} answers reused from cache)", { n: u.cached_calls }) : "") + STOP().trim()));
    const save = b.appendChild(el("button", "savebtn", T("Save this report")));
    save.type = "button";
    save.onclick = () => saveReport(result);  // each button saves its own review
    $("save").hidden = false;
    // end where the answer is: what can stop the idea, not the bottom of the page
    if (reportStart) reportStart.scrollIntoView({ block: "start" });
  }

  async function saveReport(which) {
    const result = which && which.report ? which : lastResult;
    let res = null;
    try {
      res = await fetch("/api/report", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(result) });
    } catch (e) { /* handled below */ }
    if (!res || !res.ok) { say(T("Could not save the report. Try again."), "error"); return; }
    const a = el("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = "folksay-report.html";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  async function handle(ev, req) {
    const d = ev.data;
    switch (ev.type) {
      case "zone": showMap(Object.assign({ typed: req.zone }, d)); break;
      case "counts": {
        showCounts(d);
        // the count of places like the owner's own, when they said which kind theirs is
        const label = KIND[req.kind];
        const same = label && d.counts[label] != null ? rivalBlock(rivalLines(null, { count: d.counts[label], label, radius_m: d.radius_m })) : null;
        if (same) bot().appendChild(same);
        break;
      }
      case "market": {
        const names = d.markets.map((m) => m.name).join(COMMA());
        const b = say(T("I built a panel of {n} kinds of people from World Bank figures for {names}.", { n: d.people.length, names }));
        const fold = b.appendChild(el("details", "fold figures"));
        fold.appendChild(el("summary", null, T("See the figures")));
        d.markets.forEach((m) => list(fold, "ul", m.facts, (li, x) => {
          const p = factParts(x);
          li.textContent = p.label + COLON() + p.value + (p.year ? " (" + p.year + ")" : "");
        }));
        fold.appendChild(el("p", "note", T("National averages. They hide differences inside the country.")));
        const reach = reachBlock(d.people, d.reach);
        if (reach) bot().appendChild(reach);
        const rivals = rivalBlock(rivalLines(d.reach, null));
        if (rivals) bot().appendChild(rivals);
        showFacts(d.markets);
        break;
      }
      case "thinking": setStatus(T(d.depth === "full" ? "Asking {n} kinds of people and three specialists" : "Asking {n} kinds of people", { n: d.people }) + STOP() + T("This usually takes about a minute.")); break;
      case "crowd": setStatus(T("Asking the crowd: {a} of {n} people have answered", { a: d.answered, n: d.asked })); break;
      case "people": setStatus(""); await showPeople(d, req.detailLabel); setStatus(T("Putting it together")); break;
      case "experts": setStatus(""); showExperts(d); setStatus(T("Putting it together")); break;
      case "report": setStatus(""); showReport(d); break;
      case "result": showDone(d); break;
      case "need":
        setStatus("");
        pending = d.field === "country" ? req : null;
        say(d.question);
        break;
      case "error": setStatus(""); say(d.message, "error"); break;
    }
  }

  async function run(req) {
    busy = true; send.disabled = true; peopleStart = null; reportStart = null; waitFrom = Date.now();
    $("side").hidden = true; $("map").hidden = true; $("save").hidden = true;
    ["counts", "stand", "facts", "place"].forEach((id) => $(id).replaceChildren());
    setStatus(T("Looking up public figures"));
    try {
      const res = await fetch("/api/review", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req) });
      if (!res.ok || !res.body) throw new Error(T("The local folksay server refused the request."));
      const reader = res.body.getReader(), dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 1);
          if (!line.trim()) continue;
          // a problem while drawing an answer is not a lost connection: say so plainly
          try { await handle(JSON.parse(line), req); } catch (e) { throw new Error(T("Something went wrong.")); }
        }
      }
    } catch (err) {
      // a network error here means the program behind the page is no longer running
      say(err instanceof TypeError ? T("folksay stopped running. Go back to the terminal window, type folksay, and reload this page.")
        : err.message || T("Something went wrong."), "error");
    } finally {
      setStatus(""); waitFrom = 0; busy = false; send.disabled = false; text.focus();
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const value = text.value.trim();
    if (!value || busy) return;
    $("hello").hidden = true;
    add(el("div", "msg me")).appendChild(el("div", null, value)).dir = "auto";
    text.value = ""; text.style.height = "auto";
    let req;
    if (pending) { req = Object.assign({}, pending, { country: value }); pending = null; }
    else {
      req = { text: value, mode, lang, zone: $("zone").value, competitors: $("competitors").value, detailed: $("detailed").checked, where: $("where").value, crowd: $("crowd").checked, effort: $("effort").value, depth: $("depth").value, price: $("price").value.trim(), times: $("times").value.trim(), rival_price: $("rival").value.trim(), currency: $("currency").value, kind: $("kind").value,
        osm: $("osm").checked, map: $("usemap").checked || $("osm").checked,
              detailLabel: T(DETAIL[mode] || "Detail") };
    }
    $("more").open = false;
    run(req);
  });
  text.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
  text.addEventListener("input", () => { text.style.height = "auto"; text.style.height = text.scrollHeight + "px"; });
  // Nothing goes to a map service unless its box is ticked. The kind of business only matters to the
  // count, so it can be chosen only while the count is on, and is cleared when the count is turned off.
  const syncKind = () => { const on = $("osm").checked; $("kind").disabled = !on; if (!on) $("kind").value = ""; };
  $("osm").addEventListener("change", () => { if ($("osm").checked) $("usemap").checked = true; syncKind(); });
  syncKind();
  // the area panel floats above the box, so opening it never moves where you type
  document.addEventListener("click", (e) => { if ($("more").open && !$("more").contains(e.target)) $("more").open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("more").open = false; });

  // ---- everything that is plain interface text is drawn here, so it can be redrawn in another language
  function draw() {
    document.documentElement.lang = lang;
    document.documentElement.dir = (I18N[lang] && I18N[lang].dir) || "ltr";
    // each node keeps its English text in data-en, the key its translation is looked up by
    document.querySelectorAll("[data-i18n]").forEach((n) => {
      if (!n.dataset.en) n.dataset.en = n.textContent.trim();
      n.textContent = T(n.dataset.en);
    });
    document.querySelectorAll("[data-i18n-ph]").forEach((n) => {
      if (!n.dataset.en) n.dataset.en = n.placeholder;
      n.placeholder = T(n.dataset.en);
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((n) => {
      if (!n.dataset.en) n.dataset.en = n.getAttribute("aria-label");
      n.setAttribute("aria-label", T(n.dataset.en));
    });
    text.placeholder = T(PLACEHOLDER[mode]);
    text.setAttribute("aria-label", T("Your idea"));
    send.setAttribute("aria-label", T("Send"));
    $("modes").replaceChildren();
    MODES.forEach(([id, label]) => {
      const c = $("modes").appendChild(el("button", "chip", T(label)));
      c.type = "button"; c.setAttribute("role", "radio"); c.setAttribute("aria-checked", String(id === mode));
      c.onclick = () => { mode = id; draw(); text.focus(); };
    });
    $("examples").replaceChildren();
    EXAMPLES.forEach((ex) => {
      const c = $("examples").appendChild(el("button", "chip", T(ex)));
      c.type = "button";
      c.onclick = () => { text.value = T(ex); text.focus(); };
    });
    $("langs").value = lang;
    $("effortrow").hidden = !(info && info.can_set_effort);
    if (info && !info.error) {
      $("backend").textContent = info.backend === "demo" ? T("demo mode: canned answers, no model")
        : T("Answers written by: ") + info.backend + (info.model ? " · " + info.model : "");
    }
  }
  [["en", "English"]].concat(Object.keys(I18N).map((c) => [c, I18N[c].name])).forEach(([code, name]) => {
    const o = $("langs").appendChild(el("option", null, name));
    o.value = code; o.lang = code;
  });
  $("langs").onchange = () => {
    lang = $("langs").value;
    try { localStorage.setItem("folksay.lang", lang); } catch (e) { /* private mode: keep it for this visit only */ }
    draw();
  };

  $("save").onclick = saveReport;
  draw();
  fetch("/api/info").then((r) => r.json()).then((got) => {
    info = got;
    if (typeof got.tiles === "string") tiles = got.tiles;
    if (got.error) say(got.error, "error");
    draw();
  }).catch(() => {});
  text.focus();
})();
