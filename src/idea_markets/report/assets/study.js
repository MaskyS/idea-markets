// Study page charts. Reads the pipeline's figures from #study-data and draws them with
// Observable Plot. Every number comes from the pipeline; this script only lays it out
// (the grey calibration bars are a reference drawn from each group's size).
(() => {
  const source = document.getElementById("study-data");
  if (!source || !window.Plot || !window.d3) return;
  let DATA;
  try {
    DATA = JSON.parse(source.textContent);
  } catch (err) {
    return;
  }
  const R = DATA.study_results || {};
  const S = DATA.summary || {};
  const syn = R.synthesis || {};

  const css = getComputedStyle(document.documentElement);
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  const INK = token("--market", "#18181B");
  const TC = token("--tc", "#0F5C54");
  const INK2 = token("--ink-2", "#3F3F46");
  const MUTED = token("--ink-3", "#566780");
  const RULE = token("--rule", "#E4E4E7");
  const GUIDE = token("--rule-strong", "#A1A1AA");
  const PAPER = token("--paper", "#FFFFFF");
  const TINT = token("--tc-tint", "#E6F0EE");

  const num = (x) => typeof x === "number" && Number.isFinite(x);
  const pct = (x) => `${Math.round(x * 100)}%`;
  const signedPct = (x) => {
    const v = Math.round(x * 100);
    return `${v < 0 ? "−" : ""}${Math.abs(v)}%`;
  };
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const style = { fontFamily: "var(--sans)", fontSize: "12px", color: MUTED, fontVariantNumeric: "tabular-nums" };
  // Wide enough for most question titles; Plot cuts longer ones with an ellipsis.
  const tipStyle = { lineHeight: 1.35, fontSize: 12, fontFamily: "var(--sans)", lineWidth: 36 };

  // Draw each chart at its host's width and redraw when the width changes.
  function mount(id, draw) {
    const host = document.getElementById(id);
    if (!host) return;
    let last = 0;
    let frame = 0;
    const render = () => {
      const width = Math.floor(host.clientWidth);
      if (!width || width === last) return;
      last = width;
      host.replaceChildren();
      try {
        draw(host, width);
      } catch (err) {
        host.replaceChildren();
        console.error(err);
      }
    };
    render();
    new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(render);
    }).observe(host);
  }

  // ------------------------------------------------------------ hero: one row per source

  const perQuestion = Array.isArray(syn.per_question) ? syn.per_question : [];
  const questionTip = {
    channels: {
      Question: "title",
      Topic: "domain_label",
      Outcome: (d) => (d.y ? "Resolved YES" : "Resolved NO"),
      Markets: (d) => pct(d.p_outcome_market),
      "Tweet consensus": (d) => pct(d.p_outcome_archive),
      "Posts from": (d) => (d.n_authors ? plural(d.n_authors, "person", "people") : "nobody"),
    },
    tip: {
      ...tipStyle,
      format: { x: false, y: false, r: false, fill: false, stroke: false, strokeWidth: false },
    },
  };

  function drawRows(host, width) {
    const phone = width < 600;
    const r = phone ? 2.4 : 3;
    const step = 2 * r + 0.8;
    const quiet = perQuestion.filter((d) => d.n_authors === 0);
    const quietAt = [...new Set(quiet.map((d) => d.p_outcome_archive))];
    // Questions with no posts all sit at one value; one labelled marker stands in for them.
    const collapse = quiet.length > 1 && quietAt.length === 1;
    const row = (label, key, avg, color, data, extra) => {
      const lab = document.createElement("p");
      lab.className = "so-rowlabel";
      const swatch = document.createElement("span");
      swatch.className = "so-swatch";
      swatch.style.background = color;
      lab.append(swatch, label);
      host.append(lab);
      const inner = width - 20;
      const bins = d3.rollup(data, (v) => v.length, (d) => Math.round((d[key] * inner) / step));
      const height = Math.max(96, (d3.max(bins.values()) || 1) * step + 64);
      host.append(Plot.plot({
        width, height, marginLeft: 10, marginRight: 10, marginTop: 30, marginBottom: 28, style,
        ariaLabel: `${label}: average ${pct(avg)} on what actually happened`,
        x: { domain: [0, 1], tickFormat: pct, ticks: phone ? 5 : 10, label: null },
        marks: [
          Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
          Plot.dot(data, Plot.dodgeY({ anchor: "middle", padding: 0.8 }, {
            x: key, r, fill: color, stroke: PAPER, strokeWidth: 0.8, ...questionTip,
          })),
          Plot.ruleX([avg], { stroke: color, strokeWidth: 2 }),
          Plot.text([avg], {
            x: (d) => d, frameAnchor: "top", dy: -18, dx: 6, textAnchor: "start",
            text: (d) => `average ${pct(d)}`, fill: color, fontWeight: 700,
          }),
          ...extra,
        ],
      }));
    };
    const all = `all ${plural(syn.n, "question", "questions")}`;
    row(`Prediction markets · ${all}`, "p_outcome_market", syn.mean_p_outcome.market, INK, perQuestion, []);
    const extra = [];
    let tweets = perQuestion;
    if (collapse) {
      tweets = perQuestion.filter((d) => d.n_authors !== 0);
      const at = quietAt[0];
      const text = phone
        ? `${quiet.length} with no posts, at ${pct(at)}`
        : `${plural(quiet.length, "question", "questions")} with no posts, all at ${pct(at)}`;
      extra.push(
        Plot.dot([at], { x: (d) => d, frameAnchor: "top", dy: -18, r: 4, fill: PAPER, stroke: TC, strokeWidth: 1.4 }),
        Plot.text([at], {
          x: (d) => d, frameAnchor: "top", dy: -18, dx: -10, textAnchor: "end", text: () => text,
          fill: TC, fontWeight: 600,
        }),
      );
    }
    row(`Tweet consensus · ${all}`, "p_outcome_archive", syn.mean_p_outcome.archive, TC, tweets, extra);
    const ends = document.createElement("div");
    ends.className = "so-ends";
    ends.innerHTML = "<span>← confidently wrong</span><span>coin flip</span><span>confidently right →</span>";
    host.append(ends);
  }

  // ------------------------------------------------------------ hero: question by question

  function drawScatter(host, fullWidth) {
    const width = Math.min(fullWidth, 760);
    const phone = width < 600;
    const q = syn.quadrants || {};
    const band = syn.archive_outcome_probability_range;
    const br = phone ? "\n" : " ";
    const corners = [
      { x: 0.98, y: 0.98, t: `Both leaned the${br}right way · ${q.both}`, anchor: "end", line: "top" },
      { x: 0.98, y: 0.02, t: `Only the${br}market · ${q.market_only}`, anchor: "end", line: "bottom" },
      { x: 0.02, y: 0.98, t: `Only the tweet${br}consensus · ${q.archive_only}`, anchor: "start", line: "top" },
      { x: 0.02, y: 0.02, t: `Neither leaned the${br}right way · ${q.neither}`, anchor: "start", line: "bottom" },
    ];
    const cornerMark = (anchor, line) => Plot.text(
      corners.filter((c) => c.anchor === anchor && c.line === line),
      { x: "x", y: "y", text: "t", textAnchor: anchor, lineAnchor: line, fontWeight: 700, fill: INK },
    );
    const marks = [
      Plot.ruleX([0.5], { stroke: GUIDE }),
      Plot.ruleY([0.5], { stroke: GUIDE }),
      Plot.line([[0, 0], [1, 1]], { stroke: GUIDE, strokeDasharray: "4,4" }),
      phone ? null : Plot.text([{}], {
        x: 0.2, y: 0.2, dx: -6, dy: -10, rotate: -36,
        text: () => "tweet consensus closer above this line", fill: MUTED,
      }),
      Plot.dot(perQuestion, {
        x: "p_outcome_market", y: "p_outcome_archive", r: (d) => Math.max(d.n_authors, 0.0001),
        fill: (d) => (d.n_authors > 0 ? GUIDE : PAPER), fillOpacity: 0.85, stroke: INK2, strokeWidth: 0.9,
        ...questionTip,
      }),
      cornerMark("end", "top"), cornerMark("end", "bottom"), cornerMark("start", "top"), cornerMark("start", "bottom"),
    ];
    if (band && num(band.min) && num(band.max)) {
      marks.unshift(
        Plot.rect([band], { x1: 0, x2: 1, y1: "min", y2: "max", fill: TINT, fillOpacity: 0.7 }),
        Plot.text([band], {
          x: phone ? 0.02 : 0.25, y: "max", dy: -8, textAnchor: phone ? "start" : "middle",
          text: (b) => `${phone ? "Tweet consensus range" : "The tweet consensus stayed in this band"} (${pct(b.min)}–${pct(b.max)})`,
          fill: TC, fontWeight: 600,
        }),
      );
    }
    host.append(Plot.plot({
      width, height: Math.round(width * (phone ? 0.95 : 0.74)),
      marginLeft: 44, marginBottom: 44, marginTop: 30, marginRight: 14, style,
      ariaLabel: "Each question: chance the market gave to what happened against the tweet consensus's chance",
      x: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "Market →", labelAnchor: "right", labelOffset: 36 },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "↑ Tweet consensus", labelAnchor: "top", labelOffset: 40 },
      r: { type: "sqrt", domain: [0, 10], range: [2.2, phone ? 8 : 11] },
      marks,
    }));
  }

  // ------------------------------------------------------------ compared with always 50%

  function drawSkill(host, fullWidth) {
    const skill = R.skill || {};
    const rows = [["market", "Prediction markets", INK], ["archive", "Tweet consensus", TC]]
      .map(([key, name, color]) => ({ key, name, color, ...(skill[key] || {}) }))
      .filter((d) => num(d.value));
    if (!rows.length) return;
    const width = Math.min(fullWidth, 760);
    const phone = width < 600;
    const lows = rows.map((d) => (num(d.lo) ? d.lo : d.value));
    const left = Math.min(-0.25, Math.floor((d3.min(lows) - 0.05) * 4) / 4);
    const ticks = d3.range(left, 1.0001, 0.25);
    const ranged = rows.filter((d) => num(d.lo) && num(d.hi));
    host.append(Plot.plot({
      width, height: 56 + rows.length * 48 + 44,
      marginLeft: phone ? 124 : 140, marginRight: 24, marginTop: 40, marginBottom: 44, style,
      ariaLabel: rows.map((d) => `${d.name}: ${signedPct(d.value)} less error than always guessing 50%`).join("; "),
      color: { type: "identity" },
      x: { domain: [left, 1], ticks, tickFormat: signedPct, label: "Less error than always guessing 50% →", labelAnchor: "right", labelOffset: 36 },
      y: { domain: rows.map((d) => d.name), axis: null, padding: 0.3 },
      marks: [
        Plot.ruleX([1], { stroke: RULE }),
        Plot.ruleX([0], { stroke: GUIDE }),
        Plot.text([0], {
          x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "middle", fill: MUTED,
          text: () => (phone ? "no better than 50%" : "no better than always guessing 50%"),
        }),
        Plot.text([1], { x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "end", fill: MUTED, text: () => "perfect" }),
        Plot.ruleY(ranged, { y: "name", x1: "lo", x2: "hi", stroke: "color", strokeWidth: 2 }),
        Plot.tickX(ranged, { x: "lo", y: "name", stroke: "color", strokeWidth: 2, insetTop: 9, insetBottom: 9 }),
        Plot.tickX(ranged, { x: "hi", y: "name", stroke: "color", strokeWidth: 2, insetTop: 9, insetBottom: 9 }),
        Plot.dot(rows, { x: "value", y: "name", r: 6, fill: "color", stroke: PAPER, strokeWidth: 1.5 }),
        Plot.text(rows, { x: "value", y: "name", dy: -16, text: (d) => signedPct(d.value), fill: "color", fontWeight: 700 }),
        Plot.text(rows, {
          y: "name", frameAnchor: "left", dx: -16, textAnchor: "end", text: "name", fill: "color",
          fontWeight: 600, fontSize: phone ? 12 : 14,
        }),
      ],
    }));
  }

  // ------------------------------------------------------------ accuracy over time

  // Points in a market's life (shares of the time from opening to the outcome becoming
  // clear) and a fixed day count before that. The two kinds run on different clocks, so
  // only the first kind is joined by a line.
  const MOMENTS = {
    "25% life": "A quarter of the\nway through",
    "50% life": "Halfway",
    "75% life": "Three quarters of\nthe way through",
    "90% life": "90% of the\nway through",
    "T-7d": "A week before the\noutcome became clear",
  };
  const MOMENTS_SHORT = {
    "25% life": "25%", "50% life": "50%", "75% life": "75%", "90% life": "90%", "T-7d": "Week\nbefore",
  };
  const FIXED_DAYS = new Set(["T-7d"]);

  function drawTime(host, width) {
    const rows = (R.by_checkpoint || []).filter(
      (d) => d && num(d.market_mean_p_outcome) && num(d.archive_mean_p_outcome),
    );
    if (rows.length < 2) return;
    const phone = width < 600;
    const life = rows.filter((d) => !FIXED_DAYS.has(d.label));
    const fixed = rows.filter((d) => FIXED_DAYS.has(d.label));
    const pos = new Map(life.map((d, i) => [d.label, i]));
    const resume = life.length ? life.length - 1 + 0.9 : 0;
    fixed.forEach((d, j) => pos.set(d.label, resume + j));
    const at = (d) => pos.get(d.label);
    const xmax = d3.max(pos.values());
    const name = (d) => (phone ? MOMENTS_SHORT : MOMENTS)[d.label] || d.label;
    const details = (d) => [
      !FIXED_DAYS.has(d.label) && num(d.median_days_before) ? `median ${Math.round(d.median_days_before)} days before` : "",
      num(d.n) ? plural(d.n, "question", "questions") : "",
    ].filter(Boolean).join("\n");
    const series = [
      { key: "market_mean_p_outcome", name: "Prediction markets", color: INK },
      { key: "archive_mean_p_outcome", name: phone ? "Tweet\nconsensus" : "Tweet consensus", color: TC },
    ];
    const last = rows[rows.length - 1];
    const marks = [
      Plot.ruleY([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
      Plot.text([0.5], { y: (d) => d, frameAnchor: "left", dx: 4, dy: -8, textAnchor: "start", text: () => "coin flip", fill: MUTED }),
      life.length && fixed.length ? Plot.ruleX([life.length - 1 + 0.45], { stroke: RULE }) : null,
      Plot.text(rows, { x: at, frameAnchor: "bottom", dy: 16, lineAnchor: "top", lineHeight: 1.3, text: name, fill: INK2, fontWeight: 600 }),
      phone ? null : Plot.text(rows, { x: at, frameAnchor: "bottom", dy: 52, lineAnchor: "top", lineHeight: 1.3, text: details, fill: MUTED }),
    ];
    for (const [i, s] of series.entries()) {
      const o = series[1 - i].key;
      // The higher value is labelled above its dot and the lower below; markets win ties.
      const above = (d) => (i === 0 ? d[s.key] >= d[o] : d[s.key] > d[o]);
      const valueText = { x: at, y: s.key, text: (d) => pct(d[s.key]), fill: s.color, fontWeight: 700 };
      marks.push(
        Plot.line(life, { x: at, y: s.key, stroke: s.color, strokeWidth: 2 }),
        Plot.dot(rows, { x: at, y: s.key, r: 4, fill: s.color, stroke: PAPER, strokeWidth: 1 }),
        Plot.text(rows.filter(above), { ...valueText, dy: -14 }),
        Plot.text(rows.filter((d) => !above(d)), { ...valueText, dy: 16 }),
        Plot.text([last], {
          x: at, y: s.key, text: () => s.name, dx: 14, textAnchor: "start", fill: s.color, fontWeight: 600,
        }),
      );
    }
    host.append(Plot.plot({
      width, height: phone ? 300 : 380,
      marginLeft: 44, marginRight: phone ? 84 : 140, marginTop: 20, marginBottom: phone ? 56 : 100, style,
      ariaLabel: rows.map((d) => `${name(d).replace(/\n/g, " ")}: markets ${pct(d.market_mean_p_outcome)}, tweet consensus ${pct(d.archive_mean_p_outcome)}`).join("; "),
      x: { domain: [-0.45, xmax + 0.45], axis: null },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: null, grid: true },
      marks,
    }));
  }

  // ------------------------------------------------------------ calibration

  // 5th and 95th percentiles of the share of YES among n questions that each had chance p.
  function calibratedBand(n, p) {
    const pp = Math.min(Math.max(p, 1e-9), 1 - 1e-9);
    let mass = Math.pow(1 - pp, n);
    let cdf = 0;
    let lo = null;
    for (let k = 0; k <= n; k++) {
      if (k > 0) mass *= ((n - k + 1) / k) * (pp / (1 - pp));
      cdf += mass;
      if (lo === null && cdf >= 0.05) lo = k;
      if (cdf >= 0.95) return [lo / n, k / n];
    }
    return [lo === null ? 0 : lo / n, 1];
  }

  const calibration = R.calibration || {};
  const calBins = (key) => (calibration[key] || []).filter(
    (b) => b && num(b.n) && b.n > 0 && num(b.mean_forecast) && num(b.observed_rate),
  );
  const largestBin = d3.max(["market", "archive"].flatMap((k) => calBins(k).map((b) => b.n))) || 1;

  function drawCalibration(key, color) {
    return (host, fullWidth) => {
      const size = Math.min(fullWidth, 440);
      const m = { left: 44, right: 16, top: 30, bottom: 44 };
      const inner = size - m.left - m.right;
      const radius = d3.scaleSqrt().domain([0, largestBin]).range([0, 14]);
      const bins = calBins(key).map((b) => {
        const [lo, hi] = num(b.band_lo) && num(b.band_hi) ? [b.band_lo, b.band_hi] : calibratedBand(b.n, b.mean_forecast);
        const rad = Math.max(3, radius(b.n));
        return { ...b, band_lo: lo, band_hi: hi, rad, labelX: b.mean_forecast + (rad + 5) / inner };
      });
      host.append(Plot.plot({
        width: size, height: size, marginLeft: m.left, marginRight: m.right, marginTop: m.top, marginBottom: m.bottom, style,
        ariaLabel: bins.map((b) => `Given ${pct(b.mean_forecast)}: ${pct(b.observed_rate)} resolved YES (${plural(b.n, "question", "questions")})`).join("; "),
        x: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "Chance of YES given →", labelAnchor: "right", labelOffset: 36, grid: true },
        y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "↑ Share that resolved YES", labelAnchor: "top", labelOffset: 40, grid: true },
        r: { type: "identity" },
        marks: [
          Plot.line([[0, 0], [1, 1]], { stroke: GUIDE, strokeDasharray: "4,4" }),
          Plot.ruleX(bins, { x: "mean_forecast", y1: "band_lo", y2: "band_hi", stroke: RULE, strokeWidth: 10 }),
          Plot.dot(bins, {
            x: "mean_forecast", y: "observed_rate", r: "rad", fill: color, fillOpacity: 0.85, stroke: PAPER, strokeWidth: 1,
            channels: {
              Given: (d) => pct(d.mean_forecast), "Resolved YES": (d) => pct(d.observed_rate),
              Questions: "n", "Expected range": (d) => `${pct(d.band_lo)}–${pct(d.band_hi)}`,
            },
            tip: { ...tipStyle, format: { x: false, y: false, r: false } },
          }),
          Plot.text(bins, { x: "labelX", y: "observed_rate", text: (d) => String(d.n), textAnchor: "start", fill: INK2, fontWeight: 600 }),
        ],
      }));
    };
  }

  // ------------------------------------------------------------ topics and venues

  const VENUES = { polymarket: "Polymarket", kalshi: "Kalshi", manifold: "Manifold" };

  function drawGroups(host, width) {
    const measure = host.dataset.measure;
    const sign = Number(host.dataset.diffSign) || 0;
    const chance = measure === "chance";
    const value = (e, who) => (chance ? e[`${who}_mean_p_outcome`] : e[`${who}_brier`]);
    // How far the tweet consensus trails (negative) or leads (positive) markets.
    const lead = (d) => (chance ? d.a - d.m : d.m - d.a);
    const domainLabels = new Map((S.domains || []).map((d) => [d.key, d.label]));
    // Gaps are turned so that positive means the tweet consensus was closer.
    const interval = (e) => {
      if (!sign || !num(e.diff_lo) || !num(e.diff_hi)) return {};
      const [lo, hi] = [sign * e.diff_lo, sign * e.diff_hi].sort((a, b) => a - b);
      return { lo, hi, gap: num(e.diff) ? sign * e.diff : null };
    };
    const rowsOf = (block, kind, labelOf) => Object.entries(block || {})
      .map(([key, e]) => ({
        id: `${kind}:${key}`, kind, label: e.label || labelOf(key), n: e.n,
        m: value(e, "market"), a: value(e, "archive"), ...interval(e),
        href: `questions.html?${kind}=${encodeURIComponent(key)}`,
      }))
      .filter((d) => num(d.n) && d.n > 0 && num(d.m) && num(d.a))
      .sort((p, q) => lead(q) - lead(p));
    const domains = rowsOf(R.domains, "domain", (k) => domainLabels.get(k) || k);
    const venues = rowsOf(R.venues, "venue", (k) => VENUES[k] || k);
    if (!domains.length && !venues.length) return;

    const head = R.headline || {};
    const overall = chance
      ? { m: (syn.mean_p_outcome || {}).market, a: (syn.mean_p_outcome || {}).archive }
      : { m: head.market_brier, a: head.archive_brier };
    const lines = [];
    if (num(overall.m) && num(overall.a)) {
      lines.push({ id: "all", kind: "all", label: "All questions", n: head.n || syn.n, ...overall, ...interval(head), href: "questions.html" });
    }
    if (domains.length) lines.push({ id: "h:domain", header: true, label: "Topics" }, ...domains);
    if (venues.length) lines.push({ id: "h:venue", header: true, label: "Venues" }, ...venues);
    const rows = lines.filter((d) => !d.header);
    const small = (d) => d.n < 5;

    const phone = width < 640;
    const rowH = 30;
    const margin = { top: 76, bottom: 40 };
    const height = margin.top + lines.length * rowH + margin.bottom;
    const ys = lines.map((d) => d.id);
    const hasIntervals = !phone && sign && rows.some((d) => num(d.lo));
    const rightWidth = hasIntervals ? (phone ? 120 : 240) : 0;
    const leftWidth = width - rightWidth - (hasIntervals ? 24 : 0);
    const labelWidth = phone ? 124 : 210;
    // Both panels share one band scale so their rows line up.
    const y = { type: "band", domain: ys, axis: null, padding: 0 };
    // Error axes run from more error on the left to none on the right.
    const baseline = (R.skill || {}).baseline_brier;
    const worst = d3.max(rows, (d) => Math.max(d.m, d.a));
    const xDomain = chance
      ? [0, 1]
      : [Math.max(0.05, Math.ceil(Math.max(worst, num(baseline) ? baseline : 0) * 20) / 20 + 0.025), 0];
    const fmt = chance ? pct : (v) => v.toFixed(2);
    const higher = (d, who) => (who === "m" ? d.m >= d.a : d.a > d.m);
    // The first row names each source next to its value; the others show values only.
    const first = rows[0];
    const valueLabels = (who, color, source) => [
      Plot.text(rows.filter((d) => (chance ? higher(d, who) : !higher(d, who))), {
        x: who, y: "id", text: (d) => (d === first && !phone ? `${fmt(d[who])}  ${source}` : fmt(d[who])), dx: 9, textAnchor: "start",
        fill: (d) => (small(d) ? MUTED : color), fontWeight: 600,
      }),
      Plot.text(rows.filter((d) => (chance ? !higher(d, who) : higher(d, who))), {
        x: who, y: "id", text: (d) => (d === first && !phone ? `${source}  ${fmt(d[who])}` : fmt(d[who])), dx: -9, textAnchor: "end",
        fill: (d) => (small(d) ? MUTED : color), fontWeight: 600,
      }),
    ];
    const left = Plot.plot({
      width: leftWidth, height, marginLeft: labelWidth, marginRight: 32, marginTop: margin.top, marginBottom: margin.bottom, style,
      ariaLabel: `${chance ? "Average chance on what actually happened" : "Average error"} by topic and venue`,
      x: {
        domain: xDomain, ticks: chance ? [0, 0.25, 0.5, 0.75, 1] : phone ? 3 : 5, tickFormat: fmt, axis: "top", grid: true,
        label: chance ? "more chance on what happened →" : "less error →",
        labelAnchor: "right", labelOffset: 34,
      },
      y,
      color: { type: "identity" },
      marks: [
        chance ? Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }) : null,
        !chance && num(baseline) ? Plot.ruleX([baseline], { stroke: GUIDE, strokeDasharray: "3,3" }) : null,
        !chance && num(baseline) ? Plot.text([baseline], {
          x: (d) => d, frameAnchor: "bottom", dy: 20, text: () => `always guessing 50% (${fmt(baseline)})`, fill: MUTED,
        }) : null,
        Plot.ruleY(rows, { y: "id", x1: "m", x2: "a", stroke: RULE, strokeWidth: 2 }),
        Plot.dot(rows, { x: "m", y: "id", r: 5, fill: INK, fillOpacity: (d) => (small(d) ? 0.3 : 1), stroke: PAPER }),
        Plot.dot(rows, { x: "a", y: "id", r: 5, fill: TC, fillOpacity: (d) => (small(d) ? 0.3 : 1), stroke: PAPER }),
        ...valueLabels("m", INK, "Markets"),
        ...valueLabels("a", TC, "Tweet consensus"),
        ...[[(d) => d.kind === "all", 700], [(d) => d.kind !== "all", 400]].map(([pick, weight]) => Plot.text(rows.filter(pick), {
          y: "id", frameAnchor: "left", dx: -labelWidth, textAnchor: "start", text: "label", href: "href",
          fill: (d) => (small(d) ? MUTED : INK2), fontWeight: weight, fontSize: phone ? 12 : 14,
        })),
        Plot.text(rows, {
          y: "id", frameAnchor: "left", dx: -16, textAnchor: "end", text: (d) => String(d.n),
          fill: (d) => (small(d) ? MUTED : INK2),
        }),
        Plot.text(lines.filter((d) => d.header), {
          y: "id", frameAnchor: "left", dx: -labelWidth, dy: 4, textAnchor: "start", text: "label", fill: INK, fontWeight: 700,
        }),
        Plot.text(["Questions"], { frameAnchor: "top-left", dx: -16, dy: -16, textAnchor: "end", text: (d) => d, fill: MUTED }),
      ],
    });
    const wrap = document.createElement("div");
    wrap.append(left);
    host.append(wrap);
    if (!hasIntervals) return;

    const ranged = rows.filter((d) => num(d.lo) && num(d.hi));
    // Zero sits where the data needs it, with room on each side for the direction labels.
    const reach = d3.max(ranged, (d) => Math.max(Math.abs(d.lo), Math.abs(d.hi))) * 1.08;
    const xLo = Math.min(d3.min(ranged, (d) => d.lo) * 1.08, -reach * 0.6);
    const xHi = Math.max(d3.max(ranged, (d) => d.hi) * 1.08, reach * 0.6);
    const right = Plot.plot({
      width: rightWidth, height, marginLeft: 8, marginRight: 8, marginTop: margin.top, marginBottom: margin.bottom, style,
      ariaLabel: "95% interval for the difference between markets and the tweet consensus, by topic and venue",
      x: { domain: [xLo, xHi], axis: null },
      color: { type: "identity" },
      y,
      marks: [
        Plot.ruleX([0], { stroke: GUIDE }),
        Plot.ruleY(ranged, { y: "id", x1: "lo", x2: "hi", stroke: (d) => (small(d) ? GUIDE : INK2), strokeWidth: 2 }),
        Plot.tickX(ranged, { x: "lo", y: "id", stroke: (d) => (small(d) ? GUIDE : INK2), insetTop: 10, insetBottom: 10 }),
        Plot.tickX(ranged, { x: "hi", y: "id", stroke: (d) => (small(d) ? GUIDE : INK2), insetTop: 10, insetBottom: 10 }),
        Plot.dot(ranged.filter((d) => num(d.gap)), { x: "gap", y: "id", r: 3.5, fill: (d) => (small(d) ? GUIDE : INK2) }),
        Plot.text(["Gap, 95% interval"], { frameAnchor: "top-left", dy: -46, textAnchor: "start", text: (d) => d, fill: INK2, fontWeight: 600 }),
        Plot.text([0], { x: (d) => d, frameAnchor: "top", dy: -14, dx: -6, textAnchor: "end", lineAnchor: "bottom", text: () => "← markets\ncloser", fill: MUTED }),
        Plot.text([0], { x: (d) => d, frameAnchor: "top", dy: -14, dx: 6, textAnchor: "start", lineAnchor: "bottom", text: () => "tweet consensus\ncloser →", fill: MUTED }),
      ],
    });
    const side = document.createElement("div");
    side.append(right);
    host.append(side);
  }

  // ------------------------------------------------------------ mount

  if (syn.n && perQuestion.length && syn.mean_p_outcome) {
    mount("hero-rows", drawRows);
    mount("hero-scatter", drawScatter);
  }
  mount("study-skill", drawSkill);
  mount("study-time", drawTime);
  mount("study-cal-market", drawCalibration("market", INK));
  mount("study-cal-archive", drawCalibration("archive", TC));
  mount("study-groups", drawGroups);
})();
