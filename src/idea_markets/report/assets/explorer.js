// Questions page: the question list and the view of one question.
// Reads the JSON in #questions-data (written by shared_explorer.questions_data) and needs the
// d3 and Plot globals. Every figure shown comes from that JSON; nothing here rescores a question.
(() => {
  "use strict";

  const root = document.getElementById("questions");
  const dataEl = document.getElementById("questions-data");
  if (!root || !dataEl || !window.Plot || !window.d3) return;
  const DATA = JSON.parse(dataEl.textContent);
  const QUESTIONS = DATA.questions || [];
  const BY_ID = new Map(QUESTIONS.map((q) => [String(q.id), q]));
  const SORTS = ["discussed", "gap", "tc", "market", "resolved", "az"];
  const SHAPES = { polymarket: d3.symbolCircle, kalshi: d3.symbolTriangle, manifold: d3.symbolSquare };
  const TONES = { polymarket: "--venue-1", kalshi: "--venue-2", manifold: "--venue-3" };
  const DAY = 1440; // minutes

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
  };
  const FONT = token("--sans", "Manrope, sans-serif");
  const venueTone = (platform) => token(TONES[platform] || "--venue-2", "#52525B");

  // ------------------------------------------------------------ formatting

  const fmtLong = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "long", day: "numeric", year: "numeric" });
  const fmtShort = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
  const fmtMonth = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", year: "numeric" });
  const at = (q, m) => new Date(q.t0 + m * 60000);
  const longDate = (q, m) => fmtLong.format(at(q, m));
  const shortDate = (q, m) => fmtShort.format(at(q, m));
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
  const onOutcome = (q, p) => (p == null ? null : q.y ? p : 1 - p);
  const peoplesPosts = (n) =>
    n === 0 ? "no posts counted" : `${n === 1 ? "1 person's" : `${n} people's`} posts counted`;
  const listAnd = (items) =>
    items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
  const postUrl = (p) =>
    p.user ? `https://x.com/${encodeURIComponent(p.user)}/status/${p.id}` : `https://x.com/i/web/status/${p.id}`;

  function glyph(platform, size = 10) {
    const path = d3.symbol(SHAPES[platform] || d3.symbolCircle, size * size * 0.62)();
    return `<svg width="${size}" height="${size}" viewBox="${-size / 2} ${-size / 2} ${size} ${size}" aria-hidden="true"><path d="${path}" fill="${venueTone(platform)}"/></svg>`;
  }
  const tcGlyph = (size = 10) =>
    `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${size * 0.38}" fill="${C.tc}"/></svg>`;

  // ------------------------------------------------------------ state

  const els = {
    search: document.getElementById("qx-search"),
    domain: document.getElementById("qx-domain"),
    venue: document.getElementById("qx-venue"),
    sort: document.getElementById("qx-sort"),
    list: document.getElementById("qx-list"),
    count: document.getElementById("qx-count"),
    empty: document.getElementById("qx-empty"),
    clear: document.getElementById("qx-clear"),
    view: document.getElementById("qx-view"),
  };
  const state = {
    sort: "discussed",
    domain: "all",
    venue: "all",
    search: "",
    id: null,
    asOf: null, // minutes since the question opened; set by click, keys or a scored-date stop
    preview: null, // the date under the pointer, shown while hovering the chart
    mode: "counted",
    stopShown: undefined,
  };
  let chart = null;

  function readUrl() {
    const p = new URLSearchParams(location.search);
    if (SORTS.includes(p.get("sort"))) state.sort = p.get("sort");
    if (DATA.domains.some((d) => d.key === p.get("domain"))) state.domain = p.get("domain");
    if (DATA.venues.some((v) => v.key === p.get("venue"))) state.venue = p.get("venue");
    if (BY_ID.has(p.get("q"))) state.id = p.get("q");
  }

  function writeUrl() {
    const p = new URLSearchParams(location.search);
    const put = (key, value, fallback) => (value && value !== fallback ? p.set(key, value) : p.delete(key));
    put("q", state.id, null);
    put("domain", state.domain, "all");
    put("venue", state.venue, "all");
    put("sort", state.sort, "discussed");
    const qs = p.toString();
    history.replaceState(history.state, "", `${location.pathname}${qs ? `?${qs}` : ""}${location.hash}`);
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
    if (state.search) {
      q._hay ??= [q.title, q.dlabel, ...q.markets.map((m) => `${m.label} ${m.question || ""}`)].join(" ").toLowerCase();
      return state.search.split(/\s+/).every((word) => q._hay.includes(word));
    }
    return true;
  }

  const visible = () => QUESTIONS.filter(matches).sort(SORTERS[state.sort]);
  const mostDiscussed = (list) => [...list].sort(SORTERS.discussed)[0] || null;

  function stripSVG(q) {
    const W = 112, H = 16, pad = 5, y = 8;
    const x = (p) => (pad + p * (W - 2 * pad)).toFixed(1);
    const base = `<line x1="${pad}" x2="${W - pad}" y1="${y}" y2="${y}" stroke="${C.rule}" stroke-width="2" stroke-linecap="round"/><line x1="${x(0.5)}" x2="${x(0.5)}" y1="3" y2="13" stroke="${C.ruleStrong}"/>`;
    if (!paired(q)) return `<svg class="qr-strip" viewBox="0 0 ${W} ${H}" aria-hidden="true">${base}</svg>`;
    const hollow = !q.n;
    return `<svg class="qr-strip" viewBox="0 0 ${W} ${H}" aria-hidden="true">${base}
      <line x1="${x(q.mo)}" x2="${x(q.to)}" y1="${y}" y2="${y}" stroke="${C.ruleStrong}" stroke-width="2"/>
      <circle cx="${x(q.mo)}" cy="${y}" r="4" fill="${C.market}" stroke="${C.paper}"/>
      <circle cx="${x(q.to)}" cy="${y}" r="${hollow ? 3.25 : 4}" fill="${hollow ? C.paper : C.tc}" stroke="${hollow ? C.tc : C.paper}" stroke-width="${hollow ? 1.5 : 1}"/></svg>`;
  }

  function rowLabel(q) {
    const odds = paired(q)
      ? ` A week before it became clear, markets gave ${pct(q.mo)} to what happened and the tweet consensus ${pct(q.to)}; ${peoplesPosts(q.n ?? 0)}.`
      : "";
    return `${q.title}. Resolved ${q.outcome}.${odds}`;
  }

  function renderList() {
    const list = visible();
    const total = QUESTIONS.length;
    els.count.textContent =
      list.length === total ? `${total} ${total === 1 ? "question" : "questions"}` : `${list.length} of ${total} questions`;
    els.empty.hidden = list.length > 0;
    const selected = list.some((q) => String(q.id) === state.id) ? state.id : list[0] && String(list[0].id);
    els.list.innerHTML = list
      .map((q) => {
        const on = String(q.id) === state.id;
        return `<li class="qr" role="option" data-id="${esc(q.id)}" aria-selected="${on}" tabindex="${String(q.id) === selected ? 0 : -1}" aria-label="${esc(rowLabel(q))}">
          <span class="qr-text"><span class="qr-title" title="${esc(q.title)}">${esc(q.title)}</span><span class="qr-meta">Resolved ${q.outcome} · ${fmtMonth.format(at(q, q.resolved))}</span></span>
          ${stripSVG(q)}
          <span class="qr-n">${q.n ?? "—"}</span>
        </li>`;
      })
      .join("");
  }

  function revealRow() {
    const row = els.list.querySelector('[aria-selected="true"]');
    if (!row) return;
    const top = row.offsetTop, bottom = top + row.offsetHeight;
    if (top < els.list.scrollTop || bottom > els.list.scrollTop + els.list.clientHeight) {
      els.list.scrollTop = top - els.list.clientHeight / 3;
    }
  }

  function select(id, { focus = false } = {}) {
    if (!BY_ID.has(id)) return;
    const changed = id !== state.id;
    state.id = id;
    if (changed) {
      state.asOf = null;
      state.preview = null;
      state.mode = "counted";
    }
    els.list.querySelectorAll(".qr").forEach((row) => {
      const on = row.dataset.id === id;
      row.setAttribute("aria-selected", on);
      row.tabIndex = on ? 0 : -1;
    });
    if (focus) els.list.querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
    revealRow();
    writeUrl();
    if (changed) {
      renderView();
      const top = els.view.getBoundingClientRect().top;
      if (top < 0) window.scrollBy({ top: top - 16 });
    }
  }

  // ------------------------------------------------------------ question view: values at a date

  const current = () => BY_ID.get(state.id) || null;
  const shownM = () => state.preview ?? state.asOf;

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

  // Published values on a scored date; between dates, each venue's price then and the last
  // scored tweet consensus.
  function valuesAt(q, minute) {
    const here = stopOn(q, minute);
    const last = here || stopBefore(q, minute);
    const prices = q.markets.map((m) => ({ m, p: here ? here.vp[m.platform] ?? null : venueAt(m, minute) }));
    const priced = prices.filter((v) => v.m.exact && v.p != null);
    const market = here ? here.pm : priced.length ? priced.reduce((a, v) => a + v.p, 0) / priced.length : null;
    return { here, last, prices, priced, market, tc: last ? last.pt : null, n: last ? last.n : null };
  }

  // ------------------------------------------------------------ question view: render

  function resolutionHTML(q) {
    const links = q.markets.map((m) =>
      m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.label)}</a>` : esc(m.label),
    );
    const n = q.stops.length;
    const scored = n
      ? `${n} ${n === 1 ? "date" : "dates"}, ${shortDate(q, q.stops[0].m)} to ${shortDate(q, q.stops[n - 1].m)}`
      : "Not scored";
    const sc = DATA.scorer || {};
    let note = "";
    if (sc.model) {
      const before = sc.released_ms != null && sc.released_ms > at(q, q.resolved).getTime();
      note = `Posts were scored by the AI model <code>${esc(sc.model)}</code>${sc.released ? `, released ${esc(sc.released)}` : ""}${
        sc.released_ms == null ? "." : before ? ", after this question resolved. It may have seen the outcome in training." : ", before this question resolved."
      }`;
    }
    return `<section class="qv-res" aria-label="How it resolved">
      ${q.condition ? `<p class="qv-rule"><strong>Resolves YES if</strong> ${esc(q.condition)}</p>` : ""}
      <dl>
        <div><dt>Resolved</dt><dd>${q.outcome}, ${longDate(q, q.resolved)}</dd></div>
        <div><dt>Outcome became clear</dt><dd>${longDate(q, q.clear)}</dd></div>
        <div><dt>Markets</dt><dd>${listAnd(links)}</dd></div>
        <div><dt>Scored</dt><dd>${scored}</dd></div>
      </dl>
      ${note ? `<p class="qv-note">${note}</p>` : ""}
    </section>`;
  }

  function stopStrip(q, s) {
    const W = 140, H = 14, pad = 5, y = 7;
    const x = (p) => (pad + p * (W - 2 * pad)).toFixed(1);
    const mo = onOutcome(q, s.pm), to = onOutcome(q, s.pt);
    let marks = "";
    if (mo != null && to != null) marks += `<line x1="${x(mo)}" x2="${x(to)}" y1="${y}" y2="${y}" stroke="${C.ruleStrong}" stroke-width="2"/>`;
    if (mo != null) marks += `<circle cx="${x(mo)}" cy="${y}" r="4" fill="${C.market}" stroke="${C.paper}"/>`;
    if (to != null) {
      const hollow = !s.n;
      marks += `<circle cx="${x(to)}" cy="${y}" r="${hollow ? 3.25 : 4}" fill="${hollow ? C.paper : C.tc}" stroke="${hollow ? C.tc : C.paper}" stroke-width="${hollow ? 1.5 : 1}"/>`;
    }
    return `<svg class="qs-strip" viewBox="0 0 ${W} ${H}" aria-hidden="true"><line x1="${pad}" x2="${W - pad}" y1="${y}" y2="${y}" stroke="${C.rule}" stroke-width="2" stroke-linecap="round"/><line x1="${x(0.5)}" x2="${x(0.5)}" y1="2" y2="12" stroke="${C.ruleStrong}"/>${marks}</svg>`;
  }

  function stopsHTML(q) {
    if (!q.stops.length) return "";
    const buttons = q.stops
      .map((s) => {
        const priced = q.markets.filter((m) => m.exact && s.vp[m.platform] != null);
        const who = priced.length === 1 ? priced[0].label : "Markets";
        const market = s.pm == null ? "No recent market price" : `${who} ${pct(onOutcome(q, s.pm))}`;
        return `<button type="button" data-m="${s.m}" aria-pressed="false">
          <span class="qs-date">${shortDate(q, s.m)}</span>
          <span class="qs-label">${esc(s.label)}</span>
          ${stopStrip(q, s)}
          <span class="qs-vals"><span>${market}</span><span class="is-tc">Tweet consensus ${pct(onOutcome(q, s.pt))}</span></span>
        </button>`;
      })
      .join("");
    return `<section class="qv-stops" aria-labelledby="qv-stops-title">
      <h3 id="qv-stops-title">Chance each gave to what actually happened</h3>
      <p class="qv-sub">It resolved ${q.outcome}, so these are chances of ${q.outcome}, on each date the tweet consensus was scored.</p>
      <div class="qv-stop-row">${buttons}</div>
    </section>`;
  }

  function rulesCell(m) {
    const name = esc(m.label);
    const own = m.question ? `<p>${name} asks: “${esc(m.question)}”</p>` : "";
    const why = m.reason ? `<p>${esc(m.reason)}</p>` : "";
    const settled = m.agrees ? "" : `<p>${name} settled ${esc(m.outcome)}.</p>`;
    if (m.reversed) {
      return `<details><summary>Same rules, asked the other way round</summary>${own}<p>Its price is flipped to match this question.</p>${why}${settled}</details>`;
    }
    const label = m.rules === "same" ? "Same rules" : "Similar rules";
    return why || settled ? `<details><summary>${label}</summary>${own}${why}${settled}</details>` : label;
  }

  function venuesHTML(q) {
    const rows = q.markets
      .map(
        (m, i) => `<tr data-venue="${i}">
        <td><span class="qv-venue">${glyph(m.platform)}${m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.label)}</a>` : esc(m.label)}</span></td>
        <td>${rulesCell(m)}</td>
        <td class="num" data-price></td>
        <td class="num" data-error></td>
        <td class="num">${esc(m.volume) || "—"}</td>
      </tr>`,
      )
      .join("");
    return `<table class="qv-table qv-venues">
      <thead><tr><th scope="col">Venue</th><th scope="col">Rules</th><th scope="col" class="num">Price</th><th scope="col" class="num">Error</th><th scope="col" class="num">Volume</th></tr></thead>
      <tbody>${rows}
        <tr class="is-tc"><td><span class="qv-venue">${tcGlyph()}Tweet consensus</span></td><td class="qv-plain">Pooled from posts</td><td class="num" data-tc-price></td><td class="num" data-tc-error></td><td class="num qv-plain" data-tc-n></td></tr>
      </tbody>
    </table>`;
  }

  function renderView() {
    const q = current();
    if (chart) chart.dispose();
    chart = null;
    if (!q) {
      els.view.innerHTML = '<p class="qv-empty-note">Pick a question from the list.</p>';
      return;
    }
    if (state.asOf == null) {
      const headline = q.stops.find((s) => s.headline) || q.stops[q.stops.length - 1];
      state.asOf = headline ? headline.m : q.end;
    }
    state.stopShown = undefined;
    els.view.innerHTML = `
      <h2 id="qv-title" tabindex="-1">${esc(q.title)}</h2>
      <p class="qv-meta">${esc(q.dlabel)} · ${listAnd(q.markets.map((m) => esc(m.label)))}</p>
      ${resolutionHTML(q)}
      <p class="qv-sentence" id="qv-sentence"></p>
      <div class="qv-chart" id="qv-chart" tabindex="0" role="slider" aria-label="Date the chart shows" aria-valuemin="0" aria-valuemax="${q.end}">
        <div class="qv-main" id="qv-main"></div>
        <div class="qv-lane" id="qv-lane"></div>
        <div class="qv-tip" id="qv-tip" hidden></div>
      </div>
      ${stopsHTML(q)}
      <section class="qv-section" aria-labelledby="qv-venues-title">
        <div class="qv-section-head"><h3 id="qv-venues-title"></h3></div>
        ${venuesHTML(q)}
      </section>
      <section class="qv-section" aria-labelledby="qv-posts-title">
        <div class="qv-section-head">
          <h3 id="qv-posts-title"></h3>
          <div class="qv-seg" role="group" aria-label="Which posts to list">
            <button type="button" data-mode="counted" aria-pressed="true">Counted</button><button type="button" data-mode="all" aria-pressed="false">All</button>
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

  function layoutLabels(items, top, bottom, gap) {
    const sorted = items.map((it) => ({ ...it, y: clamp(it.yRaw, top, bottom) })).sort((a, b) => a.yRaw - b.yRaw);
    for (let i = 1; i < sorted.length; i++) sorted[i].y = Math.max(sorted[i].y, sorted[i - 1].y + gap);
    if (sorted.length && sorted[sorted.length - 1].y > bottom) {
      sorted[sorted.length - 1].y = bottom;
      for (let i = sorted.length - 2; i >= 0; i--) sorted[i].y = Math.min(sorted[i].y, sorted[i + 1].y - gap);
    }
    return sorted;
  }

  function drawChart(q) {
    const chartEl = document.getElementById("qv-chart");
    const mainHost = document.getElementById("qv-main");
    const laneHost = document.getElementById("qv-lane");
    const tip = document.getElementById("qv-tip");
    const width = Math.max(320, Math.floor(chartEl.getBoundingClientRect().width));
    const M = { left: 76, right: 28 };
    const H = { main: 268, mainTop: 26, mainBottom: 10, lane: 112, laneTop: 8, laneBottom: 30 };
    const domain = [at(q, 0), at(q, q.end)];
    const style = { fontFamily: FONT, fontSize: "12px", color: C.ink3, overflow: "visible", background: "transparent" };
    const tcPoints = q.stops.filter((s) => s.pt != null).map((s) => ({ t: at(q, s.m), p: s.pt }));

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
        ...q.markets.map((m) =>
          Plot.line(stepPoints(q, m.s), { x: "t", y: "p", curve: "step-after", stroke: venueTone(m.platform), strokeWidth: 1.25 }),
        ),
        Plot.line(tcPoints, { x: "t", y: "p", curve: "step-after", stroke: C.tc, strokeWidth: 2.25 }),
        Plot.dot(tcPoints, { x: "t", y: "p", r: 2.75, fill: C.tc, stroke: C.paper, strokeWidth: 1 }),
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
      x: { type: "utc", domain, tickSize: 4, ticks: Math.max(3, Math.floor(width / 140)), label: null },
      y: { domain: [-1.2, 1.2], axis: null },
      marks: [
        Plot.ruleY([0], { stroke: C.rule }),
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

    const ov = d3.select(main).append("g").attr("class", "qv-ov");
    const future = ov.append("rect").attr("class", "qv-future").attr("y", frame.top - 2).attr("height", frame.bottom - frame.top + 4);
    const cross = ov.append("line").attr("class", "qv-cross").attr("y1", frame.top - 4).attr("y2", frame.bottom);
    const dateText = ov.append("text").attr("class", "qv-date").attr("y", frame.top - 10);
    const resolution = ov.append("g").attr("transform", `translate(${toX(q.resolved)},${ys.apply(q.y)})`);
    resolution.append("path").attr("d", d3.symbol(d3.symbolDiamond, 90)()).attr("fill", C.ink).attr("stroke", C.paper).attr("stroke-width", 1.5);
    resolution
      .append("text")
      .attr("class", "qv-label")
      .attr("text-anchor", "end")
      .attr("x", -10)
      .attr("y", q.y ? 16 : -10)
      .text(`Resolved ${q.outcome}`);
    const marksG = ov.append("g");
    const labelsG = ov.append("g");

    const lov = d3.select(lane).append("g").attr("class", "qv-ov");
    const laneFuture = lov.append("rect").attr("class", "qv-future").attr("y", laneFrame.top).attr("height", laneFrame.bottom - laneFrame.top);
    const laneCross = lov.append("line").attr("class", "qv-cross").attr("y1", laneFrame.top).attr("y2", laneFrame.bottom);
    const dotsG = d3.select(lane).append("g").attr("class", "qv-lane-dots");

    function overlay(minute) {
      const x = toX(minute);
      future.attr("x", x).attr("width", Math.max(0, frame.right - x));
      laneFuture.attr("x", x).attr("width", Math.max(0, frame.right - x));
      cross.attr("x1", x).attr("x2", x);
      laneCross.attr("x1", x).attr("x2", x);
      dateText
        .attr("x", x)
        .attr("text-anchor", x > frame.right - 60 ? "end" : x < frame.left + 60 ? "start" : "middle")
        .text(shortDate(q, minute));
      const v = valuesAt(q, minute);
      const points = v.prices
        .filter((it) => it.p != null)
        .map((it) => ({ key: it.m.platform, label: `${it.m.label} ${pct(it.p)}`, p: it.p, shape: SHAPES[it.m.platform], fill: venueTone(it.m.platform), tc: false }));
      if (v.tc != null) points.push({ key: "tc", label: `Tweet consensus ${pct(v.tc)}`, p: v.tc, shape: d3.symbolCircle, fill: C.tc, tc: true });
      marksG
        .selectAll("path")
        .data(points, (d) => d.key)
        .join("path")
        .attr("d", (d) => d3.symbol(d.shape, d.tc ? 64 : 52)())
        .attr("fill", (d) => d.fill)
        .attr("stroke", C.paper)
        .attr("stroke-width", 1.5)
        .attr("transform", (d) => `translate(${x},${ys.apply(d.p)})`);
      const flip = x > frame.right - 170;
      const placed = layoutLabels(points.map((d) => ({ ...d, yRaw: ys.apply(d.p) })), frame.top + 6, frame.bottom - 4, 15);
      labelsG
        .selectAll("text")
        .data(placed, (d) => d.key)
        .join("text")
        .attr("class", (d) => (d.tc ? "qv-label is-tc" : "qv-label"))
        .attr("text-anchor", flip ? "end" : "start")
        .attr("x", flip ? x - 10 : x + 10)
        .attr("y", (d) => d.y + 4)
        .text((d) => d.label);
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
        .attr("stroke", C.tc)
        .attr("stroke-opacity", (row) => (row[2] != null ? 0.9 : 0.55))
        .attr("stroke-width", 1);
      dotsG.datum(stop);
    }

    // Snap to a scored date when the pointer is within a few pixels of it.
    function pointerM(event) {
      const [px] = d3.pointer(event, main);
      const near = q.stops.find((s) => Math.abs(toX(s.m) - px) <= 5);
      return near ? near.m : toM(px);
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
        row[2] != null ? `${lean} · weight ${share(row[2])}` : `Not counted: ${esc(row[3]).toLowerCase()}`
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

    let width0 = width;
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
    sentence(q, minute, v);
    venues(q, v);
    const stops = document.querySelectorAll(".qv-stops button");
    stops.forEach((b) => {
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
  function setPreview(minute) {
    state.preview = minute;
    schedule();
  }
  function pin(minute) {
    state.asOf = minute;
    state.preview = null;
    schedule();
  }

  function sentence(q, minute, v) {
    const el = document.getElementById("qv-sentence");
    const strong = (p, cls = "") => `<strong${cls ? ` class="${cls}"` : ""}>${pct(p)}</strong>`;
    const who = v.here
      ? q.markets.filter((m) => m.exact && v.here.vp[m.platform] != null)
      : v.priced.map((it) => it.m);
    const market =
      v.market == null
        ? "no market had a recent price"
        : `${who.length === 1 ? esc(who[0].label) : "markets"} put ${strong(v.market)} on YES`;
    let tc;
    if (v.tc == null) tc = "the tweet consensus had not been scored yet";
    else tc = `the tweet consensus put ${strong(v.tc, "is-tc")}${v.here ? "" : ` (scored ${shortDate(q, v.last.m)})`}`;
    const people = v.n == null ? "" : `; ${peoplesPosts(v.n)}`;
    el.innerHTML = `As of ${longDate(q, minute)}, ${market} and ${tc}${people}. It resolved ${q.outcome}.`;
  }

  function venues(q, v) {
    document.getElementById("qv-venues-title").textContent = `Markets as of ${shortDate(q, shownM())}`;
    const rows = document.querySelectorAll(".qv-venues tr[data-venue]");
    rows.forEach((tr) => {
      const it = v.prices[Number(tr.dataset.venue)];
      tr.querySelector("[data-price]").textContent = it.p == null ? "No recent price" : pct(it.p);
      tr.querySelector("[data-error]").textContent = it.p == null ? "—" : errorText(q, it.p);
    });
    const tcRow = document.querySelector(".qv-venues tr.is-tc");
    tcRow.querySelector("[data-tc-price]").textContent = v.tc == null ? "Not scored yet" : pct(v.tc);
    tcRow.querySelector("[data-tc-error]").textContent = v.tc == null ? "—" : errorText(q, v.tc);
    const n = v.n;
    tcRow.querySelector("[data-tc-n]").textContent =
      n == null ? "" : n === 0 ? "No posts counted" : `${n === 1 ? "1 person's" : `${n} people's`} posts`;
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
        ? `<p class="qv-empty-note">The tweet consensus was first scored on ${longDate(q, q.stops[0].m)}.</p>`
        : '<p class="qv-empty-note">This question has no scored dates.</p>';
      chart.lane(null, []);
      return;
    }
    const counted = stop.rows.filter((row) => row[2] != null);
    title.textContent = `Posts as of ${shortDate(q, stop.m)}`;
    seg[0].parentNode.hidden = !stop.rows.length;
    seg.forEach((b) => {
      b.disabled = false;
      b.setAttribute("aria-pressed", b.dataset.mode === state.mode);
      b.textContent = b.dataset.mode === "counted" ? `Counted (${counted.length})` : `All (${stop.rows.length})`;
    });
    const rows = state.mode === "counted" ? counted : stop.rows;
    chart.lane(stop, rows);
    const withheld = stop.withheld
      ? `<p class="qv-empty-note">${stop.withheld} scored ${stop.withheld === 1 ? "post is" : "posts are"} no longer public and not listed.</p>`
      : "";
    if (!stop.rows.length) {
      host.innerHTML = `<p class="qv-empty-note">The archive search found no posts on this question before ${longDate(q, stop.m)}.</p>${withheld}`;
      return;
    }
    if (!rows.length) {
      host.innerHTML = `<p class="qv-empty-note">No posts counted as of ${longDate(q, stop.m)}. <button type="button" class="qv-more" data-mode="all">Show all ${stop.rows.length}</button></p>${withheld}`;
      return;
    }
    const sorted = [...rows].sort((a, b) => (b[2] ?? -1) - (a[2] ?? -1) || (q.posts[b[0]].m ?? 0) - (q.posts[a[0]].m ?? 0));
    const top = Math.max(...counted.map((row) => row[2]), 0);
    host.innerHTML = `<table class="qv-table qv-posts">
      <thead><tr><th scope="col">Date</th><th scope="col">Account</th><th scope="col">Leans</th><th scope="col">Weight</th><th scope="col">Post</th></tr></thead>
      <tbody>${sorted.map((row) => postRow(q, stop, row, top)).join("")}</tbody>
    </table>${withheld}`;
  }

  // Weight bars are scaled to the largest share in the list; the number gives the share.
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
        `Scored date: ${longDate(q, stop.m)}`,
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
        <span class="pt-actions">${long ? '<button type="button" class="qv-more" data-expand aria-expanded="false">Show all</button>' : ""}<a href="${esc(DATA.issues)}?${issue}" target="_blank" rel="noopener">Report a scoring error</a></span>
      </td>
    </tr>`;
  }

  // ------------------------------------------------------------ events

  els.list.addEventListener("click", (event) => {
    const row = event.target.closest(".qr");
    if (row) select(row.dataset.id, { focus: true });
  });
  els.list.addEventListener("keydown", (event) => {
    const keys = ["ArrowDown", "ArrowUp", "Home", "End", "Enter", " "];
    if (!keys.includes(event.key)) return;
    const rows = [...els.list.querySelectorAll(".qr")];
    if (!rows.length) return;
    event.preventDefault();
    const at_ = rows.findIndex((r) => r === document.activeElement);
    if (event.key === "Enter" || event.key === " ") {
      if (at_ >= 0) select(rows[at_].dataset.id, { focus: true });
      return;
    }
    const from = at_ >= 0 ? at_ : rows.findIndex((r) => r.dataset.id === state.id);
    const next =
      event.key === "Home" ? 0 : event.key === "End" ? rows.length - 1 : clamp(from + (event.key === "ArrowDown" ? 1 : -1), 0, rows.length - 1);
    select(rows[next].dataset.id, { focus: true });
  });

  const onFilter = () => {
    renderList();
    revealRow();
    writeUrl();
  };
  els.search.addEventListener("input", () => {
    state.search = els.search.value.trim().toLowerCase();
    onFilter();
  });
  els.domain.addEventListener("change", () => {
    state.domain = els.domain.value;
    onFilter();
  });
  els.venue.addEventListener("change", () => {
    state.venue = els.venue.value;
    onFilter();
  });
  els.sort.addEventListener("change", () => {
    state.sort = els.sort.value;
    onFilter();
  });
  els.clear.addEventListener("click", () => {
    state.search = "";
    state.domain = state.venue = "all";
    els.search.value = "";
    els.domain.value = els.venue.value = "all";
    onFilter();
    els.search.focus();
  });

  els.view.addEventListener("click", (event) => {
    const stop = event.target.closest(".qv-stops button");
    if (stop) return pin(Number(stop.dataset.m));
    const mode = event.target.closest("[data-mode]");
    if (mode && !mode.disabled) {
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
  });
  els.view.addEventListener("pointerout", (event) => {
    if (event.target.closest?.("#qv-posts tr[data-post]") && !event.relatedTarget?.closest?.("#qv-posts tr[data-post]")) highlight(null);
  });
  els.view.addEventListener("keydown", (event) => {
    if (event.target.id !== "qv-chart") return;
    const q = current();
    if (!q) return;
    const m = state.asOf;
    let next;
    const step = (event.shiftKey ? 7 : 1) * DAY;
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      const crossed = [...q.stops].reverse().find((s) => s.m < m - 0.5 && s.m >= m - step);
      next = crossed ? crossed.m : m - step;
    } else if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      const crossed = q.stops.find((s) => s.m > m + 0.5 && s.m <= m + step);
      next = crossed ? crossed.m : m + step;
    } else if (event.key === "PageUp") {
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

  readUrl();
  els.sort.value = state.sort;
  els.domain.value = state.domain;
  els.venue.value = state.venue;
  if (!state.id) {
    const first = mostDiscussed(visible()) || mostDiscussed(QUESTIONS);
    state.id = first ? String(first.id) : null;
  }
  renderList();
  renderView();
  revealRow();
})();
