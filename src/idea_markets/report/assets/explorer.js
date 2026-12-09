// Questions page: the question list and the view of one question.
// Reads the JSON in #questions-data (written by shared_explorer.questions_data) and needs the
// d3 and Plot globals. Every figure shown comes from that JSON; nothing here rescores a question.
// The list rows are in the HTML; this script draws their timelines, filters and sorts them, and
// swaps the list for one question's view when the URL has ?q=<id>.
(() => {
  "use strict";

  const root = document.getElementById("questions");
  const dataEl = document.getElementById("questions-data");
  if (!root || !dataEl || !window.Plot || !window.d3) return;
  // A link to one question shows its view without first showing the list.
  if (new URLSearchParams(location.search).get("q")) root.dataset.view = "question";
  const DATA = JSON.parse(dataEl.textContent);
  const QUESTIONS = DATA.questions || [];
  const BY_ID = new Map(QUESTIONS.map((q) => [String(q.id), q]));
  const SORTS = ["discussed", "gap", "tc", "market", "resolved", "az"];
  const SHAPES = { polymarket: d3.symbolCircle, kalshi: d3.symbolTriangle, manifold: d3.symbolSquare };
  const TONES = { polymarket: "--venue-1", kalshi: "--venue-2", manifold: "--venue-3" };
  const DAY = 1440; // minutes
  const PAGE_TITLE = document.title;

  const css = getComputedStyle(document.documentElement);
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  const C = {
    ink: token("--ink", "#18181B"),
    ink2: token("--ink-2", "#3F3F46"),
    ink3: token("--ink-3", "#566780"),
    rule: token("--rule", "#E4E4E7"),
    ruleStrong: token("--rule-strong", "#A1A1AA"),
    market: token("--market", "#18181B"),
    tc: token("--tc", "#0F5C54"),
    paper: token("--paper", "#FFFFFF"),
    flag: token("--flag", "#9A3412"),
  };
  const FAINT = "#D4D4D8"; // zinc-300: reference lines and posts that did not count
  const FONT = token("--sans", "Manrope, sans-serif");
  const venueTone = (platform) => token(TONES[platform] || "--venue-2", "#52525B");

  // ------------------------------------------------------------ formatting

  const fmtLong = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "long", day: "numeric", year: "numeric" });
  const fmtShort = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
  const fmtDay = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
  const at = (q, m) => new Date(q.t0 + m * 60000);
  const longDate = (q, m) => fmtLong.format(at(q, m));
  const shortDate = (q, m) => fmtShort.format(at(q, m));
  const dayDate = (q, m) => fmtDay.format(at(q, m));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function pct(p) {
    if (p == null || Number.isNaN(p)) return "—";
    const v = p * 100;
    if (v > 0 && v < 1) return "<1%";
    if (v > 99 && v < 100) return ">99%";
    return `${Math.round(v)}%`;
  }
  const share = (s) => (s < 0.005 ? "<1%" : `${Math.round(s * 100)}%`);
  const people = (n) => `${n} ${n === 1 ? "person" : "people"}`;
  const peoplesPosts = (n) => (n === 1 ? "1 person's posts" : `${n} people's posts`);
  const listAnd = (items) =>
    items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
  const postUrl = (p) =>
    p.user ? `https://x.com/${encodeURIComponent(p.user)}/status/${p.id}` : `https://x.com/i/web/status/${p.id}`;

  function glyph(platform, size = 10) {
    const path = d3.symbol(SHAPES[platform] || d3.symbolCircle, size * size * 0.62)();
    return `<svg class="qv-glyph" width="${size}" height="${size}" viewBox="${-size / 2} ${-size / 2} ${size} ${size}" aria-hidden="true"><path d="${path}" fill="${venueTone(platform)}"/></svg>`;
  }
  const tcGlyph = (size = 10, hollow = false) =>
    `<svg class="qv-glyph" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${size * 0.36}" fill="${hollow ? C.paper : C.tc}" stroke="${C.tc}" stroke-width="1.5"/></svg>`;
  const diamondIcon = (size = 10, fill = "currentColor") =>
    `<svg class="qv-glyph" width="${size}" height="${size}" viewBox="0 0 10 10" aria-hidden="true"><path d="M5 0.6 9.4 5 5 9.4 0.6 5Z" fill="${fill}"/></svg>`;
  const chevron = (dir) =>
    `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="${dir < 0 ? "M8.5 3 4.5 7l4 4" : "M5.5 3l4 4-4 4"}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const flagIcon = () =>
    `<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 11V1.5M2.5 1.8h6.2L7.4 4l1.3 2.2H2.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  const logo = (m, size = 16) =>
    m.logo ? `<img class="qv-logo" src="${esc(m.logo)}" alt="" width="${size}" height="${size}" />` : "";

  // ------------------------------------------------------------ state

  const els = {
    index: document.getElementById("qx-index"),
    form: document.getElementById("qx-filters"),
    search: document.getElementById("qx-search"),
    domain: document.getElementById("qx-domain"),
    venue: document.getElementById("qx-venue"),
    outcome: document.getElementById("qx-outcome"),
    sort: document.getElementById("qx-sort"),
    list: document.getElementById("qx-list"),
    count: document.getElementById("qx-count"),
    empty: document.getElementById("qx-empty"),
    clear: document.getElementById("qx-clear"),
    view: document.getElementById("qx-view"),
    live: document.getElementById("qx-live"),
  };
  const state = {
    sort: "discussed",
    domain: "all",
    venue: "all",
    outcome: "all",
    search: "",
    id: null, // the question shown; null shows the list
    last: null, // the question shown last, marked in the list
    listY: null, // the list's scroll position when a question was opened from it
    asOf: null, // minutes since the question opened; set by a click, a key or a checked-date stop
    preview: null, // the date under the pointer, shown while hovering the chart
    mode: "counted",
    stopShown: undefined,
  };
  let chart = null;

  function readUrl() {
    const p = new URLSearchParams(location.search);
    state.sort = SORTS.includes(p.get("sort")) ? p.get("sort") : "discussed";
    state.domain = DATA.domains.some((d) => d.key === p.get("domain")) ? p.get("domain") : "all";
    state.venue = DATA.venues.some((v) => v.key === p.get("venue")) ? p.get("venue") : "all";
    state.outcome = ["YES", "NO"].includes(p.get("outcome")) ? p.get("outcome") : "all";
    return BY_ID.has(p.get("q")) ? p.get("q") : null;
  }

  function urlFor(id) {
    const p = new URLSearchParams();
    if (id) p.set("q", id);
    if (state.domain !== "all") p.set("domain", state.domain);
    if (state.venue !== "all") p.set("venue", state.venue);
    if (state.outcome !== "all") p.set("outcome", state.outcome);
    if (state.sort !== "discussed") p.set("sort", state.sort);
    const qs = p.toString();
    return `${location.pathname}${qs ? `?${qs}` : ""}`;
  }

  // ------------------------------------------------------------ list

  const byRank = (a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9);
  const paired = (q) => q.mo != null && q.to != null;
  const resolvedAt = (q) => q.t0 + q.resolved * 60000;
  const pairedFirst = (fn) => (a, b) => (paired(b) - paired(a)) || (paired(a) ? fn(a, b) : 0) || byRank(a, b);
  const SORTERS = {
    discussed: (a, b) => (b.n ?? -1) - (a.n ?? -1) || byRank(a, b),
    gap: pairedFirst((a, b) => Math.abs(b.mo - b.to) - Math.abs(a.mo - a.to)),
    tc: pairedFirst((a, b) => b.to - b.mo - (a.to - a.mo)),
    market: pairedFirst((a, b) => a.to - a.mo - (b.to - b.mo)),
    resolved: (a, b) => resolvedAt(b) - resolvedAt(a) || byRank(a, b),
    az: (a, b) => a.title.localeCompare(b.title, "en", { sensitivity: "base" }),
  };

  function matches(q) {
    if (state.domain !== "all" && q.domain !== state.domain) return false;
    if (state.venue !== "all" && !q.platforms.includes(state.venue)) return false;
    if (state.outcome !== "all" && q.outcome !== state.outcome) return false;
    if (state.search) {
      q._hay ??= [q.title, q.native, q.dlabel, ...q.markets.map((m) => `${m.label} ${m.question || ""}`)].join(" ").toLowerCase();
      return state.search.split(/\s+/).every((word) => q._hay.includes(word));
    }
    return true;
  }

  const sorted = () => [...QUESTIONS].sort(SORTERS[state.sort]);
  const visible = () => sorted().filter(matches);
  const rows = new Map([...els.list.querySelectorAll(".qr")].map((li) => [li.dataset.id, li]));

  function renderList() {
    const all = sorted();
    let shown = 0;
    for (const q of all) {
      const li = rows.get(String(q.id));
      if (!li) continue;
      const on = matches(q);
      li.hidden = !on;
      li.classList.toggle("is-last", String(q.id) === state.last);
      shown += on;
      els.list.append(li);
    }
    const total = QUESTIONS.length;
    els.count.textContent = shown === total ? `${total} ${total === 1 ? "question" : "questions"}` : `${shown} of ${total} questions`;
    els.empty.hidden = shown > 0;
    rows.forEach((li) => {
      const a = li.querySelector(".qr-link");
      if (a) a.href = urlFor(li.dataset.id);
    });
  }

  // The timeline in each row: the market's life from its opening to the day the outcome became
  // clear, on one clock for every row. Drawn when the row nears the viewport.
  const SPARK = { w: 260, h: 52, top: 5, bottom: 1, left: 1, right: 6, lo: -0.34, end: 1.06 };

  function sparkSteps(series, clear) {
    const out = [];
    let prev = null;
    for (const [minute, bp] of series) {
      if (minute > clear) break;
      const x = minute / clear;
      if (bp == null) {
        if (prev != null) out.push({ x, y: prev }, { x, y: NaN });
        prev = null;
      } else {
        out.push({ x, y: bp / 10000 });
        prev = bp / 10000;
      }
    }
    if (prev != null) out.push({ x: 1, y: prev });
    return out;
  }

  // Step segments of the tweet consensus between checked dates. A segment where no post counted
  // is drawn dashed. Each segment runs from one checked date to the next and then steps to the
  // next value.
  function tcSegments(q, xOf) {
    const stops = q.stops.filter((s) => s.pt != null);
    const solid = [], dashed = [];
    stops.forEach((s, i) => {
      const next = stops[i + 1];
      if (!next) return;
      const seg = [
        { x: xOf(s.m), y: s.pt, z: i },
        { x: xOf(next.m), y: s.pt, z: i },
        { x: xOf(next.m), y: next.pt, z: i },
      ];
      (s.n > 0 ? solid : dashed).push(...seg);
    });
    return { stops, solid, dashed };
  }

  function spark(q) {
    const clear = Math.max(1, q.clear);
    const xOf = (m) => clamp(m / clear, 0, 1);
    const marks = [
      Plot.ruleY([0.5], { x1: 0, x2: 1, stroke: FAINT, strokeDasharray: "2,2" }),
    ];
    const head = q.stops.find((s) => s.headline);
    if (head) marks.push(Plot.ruleX([xOf(head.m)], { y1: 0, y2: 1, stroke: C.rule }));
    for (const m of q.markets) {
      marks.push(Plot.line(sparkSteps(m.s, clear), { x: "x", y: "y", curve: "step-after", stroke: venueTone(m.platform), strokeWidth: 1, strokeOpacity: 0.9 }));
    }
    const tc = tcSegments(q, xOf);
    marks.push(Plot.line(tc.dashed, { x: "x", y: "y", z: "z", stroke: C.tc, strokeWidth: 1.75, strokeDasharray: "3,2" }));
    marks.push(Plot.line(tc.solid, { x: "x", y: "y", z: "z", stroke: C.tc, strokeWidth: 2.25 }));
    if (tc.stops.length === 1) marks.push(Plot.dot(tc.stops, { x: (s) => xOf(s.m), y: "pt", r: 2, fill: C.tc }));
    const posts = q.posts.filter((p) => p.m != null && p.m >= 0 && p.m <= clear);
    marks.push(Plot.ruleX(posts.filter((p) => !p.c), { x: (p) => p.m / clear, y1: -0.08, y2: -0.2, stroke: FAINT, strokeWidth: 1 }));
    marks.push(Plot.ruleX(posts.filter((p) => p.c), { x: (p) => p.m / clear, y1: -0.08, y2: -0.34, stroke: C.tc, strokeWidth: 1 }));
    marks.push(Plot.dot([{ x: SPARK.end, y: q.y }], { x: "x", y: "y", symbol: "diamond2", r: 4.5, fill: C.ink, stroke: C.paper, strokeWidth: 1 }));
    return Plot.plot({
      width: SPARK.w,
      height: SPARK.h,
      marginTop: SPARK.top,
      marginBottom: SPARK.bottom,
      marginLeft: SPARK.left,
      marginRight: SPARK.right,
      style: { overflow: "visible", background: "transparent" },
      x: { domain: [0, SPARK.end], axis: null },
      y: { domain: [SPARK.lo, 1], axis: null },
      marks,
    });
  }

  function drawSpark(li) {
    if (li.dataset.drawn) return;
    const q = BY_ID.get(li.dataset.id);
    const host = li.querySelector(".qr-spark");
    if (!q || !host) return;
    li.dataset.drawn = "1";
    const svg = spark(q);
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("qr-svg");
    host.prepend(svg);
  }

  const sparkObserver =
    "IntersectionObserver" in window
      ? new IntersectionObserver(
          (entries) => {
            for (const e of entries) {
              if (!e.isIntersecting) continue;
              drawSpark(e.target);
              sparkObserver.unobserve(e.target);
            }
          },
          { rootMargin: "600px 0px" },
        )
      : null;
  rows.forEach((li) => (sparkObserver ? sparkObserver.observe(li) : drawSpark(li)));
  // Rows far from the viewport are drawn a few at a time while the page is idle, so a fast
  // scroll never meets an empty row.
  const idle = window.requestIdleCallback || ((fn) => setTimeout(() => fn({ timeRemaining: () => 8 }), 50));
  const queue = [...rows.values()];
  const drawLater = (deadline) => {
    while (queue.length && deadline.timeRemaining() > 4) drawSpark(queue.shift());
    if (queue.length) idle(drawLater);
  };
  idle(drawLater);

  // ------------------------------------------------------------ switching between list and question

  function showQuestion(id, { push = false } = {}) {
    if (!BY_ID.has(id)) return showList({ push });
    if (state.id == null && !root.dataset.view) state.listY = window.scrollY; // opened from the list
    const changed = id !== state.id;
    state.id = id;
    state.last = id;
    if (changed) {
      state.asOf = null;
      state.preview = null;
      state.mode = "counted";
    }
    root.dataset.view = "question";
    els.index.hidden = true;
    els.view.hidden = false;
    const entry = { qx: "question", fromList: push || !!history.state?.fromList };
    if (push) history.pushState(entry, "", urlFor(id));
    else history.replaceState(entry, "", urlFor(id));
    if (changed || !chart) renderView();
    document.title = `${current().title} · ${PAGE_TITLE}`;
    window.scrollTo(0, 0);
    document.getElementById("qv-title")?.focus({ preventScroll: true });
  }

  function showList({ push = false } = {}) {
    if (chart) chart.dispose();
    chart = null;
    state.id = null;
    delete root.dataset.view;
    els.view.hidden = true;
    els.view.innerHTML = "";
    els.index.hidden = false;
    document.title = PAGE_TITLE;
    if (push) history.pushState({ qx: "list" }, "", urlFor(null));
    else history.replaceState({ qx: "list" }, "", urlFor(null));
    renderList();
    const row = state.last && rows.get(state.last);
    if (state.listY != null) window.scrollTo(0, state.listY);
    else if (row && !row.hidden) row.scrollIntoView({ block: "center" });
    else window.scrollTo(0, 0);
    state.listY = null;
    row?.querySelector(".qr-link")?.focus({ preventScroll: true });
  }

  window.addEventListener("popstate", () => {
    const id = readUrl();
    syncControls();
    if (id) showQuestion(id);
    else showList();
  });

  // ------------------------------------------------------------ question view: values at a date

  const current = () => BY_ID.get(state.id) || null;
  const shownM = () => state.preview ?? state.asOf;

  // The dates the reader can land on: every day since the market opened, the events on the chart
  // and the checked dates. q.asof gives each one with the market price the pipeline gives then,
  // and each venue's series holds its exact as-of price at each one. The "as of" date only ever
  // rests on these dates, so no price shown is read from between the drawn samples.
  function landingIndex(q, minute) {
    const a = q.asof;
    let lo = 0, hi = a.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (a[mid][0] < minute) lo = mid + 1;
      else hi = mid;
    }
    return lo > 0 && minute - a[lo - 1][0] <= a[lo][0] - minute ? lo - 1 : lo;
  }
  const snap = (q, minute) => (minute == null || !q.asof.length ? minute : q.asof[landingIndex(q, minute)][0]);
  // Dates the pointer and the arrow keys stop at on their way: checked dates and chart events.
  const eventMinutes = (q) =>
    (q._events ??= [...new Set([...q.stops.map((s) => s.m), q.clear, q.resolved])].sort((a, b) => a - b));

  // One arrow-key step (a day, or a week with Shift): the first event it crosses, else the
  // furthest landing date it reaches.
  function stepTo(q, m, step) {
    const lo = Math.min(m, m + step) - 0.5, hi = Math.max(m, m + step) + 0.5;
    const inside = (x) => x > lo && x < hi && Math.abs(x - m) >= 0.5;
    const crossed = eventMinutes(q).filter(inside);
    if (crossed.length) return step > 0 ? crossed[0] : crossed[crossed.length - 1];
    const reached = q.asof.map((a) => a[0]).filter(inside);
    if (!reached.length) return m;
    return step > 0 ? reached[reached.length - 1] : reached[0];
  }

  function venueAt(m, minute) {
    const s = m.s;
    let lo = 0, hi = s.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (s[mid][0] <= minute) lo = mid + 1;
      else hi = mid;
    }
    const point = s[lo - 1];
    return point && point[1] != null ? point[1] / 10000 : null;
  }

  const stopOn = (q, minute) => q.stops.find((s) => Math.abs(s.m - minute) < 0.5) || null;
  function stopBefore(q, minute) {
    let found = null;
    for (const s of q.stops) if (s.m <= minute + 0.5) found = s;
    return found;
  }

  // Published values on a checked date; on another landing date, each venue's exact as-of price
  // then, the market price the pipeline gives then and the last checked tweet consensus.
  // `priced` names the venues the market price is the mean of: same rules, same outcome, priced.
  function valuesAt(q, minute) {
    const here = stopOn(q, minute);
    const last = here || stopBefore(q, minute);
    const prices = q.markets.map((m) => ({ m, p: here ? here.vp[m.platform] ?? null : venueAt(m, minute) }));
    const priced = prices.filter((v) => v.m.exact && v.m.agrees && v.p != null);
    const mark = q.asof.length ? q.asof[landingIndex(q, minute)] : null;
    const market = here ? here.pm : mark && mark[1] != null ? mark[1] / 10000 : null;
    return { here, last, prices, priced, market, tc: last ? last.pt : null, n: last ? last.n : null };
  }

  // ------------------------------------------------------------ question view: render

  function modelMayKnow(q) {
    const sc = DATA.scorer || {};
    return sc.released_ms != null && sc.released_ms > resolvedAt(q);
  }

  function headHTML(q, order) {
    const i = order.findIndex((o) => String(o.id) === String(q.id));
    const prev = i > 0 ? order[i - 1] : null;
    const next = i >= 0 && i < order.length - 1 ? order[i + 1] : null;
    const step = (other, dir) =>
      other
        ? `<a class="qv-step" href="${esc(urlFor(String(other.id)))}" data-go="${esc(other.id)}" title="${esc(other.title)}">${dir < 0 ? `${chevron(-1)}Previous` : `Next${chevron(1)}`}</a>`
        : `<span class="qv-step is-off" aria-hidden="true">${dir < 0 ? `${chevron(-1)}Previous` : `Next${chevron(1)}`}</span>`;
    const venues = q.markets
      .map((m) => `<span class="qv-meta-venue">${logo(m, 14)}${esc(m.label)}</span>`)
      .join('<span class="qv-sep" aria-hidden="true">·</span>');
    const audits = (q.audit || []).map((a) => `<a href="${esc(a.href)}">${esc(a.label)} →</a>`);
    return `<nav class="qv-nav" aria-label="Questions">
        <a class="qv-back" href="${esc(urlFor(null))}" data-back>${chevron(-1)}All questions</a>
        <span class="qv-steps">${step(prev, -1)}<span class="qv-pos">${i >= 0 ? `${i + 1} of ${order.length}` : ""}</span>${step(next, 1)}</span>
      </nav>
      <header class="qv-head">
        <div class="qv-title-row">
          <h1 id="qv-title" tabindex="-1">${esc(q.title)}</h1>
          <span class="qv-badge">${diamondIcon(10)}<span>Resolved ${q.outcome} · ${shortDate(q, q.resolved)}</span></span>
        </div>
        <p class="qv-meta">${[
          `<span>${esc(q.dlabel)}</span>`,
          venues,
          q.condition ? `<button type="button" class="qv-rules-toggle" aria-expanded="false" aria-controls="qv-rules">Exact rules${chevron(1)}</button>` : "",
          ...audits,
        ]
          .filter(Boolean)
          .join('<span class="qv-sep" aria-hidden="true">·</span>')}</p>
        ${q.condition ? `<div class="qv-rules" id="qv-rules" hidden><p><strong>Resolves YES if</strong> ${esc(q.condition)}</p></div>` : ""}
      </header>`;
  }

  function readoutHTML() {
    return `<div class="qv-readout" id="qv-readout">
        <span class="qv-asof">
          <button type="button" class="qv-asof-step" data-step="-1" aria-label="Previous checked date">${chevron(-1)}</button>
          <span class="qv-asof-date" id="qv-asof-date"></span>
          <button type="button" class="qv-asof-step" data-step="1" aria-label="Next checked date">${chevron(1)}</button>
        </span>
        <span class="qv-read" id="qv-read-market"></span>
        <span class="qv-read is-tc" id="qv-read-tc"></span>
        <span class="qv-read is-out" id="qv-read-out"></span>
      </div>`;
  }

  function rulesCell(m) {
    const own = m.agrees ? "" : `<p>${esc(m.label)} settled ${esc(m.outcome)}.</p>`;
    if (m.reversed) {
      return `<details><summary>Same rules, asked the other way round</summary><p>${esc(m.label)} asks the opposite question, so its price is flipped to match this one.</p>${m.reason ? `<p>${esc(m.reason)}</p>` : ""}${own}</details>`;
    }
    const label = m.rules === "same" ? "Same rules" : "Similar rules";
    return m.reason || own ? `<details><summary>${label}</summary>${m.reason ? `<p>${esc(m.reason)}</p>` : ""}${own}</details>` : label;
  }

  function venuesHTML(q) {
    const body = q.markets
      .map(
        (m, i) => `<tr data-venue="${i}">
        <td class="qv-venue-cell"><span class="qv-venue" style="color:${venueTone(m.platform)}">${logo(m)}${
          m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.label)}</a>` : esc(m.label)
        }</span></td>
        <td class="qv-native">${esc(m.question || "—")}</td>
        <td class="qv-rules-cell">${rulesCell(m)}</td>
        <td class="num"><span class="qv-price">${glyph(m.platform)}<span data-price></span></span></td>
        <td class="num" data-error></td>
        <td class="num qv-plain">${esc(m.volume) || "—"}</td>
      </tr>`,
      )
      .join("");
    return `<table class="qv-table qv-venues">
      <thead><tr><th scope="col">Venue</th><th scope="col">Question on the venue</th><th scope="col">Rules</th><th scope="col" class="num">Chance of YES</th><th scope="col" class="num">Error</th><th scope="col" class="num">Volume</th></tr></thead>
      <tbody>${body}
        <tr class="is-tc"><td class="qv-venue-cell"><span class="qv-venue">Tweet consensus</span></td><td class="qv-native" data-tc-n></td><td></td><td class="num"><span class="qv-price"><span data-tc-glyph></span><span data-tc-price></span></span></td><td class="num" data-tc-error></td><td></td></tr>
      </tbody>
    </table>`;
  }

  function renderView() {
    const q = current();
    if (chart) chart.dispose();
    chart = null;
    if (!q) return;
    if (state.asOf == null) {
      const headline = q.stops.find((s) => s.headline) || q.stops[q.stops.length - 1];
      state.asOf = headline ? headline.m : q.end;
    }
    state.stopShown = undefined;
    const order = visible().some((o) => String(o.id) === String(q.id)) ? visible() : sorted();
    const audits = (q.audit || []).map((a) => `<a class="qv-audit" href="${esc(a.href)}">${esc(a.label)} →</a>`).join("");
    els.view.innerHTML = `
      ${headHTML(q, order)}
      ${readoutHTML()}
      <div class="qv-chart" id="qv-chart" tabindex="0" role="slider" aria-label="Date the chart shows" aria-valuemin="0" aria-valuemax="${q.end}">
        <div class="qv-main" id="qv-main"></div>
        <div class="qv-lane" id="qv-lane"></div>
        <div class="qv-events" id="qv-events"></div>
        <div class="qv-tip" id="qv-tip" hidden></div>
      </div>
      <section class="qv-section" aria-labelledby="qv-venues-title">
        <div class="qv-section-head"><h2 id="qv-venues-title"></h2></div>
        ${venuesHTML(q)}
      </section>
      <section class="qv-section" aria-labelledby="qv-posts-title">
        <div class="qv-section-head">
          <h2 id="qv-posts-title"></h2>
          <div class="qv-section-tools">
            ${audits}
            <div class="qv-seg" role="group" aria-label="Which posts to list">
              <button type="button" data-mode="counted" aria-pressed="true">Counted</button><button type="button" data-mode="all" aria-pressed="false">All</button>
            </div>
          </div>
        </div>
        <div id="qv-posts"></div>
      </section>`;
    chart = drawChart(q);
    update();
  }

  // ------------------------------------------------------------ chart

  function stepPoints(q, series) {
    const out = [];
    let prev = null;
    for (const [minute, bp] of series) {
      const t = at(q, minute);
      if (bp == null) {
        if (prev != null) out.push({ t, p: prev }, { t, p: NaN });
        prev = null;
      } else {
        out.push({ t, p: bp / 10000 });
        prev = bp / 10000;
      }
    }
    return out;
  }

  // Places labels at their values' heights, pushed apart just enough not to overlap.
  function layoutLabels(items, top, bottom, gap) {
    const placed = items.map((it) => ({ ...it, y: clamp(it.yRaw, top, bottom) })).sort((a, b) => a.yRaw - b.yRaw || a.order - b.order);
    for (let i = 1; i < placed.length; i++) placed[i].y = Math.max(placed[i].y, placed[i - 1].y + gap);
    if (placed.length && placed[placed.length - 1].y > bottom) {
      placed[placed.length - 1].y = bottom;
      for (let i = placed.length - 2; i >= 0; i--) placed[i].y = Math.min(placed[i].y, placed[i + 1].y - gap);
    }
    return placed;
  }

  function drawChart(q) {
    const chartEl = document.getElementById("qv-chart");
    const mainHost = document.getElementById("qv-main");
    const laneHost = document.getElementById("qv-lane");
    const eventsHost = document.getElementById("qv-events");
    const tip = document.getElementById("qv-tip");
    const measured = Math.floor(chartEl.getBoundingClientRect().width);
    const width = Math.max(360, measured);
    const gutter = width < 640 ? 144 : 176;
    const M = { left: 76, right: gutter };
    const H = { main: 300, mainTop: 40, mainBottom: 8, lane: 116, laneTop: 8, laneBottom: 38 };
    const domain = [at(q, 0), at(q, q.end)];
    const style = { fontFamily: FONT, fontSize: "12px", color: C.ink3, overflow: "visible", background: "transparent" };
    const tOf = (m) => at(q, m);
    const tc = tcSegments(q, tOf);
    const rel = DATA.scorer && DATA.scorer.released_ms;
    const relM = rel != null ? (rel - q.t0) / 60000 : null;
    const relInside = relM != null && relM > 0 && relM < q.end;
    const events = [Plot.ruleX([tOf(q.clear)], { stroke: C.ink3, strokeDasharray: "3,3", strokeOpacity: 0.7 })];
    if (relInside) events.push(Plot.ruleX([tOf(relM)], { stroke: C.ruleStrong, strokeDasharray: "1,3" }));

    const main = Plot.plot({
      width,
      height: H.main,
      marginLeft: M.left,
      marginRight: M.right,
      marginTop: H.mainTop,
      marginBottom: H.mainBottom,
      style,
      x: { type: "utc", domain, axis: null },
      y: {
        domain: [0, 1],
        ticks: [0, 0.25, 0.5, 0.75, 1],
        tickFormat: (d) => `${Math.round(d * 100)}%`,
        tickSize: 0,
        tickPadding: 10,
        grid: true,
        label: "Chance of YES",
        labelAnchor: "top",
        labelArrow: "none",
      },
      marks: [
        Plot.ruleY([0.5], { stroke: C.ruleStrong, strokeDasharray: "2,3" }),
        ...events,
        ...q.markets.map((m) =>
          Plot.line(stepPoints(q, m.s), { x: "t", y: "p", curve: "step-after", stroke: venueTone(m.platform), strokeWidth: 1.5 }),
        ),
        Plot.line(tc.dashed, { x: "x", y: "y", z: "z", stroke: C.tc, strokeWidth: 2, strokeDasharray: "5,4" }),
        Plot.line(tc.solid, { x: "x", y: "y", z: "z", stroke: C.tc, strokeWidth: 2.5 }),
        Plot.dot(tc.stops, {
          x: (s) => tOf(s.m),
          y: "pt",
          r: 3.25,
          fill: (s) => (s.n > 0 ? C.tc : C.paper),
          stroke: (s) => (s.n > 0 ? C.paper : C.tc),
          strokeWidth: 1.5,
        }),
      ],
    });
    const lane = Plot.plot({
      width,
      height: H.lane,
      marginLeft: M.left,
      marginRight: M.right,
      marginTop: H.laneTop,
      marginBottom: H.laneBottom,
      style,
      x: { type: "utc", domain, tickSize: 4, ticks: Math.max(3, Math.floor((width - M.left - M.right) / 110)), label: null },
      y: { domain: [-1.2, 1.2], axis: null },
      marks: [
        Plot.ruleY([0], { stroke: C.rule }),
        ...events,
        Plot.text(
          [
            { y: 0.85, s: "Leans YES" },
            { y: -0.85, s: "Leans NO" },
          ],
          { x: () => domain[0], y: "y", text: "s", fill: C.ink3, textAnchor: "end", dx: -10 },
        ),
        Plot.text([{ y: 0, s: "Posts" }], { x: () => domain[0], y: "y", text: "s", fill: C.ink2, fontWeight: 600, textAnchor: "end", dx: -10 }),
      ],
    });
    mainHost.replaceChildren(main);
    laneHost.replaceChildren(lane);

    const xs = main.scale("x"), ys = main.scale("y"), ly = lane.scale("y");
    const toX = (minute) => xs.apply(at(q, minute));
    const toM = (px) => clamp((xs.invert(px).getTime() - q.t0) / 60000, 0, q.end);
    const frame = { left: M.left, right: width - M.right, top: H.mainTop, bottom: H.main - H.mainBottom };
    const laneFrame = { top: H.laneTop, bottom: H.lane - H.laneBottom };

    // Events on the time axis, above the chart: the opening, the outcome becoming clear and the
    // AI model's release when it falls inside the market's life.
    const ev = d3.select(main).append("g").attr("class", "qv-ev").attr("text-anchor", "start");
    const tops = [{ x: frame.left, text: `Opened ${dayDate(q, 0)}`, anchor: "start", rank: 2 }];
    tops.push({ x: toX(q.clear), text: `Outcome clear ${dayDate(q, q.clear)}`, anchor: "end", rank: 0, dx: -4 });
    const evTexts = tops.map((t) => {
      const node = ev.append("text").attr("x", t.x + (t.dx || 0)).attr("y", frame.top - 6).attr("text-anchor", t.anchor).text(t.text);
      return { ...t, node };
    });
    const placed = [];
    for (const t of [...evTexts].sort((a, b) => a.rank - b.rank)) {
      const box = t.node.node().getBBox();
      if (t.anchor === "end" && box.x < frame.left) {
        t.node.attr("text-anchor", "start").attr("x", t.x + 4);
      }
      const b = t.node.node().getBBox();
      if (placed.some((p) => b.x < p.x + p.width + 8 && p.x < b.x + b.width + 8)) t.node.attr("display", "none");
      else placed.push(b);
    }

    // The AI model's release, when it falls inside the market's life, is labelled at the foot
    // of its rule, clear of the labels above the chart.
    if (relInside) {
      const xRel = toX(relM);
      ev.append("text")
        .attr("x", xRel - 4)
        .attr("y", frame.bottom - 6)
        .attr("text-anchor", xRel - frame.left > 160 ? "end" : "start")
        .attr("dx", xRel - frame.left > 160 ? 0 : 8)
        .text(`AI model released ${dayDate(q, relM)}`);
    }

    const ov = d3.select(main).append("g").attr("class", "qv-ov").attr("text-anchor", "start");
    const future = ov.append("rect").attr("class", "qv-future").attr("y", frame.top - 2).attr("height", frame.bottom - frame.top + 4);
    const cross = ov.append("line").attr("class", "qv-cross").attr("y1", frame.top - 2).attr("y2", frame.bottom);
    const dateText = ov.append("text").attr("class", "qv-date").attr("y", frame.top - 22);
    // The outcome: a short ink segment ending in a diamond at 0% or 100% on the resolution date.
    const xr = toX(q.resolved), yr = ys.apply(q.y);
    ov.append("line").attr("class", "qv-end").attr("x1", Math.max(frame.left, xr - 18)).attr("x2", xr).attr("y1", yr).attr("y2", yr);
    ov.append("path")
      .attr("d", d3.symbol(d3.symbolDiamond, 110)())
      .attr("transform", `translate(${xr},${yr})`)
      .attr("fill", C.ink)
      .attr("stroke", C.paper)
      .attr("stroke-width", 1.5);
    const marksG = ov.append("g");
    const guidesG = ov.append("g").attr("class", "qv-guides");
    const labelsG = ov.append("g").attr("class", "qv-labels");

    const lov = d3.select(lane).append("g").attr("class", "qv-ov");
    const laneFuture = lov.append("rect").attr("class", "qv-future").attr("y", laneFrame.top).attr("height", laneFrame.bottom - laneFrame.top);
    const laneCross = lov.append("line").attr("class", "qv-cross").attr("y1", laneFrame.top).attr("y2", laneFrame.bottom);
    const dotsG = d3.select(lane).append("g").attr("class", "qv-lane-dots");
    const laneNote = d3.select(lane).append("text").attr("class", "qv-lane-note").attr("y", ly.apply(0) - 8).attr("text-anchor", "middle");

    // Checked dates: stops under the time axis. Labels the study names are written out; when
    // two would overlap, the later one moves to a second row, and others go unlabelled.
    eventsHost.style.setProperty("--qv-left", `${M.left}px`);
    eventsHost.innerHTML = `<span class="qv-events-label">Checked</span>${q.stops
      .map(
        (s, i) => `<button type="button" class="qv-stop${s.headline ? " is-headline" : ""}" data-m="${s.m}" data-i="${i}" style="left:${toX(s.m).toFixed(1)}px" aria-pressed="false" aria-label="${esc(`${longDate(q, s.m)}, ${s.label.toLowerCase()}`)}" title="${esc(`${s.label} · ${shortDate(q, s.m)}`)}"><i></i>${s.axis ? `<span>${esc(s.axis)}</span>` : ""}</button>`,
      )
      .join("")}${
      modelMayKnow(q)
        ? `<span class="qv-flag" style="left:${frame.right + 12}px" tabindex="0" title="${esc(`The AI model that read the posts, ${DATA.scorer.model}, came out on ${DATA.scorer.released}, after this question resolved.`)}">${flagIcon()}<span>Model may know the outcome</span><span class="sr-only">: the AI model that read the posts came out on ${esc(DATA.scorer.released)}, after this question resolved.</span></span>`
        : ""
    }`;
    const stopEls = [...eventsHost.querySelectorAll(".qv-stop")];
    const byPriority = [...stopEls].sort((a, b) => {
      const sa = q.stops[a.dataset.i], sb = q.stops[b.dataset.i];
      return sb.headline - sa.headline || sb.named - sa.named || sa.m - sb.m;
    });
    // Labels stay inside the plot's width (the gutter holds the model flag): one near an edge
    // slides inward from its stop.
    const rowsTaken = [[], []];
    for (const el of byPriority) {
      const label = el.querySelector("span");
      if (!label) continue;
      const x = parseFloat(el.style.left), w = label.offsetWidth;
      const shift = Math.min(0, frame.right + 4 - (x + w / 2)) || Math.max(0, frame.left - 30 - (x - w / 2));
      const box = [x - w / 2 + shift, x + w / 2 + shift];
      const free = (row) => rowsTaken[row].every(([a, b]) => box[1] + 6 < a || b + 6 < box[0]);
      const row = free(0) ? 0 : free(1) ? 1 : -1;
      if (row < 0) label.remove();
      else {
        rowsTaken[row].push(box);
        el.classList.toggle("is-row2", row === 1);
        if (shift) label.style.transform = `translateX(${shift.toFixed(1)}px)`;
      }
    }

    function overlay(minute) {
      const x = toX(minute);
      future.attr("x", x).attr("width", Math.max(0, frame.right - x));
      laneFuture.attr("x", x).attr("width", Math.max(0, frame.right - x));
      cross.attr("x1", x).attr("x2", x);
      laneCross.attr("x1", x).attr("x2", x);
      dateText
        .attr("x", x)
        .attr("text-anchor", x > frame.right - 50 ? "end" : x < frame.left + 50 ? "start" : "middle")
        .text(shortDate(q, minute));
      const v = valuesAt(q, minute);
      const items = v.prices
        .filter((it) => it.p != null)
        .map((it, i) => ({
          key: it.m.platform,
          name: it.m.label,
          value: pct(it.p),
          p: it.p,
          shape: SHAPES[it.m.platform],
          fill: venueTone(it.m.platform),
          kind: "venue",
          order: i + 1,
        }));
      if (v.tc != null) {
        items.push({ key: "tc", name: "Tweet consensus", value: pct(v.tc), p: v.tc, shape: d3.symbolCircle, fill: C.tc, kind: "tc", hollow: !v.n, order: 0 });
      }
      marksG
        .selectAll("path")
        .data(items, (d) => d.key)
        .join("path")
        .attr("d", (d) => d3.symbol(d.shape, d.kind === "tc" ? 70 : 56)())
        .attr("fill", (d) => (d.hollow ? C.paper : d.fill))
        .attr("stroke", (d) => (d.hollow ? d.fill : C.paper))
        .attr("stroke-width", 1.5)
        .attr("transform", (d) => `translate(${x},${ys.apply(d.p)})`);
      // Labels sit in the right-hand gutter, joined to their marks by leader lines. The outcome
      // takes part in the layout so nothing overlaps it.
      const outcome = { key: "out", name: `Resolved ${q.outcome}`, value: "", p: q.y, fill: C.ink, kind: "out", order: -1 };
      const placedLabels = layoutLabels(
        [...items, outcome].map((d) => ({ ...d, yRaw: ys.apply(d.p) })),
        frame.top - 4,
        frame.bottom + 2,
        17,
      );
      const gx = frame.right + 10;
      guidesG
        .selectAll("path")
        .data(placedLabels, (d) => d.key)
        .join("path")
        .attr("stroke", (d) => d.fill)
        .attr("stroke-opacity", (d) => (d.kind === "out" ? 0.9 : 0.55))
        .attr("stroke-dasharray", (d) => (d.kind === "out" ? null : "1.5,2.5"))
        .attr("d", (d) => {
          const start = d.kind === "out" ? xr + 6 : x + 7;
          const yr0 = d.yRaw;
          if (start >= gx) return `M${gx},${d.y}h2`;
          return `M${start},${yr0}H${gx - 6}L${gx},${d.y}h2`;
        });
      labelsG
        .selectAll("g")
        .data(placedLabels, (d) => d.key)
        .join((enter) => {
          const g = enter.append("g");
          g.append("text");
          return g;
        })
        .attr("transform", (d) => `translate(${gx + 6},${d.y + 4})`)
        .each(function (d) {
          const text = d3.select(this).select("text").attr("class", `qv-label is-${d.kind}`).attr("fill", d.fill);
          text.selectAll("tspan").remove();
          text.append("tspan").attr("class", "qv-label-name").text(d.name);
          if (d.value) text.append("tspan").attr("class", "qv-label-value").attr("dx", 5).text(d.value);
        });
    }

    function lane_(stop, rows) {
      const r = (row) => (row[2] != null ? 2.5 + 9 * Math.sqrt(row[2]) : 2.5);
      const ordered = [...rows].sort((a, b) => r(b) - r(a));
      dotsG
        .selectAll("circle")
        .data(ordered, (row) => row[0])
        .join("circle")
        .attr("class", "qv-lane-dot")
        .attr("data-post", (row) => row[0])
        .attr("cx", (row) => toX(q.posts[row[0]].m ?? 0))
        .attr("cy", (row) => ly.apply(clamp(row[1], -1, 1)))
        .attr("r", r)
        .attr("fill", (row) => (row[2] != null ? C.tc : C.paper))
        .attr("fill-opacity", (row) => (row[2] != null ? 0.45 : 1))
        .attr("stroke", (row) => (row[2] != null ? C.tc : C.ruleStrong))
        .attr("stroke-opacity", (row) => (row[2] != null ? 0.9 : 1))
        .attr("stroke-width", 1);
      dotsG.datum(stop);
      const counted = stop ? stop.rows.filter((row) => row[2] != null).length : 0;
      const note = !stop
        ? ""
        : !stop.rows.length
          ? `No posts found before ${dayDate(q, stop.m)}`
          : !counted
            ? `No post counted as of ${dayDate(q, stop.m)}`
            : "";
      const nx = stop ? clamp(toX(stop.m) / 2 + frame.left / 2, frame.left + 90, frame.right - 90) : frame.left;
      laneNote.attr("x", nx).text(note);
    }

    // Snap to a checked date or chart event within a few pixels of the pointer, else to the
    // nearest landing date.
    function pointerM(event) {
      const [px] = d3.pointer(event, main);
      return eventMinutes(q).find((m) => Math.abs(toX(m) - px) <= 5) ?? snap(q, toM(px));
    }
    main.addEventListener("pointermove", (event) => setPreview(pointerM(event)));
    main.addEventListener("pointerleave", () => setPreview(null));
    main.addEventListener("click", (event) => pin(pointerM(event)));

    function showTip(dot) {
      const index = Number(dot.dataset.post);
      const stop = dotsG.datum();
      const row = stop && stop.rows.find((rw) => rw[0] === index);
      if (!row) return;
      const p = q.posts[index];
      const lean = row[1] > 0 ? "Leans YES" : row[1] < 0 ? "Leans NO" : "Leans neither way";
      tip.innerHTML = `<strong>${p.user ? `@${esc(p.user)}` : "Post"}</strong> · ${p.m == null ? "" : shortDate(q, p.m)}<br>${
        row[2] != null ? `${lean} · ${share(row[2])} of the consensus` : `Not counted: ${esc(row[3]).toLowerCase()}`
      }`;
      tip.hidden = false;
      const box = chartEl.getBoundingClientRect(), d = dot.getBoundingClientRect();
      const left = d.right - box.left + 8;
      tip.style.left = `${Math.min(left, box.width - tip.offsetWidth)}px`;
      tip.style.top = `${d.top - box.top - tip.offsetHeight - 6}px`;
      highlight(index);
    }
    lane.addEventListener("pointerover", (event) => {
      const dot = event.target.closest?.(".qv-lane-dot");
      if (dot) showTip(dot);
    });
    lane.addEventListener("pointerout", (event) => {
      if (event.target.closest?.(".qv-lane-dot")) {
        tip.hidden = true;
        highlight(null);
      }
    });
    lane.addEventListener("click", (event) => {
      const dot = event.target.closest?.(".qv-lane-dot");
      const row = dot && document.querySelector(`#qv-posts tr[data-post="${dot.dataset.post}"]`);
      if (row) row.scrollIntoView({ block: "center", behavior: "smooth" });
    });

    // Compare measured widths with measured widths: the drawing is never narrower than 360px,
    // so comparing against the drawn width would redraw forever on narrower screens.
    let width0 = measured;
    const resize = new ResizeObserver(() => {
      const w = Math.floor(chartEl.getBoundingClientRect().width);
      if (Math.abs(w - width0) < 2) return;
      width0 = w;
      requestAnimationFrame(() => {
        if (chart && chart.q === q) {
          chart.dispose();
          chart = drawChart(q);
          state.stopShown = undefined;
          update();
        }
      });
    });
    resize.observe(chartEl);

    return {
      q,
      overlay,
      lane: lane_,
      stops: stopEls,
      dispose() {
        resize.disconnect();
      },
    };
  }

  function highlight(index) {
    document.querySelectorAll("#qv-posts tr.is-hl").forEach((tr) => tr.classList.remove("is-hl"));
    document.querySelectorAll(".qv-lane-dot.is-hl").forEach((dot) => dot.classList.remove("is-hl"));
    if (index == null) return;
    document.querySelector(`#qv-posts tr[data-post="${index}"]`)?.classList.add("is-hl");
    document.querySelector(`.qv-lane-dot[data-post="${index}"]`)?.classList.add("is-hl");
  }

  // ------------------------------------------------------------ values that follow the date

  let pending = 0;
  function update() {
    pending = 0;
    const q = current();
    if (!q || !chart) return;
    const minute = shownM();
    chart.overlay(minute);
    const v = valuesAt(q, minute);
    readout(q, minute, v);
    venues(q, v);
    chart.stops.forEach((b) => {
      const m = Number(b.dataset.m);
      b.setAttribute("aria-pressed", v.here ? Math.abs(v.here.m - m) < 0.5 : false);
      b.classList.toggle("is-current", !!v.last && Math.abs(v.last.m - m) < 0.5);
    });
    const chartEl = document.getElementById("qv-chart");
    chartEl.setAttribute("aria-valuenow", Math.round(minute));
    chartEl.setAttribute("aria-valuetext", longDate(q, minute));
    const key = `${v.last ? v.last.m : "none"}|${state.mode}`;
    if (key !== state.stopShown) {
      state.stopShown = key;
      posts(q, v.last);
    }
  }
  const schedule = () => {
    if (!pending) pending = requestAnimationFrame(update);
  };
  // Both land on a landing date, so the values shown are always exact as-of values.
  function setPreview(minute) {
    const q = current();
    state.preview = q && minute != null ? snap(q, minute) : null;
    schedule();
  }
  function pin(minute) {
    const q = current();
    if (!q) return;
    minute = snap(q, minute);
    state.asOf = minute;
    state.preview = null;
    schedule();
    const v = valuesAt(q, minute);
    els.live.textContent = `${longDate(q, minute)}: ${marketText(q, v)}. ${tcText(q, v)}.`;
  }

  const averaged = (q, v) =>
    v.here ? q.markets.filter((m) => m.exact && m.agrees && v.here.vp[m.platform] != null) : v.priced.map((it) => it.m);

  function marketText(q, v) {
    const who = averaged(q, v);
    if (v.market == null) return "No market price yet";
    return who.length === 1 ? `${who[0].label} ${pct(v.market)} YES` : `Markets average ${pct(v.market)} YES`;
  }
  function tcText(q, v) {
    if (v.tc == null) return "Tweet consensus not checked yet";
    const from = v.n ? `from ${people(v.n)}` : "no post counted";
    return `Tweet consensus ${pct(v.tc)} YES, ${from}${v.here ? "" : `, last checked ${dayDate(q, v.last.m)}`}`;
  }

  function readout(q, minute, v) {
    const stop = v.here;
    document.getElementById("qv-asof-date").innerHTML = `<strong>${shortDate(q, minute)}</strong>${stop ? `<span> · ${esc(stop.short)}</span>` : ""}`;
    const who = averaged(q, v);
    document.getElementById("qv-read-market").innerHTML =
      v.market == null
        ? "No market price yet"
        : `${who.length === 1 ? esc(who[0].label) : "Markets average"} <strong>${pct(v.market)}</strong> YES`;
    let tcHTML;
    if (v.tc == null) tcHTML = "Tweet consensus not checked yet";
    else {
      const from = v.n ? people(v.n) : "no post counted";
      const since = v.here ? "" : ` · last checked ${dayDate(q, v.last.m)}`;
      tcHTML = `Tweet consensus <strong>${pct(v.tc)}</strong> YES <span class="qv-read-sub">(${from}${since})</span>`;
    }
    document.getElementById("qv-read-tc").innerHTML = tcHTML;
    document.getElementById("qv-read-out").innerHTML = `${diamondIcon(10)}<strong>Resolved ${q.outcome}</strong>`;
    const prev = [...q.stops].reverse().find((s) => s.m < state.asOf - 0.5);
    const next = q.stops.find((s) => s.m > state.asOf + 0.5);
    document.querySelector('.qv-asof-step[data-step="-1"]').disabled = !prev;
    document.querySelector('.qv-asof-step[data-step="1"]').disabled = !next;
  }

  function venues(q, v) {
    document.getElementById("qv-venues-title").textContent = `Markets as of ${shortDate(q, shownM())}`;
    document.querySelectorAll(".qv-venues tr[data-venue]").forEach((tr) => {
      const it = v.prices[Number(tr.dataset.venue)];
      tr.querySelector("[data-price]").textContent = it.p == null ? "No recent price" : pct(it.p);
      tr.querySelector("[data-error]").textContent = it.p == null ? "—" : errorText(q, it.p);
    });
    const tcRow = document.querySelector(".qv-venues tr.is-tc");
    tcRow.querySelector("[data-tc-glyph]").innerHTML = v.tc == null ? "" : tcGlyph(10, !v.n);
    tcRow.querySelector("[data-tc-price]").textContent = v.tc == null ? "Not checked yet" : pct(v.tc);
    tcRow.querySelector("[data-tc-error]").textContent = v.tc == null ? "—" : errorText(q, v.tc);
    tcRow.querySelector("[data-tc-n]").textContent =
      v.n == null ? "" : v.n === 0 ? "No post counted" : `From ${peoplesPosts(v.n)}`;
  }
  // Measured from the rounded price shown beside it, so the two always add up.
  function errorText(q, p) {
    const points = Math.abs(Math.round(p * 100) - q.y * 100);
    return `${points} ${points === 1 ? "point" : "points"}`;
  }

  function posts(q, stop) {
    const host = document.getElementById("qv-posts");
    const title = document.getElementById("qv-posts-title");
    const seg = document.querySelectorAll(".qv-seg button");
    if (!stop) {
      title.textContent = "Posts";
      seg[0].parentNode.hidden = true;
      host.innerHTML = q.stops.length
        ? `<p class="qv-empty-note">The tweet consensus was first checked on ${longDate(q, q.stops[0].m)}.</p>`
        : '<p class="qv-empty-note">The tweet consensus was never checked on this question.</p>';
      chart.lane(null, []);
      return;
    }
    const counted = stop.rows.filter((row) => row[2] != null);
    title.textContent = `Posts as of ${shortDate(q, stop.m)}`;
    seg[0].parentNode.hidden = !stop.rows.length;
    seg.forEach((b) => {
      b.setAttribute("aria-pressed", b.dataset.mode === state.mode);
      b.textContent = b.dataset.mode === "counted" ? `Counted (${counted.length})` : `All (${stop.rows.length})`;
    });
    const shown = state.mode === "counted" ? counted : stop.rows;
    chart.lane(stop, shown);
    const withheld = stop.withheld
      ? `<p class="qv-empty-note">${stop.withheld} ${stop.withheld === 1 ? "post that was read is" : "posts that were read are"} no longer public and not listed.</p>`
      : "";
    if (!stop.rows.length) {
      host.innerHTML = `<p class="qv-empty-note">The search found no posts on this question before ${longDate(q, stop.m)}.</p>${withheld}`;
      return;
    }
    if (!shown.length) {
      host.innerHTML = `<p class="qv-empty-note">No post counted as of ${longDate(q, stop.m)}. <button type="button" class="qv-more" data-mode="all">Show all ${stop.rows.length} posts read</button></p>${withheld}`;
      return;
    }
    const ordered = [...shown].sort((a, b) => (b[2] ?? -1) - (a[2] ?? -1) || (q.posts[b[0]].m ?? 0) - (q.posts[a[0]].m ?? 0));
    const top = Math.max(...counted.map((row) => row[2]), 0);
    host.innerHTML = `<table class="qv-table qv-posts">
      <thead><tr><th scope="col">Date</th><th scope="col">Account</th><th scope="col">Leans</th><th scope="col">Share of the consensus</th><th scope="col">Post</th></tr></thead>
      <tbody>${ordered.map((row) => postRow(q, stop, row, top)).join("")}</tbody>
    </table>${withheld}`;
  }

  // Share bars are scaled to the largest share in the list; the number gives the share.
  function postRow(q, stop, [index, lean, weight, reason], top) {
    const p = q.posts[index];
    const side = lean > 0 ? "YES" : lean < 0 ? "NO" : "Neither";
    const leanCell = `<span class="qv-bar"><b>${side}</b><i style="width:${Math.max(2, Math.abs(lean) * 40).toFixed(0)}px"></i></span>`;
    const weightCell =
      weight != null
        ? `<span class="qv-bar is-weight"><b>${share(weight)}</b><i style="width:${Math.max(2, (top > 0 ? weight / top : 0) * 48).toFixed(0)}px"></i></span>`
        : `<span class="pt-reason">Not counted: ${esc(reason).toLowerCase()}</span>`;
    const long = p.text.length > 180 || p.text.split("\n").length > 2 || p.parent;
    const issue = new URLSearchParams({
      title: `Scoring error: post ${p.id} on ${q.id}`,
      body: [
        `Question: ${q.title}`,
        `Question ID: ${q.id}`,
        `Post: ${postUrl(p)}`,
        `Post ID: ${p.id}`,
        `Checked date: ${longDate(q, stop.m)}`,
        "",
        "What looks wrong:",
        "",
      ].join("\n"),
    });
    return `<tr data-post="${index}">
      <td class="pt-date">${p.m == null ? "—" : shortDate(q, p.m)}</td>
      <td class="pt-user"><a href="${esc(postUrl(p))}" target="_blank" rel="noopener">${p.user ? `@${esc(p.user)}` : "View post"}</a></td>
      <td>${leanCell}</td>
      <td>${weightCell}</td>
      <td class="pt-text">
        ${p.parent ? `<p class="pt-parent" hidden>Replying to: ${esc(p.parent)}</p>` : ""}
        <p class="${long ? "is-clamped" : ""}">${esc(p.text) || "The text of this post is not public."}</p>
        <span class="pt-actions">${long ? '<button type="button" class="qv-more" data-expand aria-expanded="false">Show all</button>' : ""}<a class="pt-report" href="${esc(DATA.issues)}?${issue}" target="_blank" rel="noopener">Report a scoring error</a></span>
      </td>
    </tr>`;
  }

  // ------------------------------------------------------------ events

  const plainClick = (event) => event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;

  els.list.addEventListener("click", (event) => {
    const link = event.target.closest(".qr-link");
    if (!link || !plainClick(event)) return;
    event.preventDefault();
    showQuestion(link.closest(".qr").dataset.id, { push: true });
  });
  els.list.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const links = [...els.list.querySelectorAll(".qr:not([hidden]) .qr-link")];
    const i = links.indexOf(document.activeElement);
    if (i < 0) return;
    event.preventDefault();
    links[clamp(i + (event.key === "ArrowDown" ? 1 : -1), 0, links.length - 1)].focus();
  });

  const onFilter = () => {
    renderList();
    history.replaceState(history.state, "", urlFor(null));
  };
  els.form.addEventListener("submit", (event) => event.preventDefault());
  els.search.addEventListener("input", () => {
    state.search = els.search.value.trim().toLowerCase();
    onFilter();
  });
  for (const [key, el] of [["domain", els.domain], ["venue", els.venue], ["outcome", els.outcome], ["sort", els.sort]]) {
    el.addEventListener("change", () => {
      state[key] = el.value;
      onFilter();
    });
  }
  els.clear.addEventListener("click", () => {
    state.search = "";
    state.domain = state.venue = state.outcome = "all";
    syncControls();
    onFilter();
    els.search.focus();
  });
  function syncControls() {
    els.search.value = state.search;
    els.sort.value = state.sort;
    els.domain.value = state.domain;
    els.venue.value = state.venue;
    els.outcome.value = state.outcome;
  }

  function stepStop(dir) {
    const q = current();
    if (!q) return;
    const m = state.asOf;
    const target = dir < 0 ? [...q.stops].reverse().find((s) => s.m < m - 0.5) : q.stops.find((s) => s.m > m + 0.5);
    if (target) pin(target.m);
  }

  els.view.addEventListener("click", (event) => {
    const go = event.target.closest("[data-go]");
    if (go && plainClick(event)) {
      event.preventDefault();
      return showQuestion(go.dataset.go);
    }
    const back = event.target.closest("[data-back]");
    if (back && plainClick(event)) {
      event.preventDefault();
      if (history.state?.fromList) history.back();
      else showList({ push: true });
      return;
    }
    const rules = event.target.closest(".qv-rules-toggle");
    if (rules) {
      const open = rules.getAttribute("aria-expanded") !== "true";
      rules.setAttribute("aria-expanded", open);
      document.getElementById("qv-rules").hidden = !open;
      return;
    }
    const stepper = event.target.closest(".qv-asof-step");
    if (stepper) return stepStop(Number(stepper.dataset.step));
    const stop = event.target.closest(".qv-stop");
    if (stop) return pin(Number(stop.dataset.m));
    const mode = event.target.closest("[data-mode]");
    if (mode) {
      state.mode = mode.dataset.mode;
      return update();
    }
    const more = event.target.closest("[data-expand]");
    if (more) {
      const cell = more.closest(".pt-text");
      const open = more.getAttribute("aria-expanded") !== "true";
      more.setAttribute("aria-expanded", open);
      more.textContent = open ? "Show less" : "Show all";
      cell.querySelector("p:not(.pt-parent)").classList.toggle("is-clamped", !open);
      const parent = cell.querySelector(".pt-parent");
      if (parent) parent.hidden = !open;
    }
  });
  els.view.addEventListener("pointerover", (event) => {
    const row = event.target.closest?.("#qv-posts tr[data-post]");
    if (row) highlight(Number(row.dataset.post));
    const stop = event.target.closest?.(".qv-stop");
    if (stop) setPreview(Number(stop.dataset.m));
  });
  els.view.addEventListener("pointerout", (event) => {
    if (event.target.closest?.("#qv-posts tr[data-post]") && !event.relatedTarget?.closest?.("#qv-posts tr[data-post]")) highlight(null);
    if (event.target.closest?.(".qv-stop") && !event.relatedTarget?.closest?.(".qv-stop")) setPreview(null);
  });
  els.view.addEventListener("keydown", (event) => {
    if (event.target.id !== "qv-chart") return;
    const q = current();
    if (!q) return;
    const m = state.asOf;
    let next;
    const step = (event.shiftKey ? 7 : 1) * DAY;
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") next = stepTo(q, m, -step);
    else if (event.key === "ArrowRight" || event.key === "ArrowUp") next = stepTo(q, m, step);
    else if (event.key === "PageUp") {
      next = [...q.stops].reverse().find((s) => s.m < m - 0.5)?.m ?? 0;
    } else if (event.key === "PageDown") {
      next = q.stops.find((s) => s.m > m + 0.5)?.m ?? q.end;
    } else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = q.end;
    else return;
    event.preventDefault();
    pin(clamp(next, 0, q.end));
  });

  // ------------------------------------------------------------ start

  const first = readUrl();
  syncControls();
  renderList();
  if (first) showQuestion(first);
  else {
    delete root.dataset.view;
    history.replaceState({ qx: "list" }, "", urlFor(null));
  }
})();
