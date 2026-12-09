// Study page charts. Reads the pipeline's figures from #study-data and draws them with
// Observable Plot. Every number comes from the pipeline; this script only lays it out.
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
  const VENUE = {
    polymarket: { color: token("--venue-1", "#1D4ED8"), symbol: "circle" },
    kalshi: { color: token("--venue-2", "#15803D"), symbol: "triangle" },
    manifold: { color: token("--venue-3", "#6D28D9"), symbol: "square" },
  };

  const num = (x) => typeof x === "number" && Number.isFinite(x);
  const pct = (x) => `${Math.round(x * 100)}%`;
  const points = (x) => {
    const v = Math.round(x * 100);
    return `${v < 0 ? "−" : ""}${Math.abs(v)}`;
  };
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const people = (n) => (n ? `${plural(n, "person's", "people's")} posts counted` : "no post counted");
  const questionHref = (d) => `questions.html?q=${encodeURIComponent(d.id)}`;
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

  // ------------------------------------------------------------ hero: through each market's life

  // A scored date runs on one of two clocks: a share of the market's life ("25% life") or a
  // fixed number of days before the outcome became clear ("T-7d"). Both sit on one axis of
  // days before: shares of life at their median, fixed days where they are.
  const LIFE_RE = /^(\d+(?:\.\d+)?)% life$/;
  const DAYS_RE = /^T-(\d+(?:\.\d+)?)d$/;
  const clockOf = (d) => {
    if (d.clock === "life" || d.clock === "days") return d.clock;
    if (LIFE_RE.test(d.label)) return "life";
    if (DAYS_RE.test(d.label)) return "days";
    return null;
  };
  const shareOf = (d) => (num(d.life_share) ? d.life_share : Number((LIFE_RE.exec(d.label) || [])[1]) / 100);
  const daysOf = (d) => (num(d.days) ? d.days : Number((DAYS_RE.exec(d.label) || [])[1]));
  const daysName = (days) => {
    const weeks = days / 7;
    if (weeks === 1) return "A week before the outcome became clear";
    if (Number.isInteger(weeks)) return `${weeks} weeks before the outcome became clear`;
    return `${plural(days, "day", "days")} before the outcome became clear`;
  };
  const SOURCES = [
    { key: "market", name: "Prediction markets", short: "Markets", color: INK },
    { key: "archive", name: "Tweet consensus", short: "Tweet\nconsensus", color: TC },
  ];
  const mean = (d, k) => d[`${k}_mean_p_outcome`];
  const lo = (d, k) => d[`${k}_mean_p_outcome_lo`];
  const hi = (d, k) => d[`${k}_mean_p_outcome_hi`];

  function drawLife(host, width) {
    const rows = (R.by_checkpoint || []).filter(
      (d) => d && num(d.market_mean_p_outcome) && num(d.archive_mean_p_outcome),
    );
    const life = rows
      .filter((d) => clockOf(d) === "life" && num(d.median_days_before) && num(shareOf(d)))
      .map((d) => ({ ...d, x: d.median_days_before, share: shareOf(d) }))
      .sort((a, b) => a.share - b.share);
    const fixed = rows
      .filter((d) => clockOf(d) === "days" && num(daysOf(d)))
      .map((d) => ({ ...d, x: daysOf(d) }))
      .sort((a, b) => b.x - a.x);
    if (!life.length || life.length + fixed.length < 2) return;
    const phone = width < 640;
    const all = [...life, ...fixed];
    const xmax = Math.ceil((d3.max(all, (d) => d.x) * 1.08) / 5) * 5;
    const name = (d) => (clockOf(d) === "life"
      ? `${Math.round(d.share * 100)}% of each market's life`
      : daysName(d.x));
    const lifeName = (d, i) => (i === 0 && !phone ? `${Math.round(d.share * 100)}% of each market's life` : `${Math.round(d.share * 100)}%`);
    // Fixed-day points beyond the week before are labelled in their tips only.
    const labelled = fixed.length <= 2 ? fixed : fixed.filter((d) => d.x === 7);
    const week = fixed.filter((d) => d.x === 7);
    const end = fixed.length ? fixed[fixed.length - 1] : life[life.length - 1];
    const above = (d, k) => (k === "market" ? mean(d, "market") >= mean(d, "archive") : mean(d, "archive") > mean(d, "market"));
    const range = (d, k) => (num(lo(d, k)) && num(hi(d, k)) ? ` (95% interval ${pct(lo(d, k))}–${pct(hi(d, k))})` : "");
    const tip = (d) => [
      name(d),
      ...SOURCES.map((s) => `${s.name} ${pct(mean(d, s.key))}${range(d, s.key)}`),
      [num(d.n) ? plural(d.n, "question", "questions") : "", clockOf(d) === "life" ? `median ${Math.round(d.median_days_before)} days before` : ""]
        .filter(Boolean).join(" · "),
    ].join("\n");

    const marks = [
      Plot.ruleY([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
      Plot.text([0.5], { x: xmax, y: (d) => d, dy: -8, textAnchor: "start", text: () => "coin flip", fill: MUTED }),
      Plot.ruleX([0], { stroke: GUIDE }),
      phone ? null : Plot.text([0], {
        x: (d) => d, frameAnchor: "top", dy: -8, lineAnchor: "bottom", lineHeight: 1.25,
        text: () => "Outcome\nbecame clear", fill: INK2, fontWeight: 600,
      }),
      Plot.text(life, { x: "x", frameAnchor: "top", dy: -24, lineAnchor: "bottom", text: lifeName, fill: INK2, fontWeight: 600 }),
      Plot.text(life, { x: "x", frameAnchor: "top", dy: -8, lineAnchor: "bottom", text: (d) => (phone ? String(d.n) : plural(d.n, "question", "questions")), fill: MUTED }),
    ];
    for (const s of SOURCES) {
      const banded = life.filter((d) => num(lo(d, s.key)) && num(hi(d, s.key)));
      if (banded.length >= 2) {
        marks.push(Plot.areaY(banded, { x: "x", y1: (d) => lo(d, s.key), y2: (d) => hi(d, s.key), fill: s.color, fillOpacity: 0.1 }));
      }
    }
    for (const s of SOURCES) {
      const y = (d) => mean(d, s.key);
      const ranged = fixed.filter((d) => num(lo(d, s.key)) && num(hi(d, s.key)));
      marks.push(
        Plot.line(life, { x: "x", y, stroke: s.color, strokeWidth: 2.25 }),
        Plot.dot(life, { x: "x", y, r: 4.5, fill: s.color, stroke: PAPER, strokeWidth: 1.5 }),
        fixed.length > 1 ? Plot.line(fixed, { x: "x", y, stroke: s.color, strokeWidth: 1.5, strokeDasharray: "2,3" }) : null,
        Plot.ruleX(ranged, { x: "x", y1: (d) => lo(d, s.key), y2: (d) => hi(d, s.key), stroke: s.color, strokeOpacity: 0.35, strokeWidth: 1.5 }),
        Plot.dot(fixed, { x: "x", y, r: 7.5, stroke: s.color, strokeWidth: 2, fill: "none" }),
      );
      const text = { x: "x", y, text: (d) => pct(y(d)), fill: s.color, fontWeight: 700, fontSize: 14 };
      marks.push(
        Plot.text(life.filter((d) => above(d, s.key)), { ...text, dy: -16 }),
        Plot.text(life.filter((d) => !above(d, s.key)), { ...text, dy: 18 }),
        Plot.text(labelled, { ...text, dx: 13, textAnchor: "start" }),
        Plot.text([end], {
          x: 0, y, dx: 10, textAnchor: "start", text: () => (phone ? s.short : s.name), fill: s.color, fontWeight: 600, fontSize: 14,
        }),
      );
    }
    if (hasBands(life)) {
      marks.push(Plot.text([life[0]], {
        x: "x", y: (d) => mean(d, "market"), dx: -12, textAnchor: "end", text: () => (phone ? "" : "95% interval"), fill: MUTED,
      }));
    }
    marks.push(
      Plot.ruleX(week, { x: "x", y1: 0, y2: (d) => Math.min(mean(d, "market"), mean(d, "archive")) - 0.04, stroke: GUIDE, strokeDasharray: "2,3" }),
      Plot.text(week, {
        x: "x", frameAnchor: "bottom", dy: -6, dx: -8, textAnchor: "end", lineAnchor: "bottom", lineHeight: 1.3,
        text: (d) => (phone ? "A week before" : `A week before the outcome became clear\n${plural(d.n, "question", "questions")} · compared in detail below`),
        fill: INK2,
      }),
      Plot.tip(all, Plot.pointerX({ x: "x", y: (d) => Math.max(mean(d, "market"), mean(d, "archive")), title: tip, ...tipStyle, lineWidth: 44 })),
    );
    host.append(Plot.plot({
      width, height: phone ? 320 : 420,
      marginLeft: 40, marginRight: phone ? 96 : 150, marginTop: 52, marginBottom: 46, style,
      ariaLabel: all.map((d) => `${name(d)}: markets ${pct(mean(d, "market"))}, tweet consensus ${pct(mean(d, "archive"))}`).join("; "),
      x: {
        domain: [xmax, 0], ticks: d3.ticks(0, xmax, phone ? 4 : 8), tickFormat: (d) => String(d),
        label: "Median days before the outcome became clear", labelAnchor: "center", labelOffset: 38, labelArrow: "none",
      },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: null, grid: true },
      marks,
    }));
  }
  function hasBands(rows) {
    return rows.length >= 2 && rows.every((d) => num(lo(d, "market")) && num(hi(d, "market")));
  }

  // ------------------------------------------------------------ every question, at a glance

  const SERIES = new Map((Array.isArray(R.series) ? R.series : []).map((s) => [String(s.id), s]));
  const SCALE = 1000;

  // One question's chance of YES over its market's life: the market average (ink steps), the
  // tweet consensus from its first scored date (teal steps), the posts that counted (ticks
  // under the line), the week-before date (grey rule) and what happened (diamond and label).
  function spark(s, width, height, key) {
    const at = (v) => v / SCALE;
    // A null price is a gap: no venue had a fresh quote. The last price holds until the gap
    // starts, and the line breaks there.
    const market = [];
    for (const [x, p] of s.market || []) {
      const y = p == null ? NaN : p / SCALE;
      const prev = market[market.length - 1];
      if (!num(y) && prev && num(prev.y)) market.push({ x: at(x), y: prev.y });
      market.push({ x: at(x), y });
    }
    const tc = (s.tc || []).filter((d) => d[1] != null).map(([x, p, n]) => ({ x: at(x), y: p / SCALE, n }));
    const tcLine = tc.length ? [...tc, { x: 1, y: tc[tc.length - 1].y }] : [];
    const out = s.y === 1 ? 1 : 0;
    const posts = (s.posts || []).map(at);
    const tick = [-0.07, -0.22];
    const marks = [
      Plot.ruleY([out], { stroke: RULE }),
      Plot.ruleY([0.5], { stroke: RULE, strokeDasharray: "2,2" }),
      num(s.week) ? Plot.ruleX([at(s.week)], { y1: 0, y2: 1, stroke: GUIDE, strokeOpacity: 0.6 }) : null,
      Plot.line(market, { x: "x", y: "y", stroke: INK, strokeWidth: key ? 1.75 : 1.4, curve: "step-after" }),
      Plot.line(tcLine, { x: "x", y: "y", stroke: TC, strokeWidth: key ? 2.75 : 2.2, curve: "step-after" }),
      Plot.ruleX(posts, { x: (d) => d, y1: tick[0], y2: tick[1], stroke: TC, strokeWidth: 1 }),
      Plot.dot([out], { x: 1, y: (d) => d, symbol: "diamond", r: key ? 6 : 4.5, fill: INK, stroke: PAPER, strokeWidth: 1 }),
      // In the key, the outcome label joins the line-end labels below.
      key ? null : Plot.text([out], {
        x: 1, y: (d) => d, dx: 7, textAnchor: "start", text: () => (s.y === 1 ? "YES" : "NO"), fill: INK, fontWeight: 700, fontSize: 12,
      }),
    ];
    const margin = key ? { top: 24, right: 118, bottom: 40, left: 40 } : { top: 6, right: 34, bottom: 2, left: 1 };
    if (key) {
      // Line-end labels on the right, moved apart so they clear each other and the outcome.
      const unit = (height - margin.top - margin.bottom) / 1.24;
      const gap = 16 / unit;
      const ends = [
        { y: out, text: `Resolved ${s.y === 1 ? "YES" : "NO"}`, fill: INK, fixed: true },
        { y: [...market].reverse().find((d) => num(d.y))?.y, text: "market average", fill: INK },
        { y: tcLine.length ? tcLine[tcLine.length - 1].y : null, text: "tweet consensus", fill: TC },
      ].filter((d) => num(d.y));
      const toward = out === 1 ? -1 : 1;
      const placed = [];
      for (const label of ends.sort((a, b) => (b.fixed ? 1 : 0) - (a.fixed ? 1 : 0) || toward * (a.y - b.y))) {
        let y = label.y;
        while (placed.some((p) => Math.abs(p - y) < gap)) y += toward * gap / 2;
        placed.push(y);
        label.at = y;
      }
      const first = posts.length ? d3.min(posts) : null;
      marks.push(
        Plot.text(ends, { x: 1, y: "at", dx: 10, textAnchor: "start", text: "text", fill: "fill", fontWeight: (d) => (d.fixed ? 700 : 600) }),
        first != null ? Plot.text([first], { x: (d) => d, y: tick[1], dy: 4, lineAnchor: "top", textAnchor: first > 0.7 ? "end" : "start", text: () => "posts that counted", fill: TC }) : null,
        num(s.week) ? Plot.text([at(s.week)], { x: (d) => d, y: 1, dy: -6, lineAnchor: "bottom", textAnchor: "middle", text: () => "a week before", fill: MUTED }) : null,
        Plot.text([0], { x: (d) => d, y: tick[1], dy: 22, lineAnchor: "top", textAnchor: "start", text: () => (width < 420 ? "opens" : "market opens"), fill: MUTED }),
        Plot.text([1], { x: (d) => d, y: tick[1], dy: 22, lineAnchor: "top", textAnchor: "end", text: () => (width < 420 ? "outcome clear" : "outcome became clear"), fill: MUTED }),
        Plot.text([1, 0.5, 0], { x: 0, y: (d) => d, dx: -6, textAnchor: "end", text: pct, fill: MUTED }),
      );
    }
    return Plot.plot({
      width, height, style,
      marginLeft: margin.left, marginRight: margin.right, marginTop: margin.top, marginBottom: margin.bottom,
      x: { domain: [0, 1], axis: null },
      y: { domain: [-0.24, 1], axis: null },
      marks,
    });
  }

  function drawTiles() {
    const grid = document.getElementById("study-grid");
    if (!grid || !SERIES.size) return;
    const hosts = [...grid.querySelectorAll(".so-spark[data-q]")];
    let last = 0;
    let frame = 0;
    const render = () => {
      const width = hosts.length ? Math.floor(hosts[0].clientWidth) : 0;
      if (!width || width === last) return;
      last = width;
      for (const host of hosts) {
        const s = SERIES.get(host.dataset.q);
        host.replaceChildren();
        if (!s) continue;
        try {
          host.append(spark(s, Math.floor(host.clientWidth) || width, host.clientHeight || 62, false));
        } catch (err) {
          console.error(err);
        }
      }
    };
    render();
    new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(render);
    }).observe(grid);
  }

  function drawKey(host, width) {
    const s = SERIES.get(host.dataset.q);
    if (!s) return;
    host.append(spark(s, Math.min(width, 520), 190, true));
  }

  // ------------------------------------------------------------ a week before: one row per source

  const perQuestion = Array.isArray(syn.per_question) ? syn.per_question : [];
  const questionTip = {
    channels: {
      Question: "title",
      Topic: "domain_label",
      Outcome: (d) => (d.y ? "Resolved YES" : "Resolved NO"),
      "Markets gave what happened": (d) => pct(d.p_outcome_market),
      "Tweet consensus gave it": (d) => pct(d.p_outcome_archive),
      Posts: (d) => people(d.n_authors),
    },
    tip: {
      ...tipStyle,
      format: { x: false, y: false, r: false, fill: false, stroke: false, strokeWidth: false },
    },
  };

  function rowLabel(host, text, color) {
    const lab = document.createElement("p");
    lab.className = "so-rowlabel";
    const swatch = document.createElement("span");
    swatch.className = "so-swatch";
    swatch.style.background = color;
    lab.append(swatch, text);
    host.append(lab);
  }

  function drawRows(host, width) {
    const phone = width < 600;
    const x = { domain: [0, 1], tickFormat: pct, ticks: phone ? 5 : 10, label: null };
    const inner = width - 20;
    const stackHeight = (rows, key, step) => d3.max(d3.rollup(rows, (v) => v.length, (d) => Math.round((d[key] * inner) / step)).values()) || 1;
    const average = (avg, color) => [
      Plot.ruleX([avg], { stroke: color, strokeWidth: 2 }),
      Plot.text([avg], {
        x: (d) => d, frameAnchor: "top", dy: -18, dx: 6, textAnchor: "start",
        text: (d) => `average ${pct(d)}`, fill: color, fontWeight: 700,
      }),
    ];
    const dots = (color, hollow) => ({
      fill: hollow ? PAPER : color, stroke: hollow ? color : PAPER, strokeWidth: hollow ? 1.1 : 0.8,
      href: questionHref, ...questionTip,
    });

    // Markets: every question, stacked where they crowd.
    rowLabel(host, "Prediction markets", INK);
    const rM = phone ? 2.4 : 3;
    const stepM = 2 * rM + 0.8;
    host.append(Plot.plot({
      width, height: Math.max(96, stackHeight(perQuestion, "p_outcome_market", stepM) * stepM + 64),
      marginLeft: 10, marginRight: 10, marginTop: 30, marginBottom: 28, style,
      ariaLabel: `Prediction markets: average ${pct(syn.mean_p_outcome.market)} on what actually happened`,
      x,
      marks: [
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
        Plot.dot(perQuestion, Plot.dodgeY({ anchor: "middle", padding: 0.8 }, { x: "p_outcome_market", r: rM, ...dots(INK, false) })),
        ...average(syn.mean_p_outcome.market, INK),
      ],
    }));

    // Tweet consensus: questions where posts counted stack up from a baseline; the ones where
    // none did all sit at 50%, so they form a compact block under it.
    rowLabel(host, "Tweet consensus", TC);
    const rT = phone ? 2.2 : 2.6;
    const stepT = 2 * rT + 0.8;
    const counted = perQuestion.filter((d) => d.n_authors > 0);
    const quiet = perQuestion.filter((d) => !(d.n_authors > 0));
    host.append(Plot.plot({
      width, height: stackHeight(counted, "p_outcome_archive", stepT) * stepT + 40,
      marginLeft: 10, marginRight: 10, marginTop: 30, marginBottom: 4, style,
      ariaLabel: `Tweet consensus: average ${pct(syn.mean_p_outcome.archive)} on what actually happened`,
      x: { ...x, axis: null },
      marks: [
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
        Plot.dot(counted, Plot.dodgeY({ anchor: "bottom", padding: 0.8 }, { x: "p_outcome_archive", r: rT, ...dots(TC, false) })),
        ...average(syn.mean_p_outcome.archive, TC),
      ],
    }));
    const cols = Math.max(1, Math.ceil(Math.sqrt(quiet.length * 2.5)));
    const rowsN = Math.max(1, Math.ceil(quiet.length / cols));
    const px = (n) => n / inner;
    const block = quiet.map((d, i) => ({
      ...d, bx: 0.5 + px(((i % cols) - (cols - 1) / 2) * stepT), by: Math.floor(i / cols),
    }));
    const edge = 0.5 + px((cols / 2) * stepT + 5);
    const top = -0.5;
    const bottom = rowsN - 0.5;
    host.append(Plot.plot({
      width, height: rowsN * stepT + 10 + 28,
      marginLeft: 10, marginRight: 10, marginTop: 6, marginBottom: 28, style,
      ariaLabel: `${plural(quiet.length, "question", "questions")} where no post counted, all at 50%`,
      x,
      y: { domain: [bottom, top], axis: null },
      marks: [
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
        quiet.length ? Plot.dot(block, { x: "bx", y: "by", r: rT, ...dots(TC, true) }) : null,
        quiet.length ? Plot.line([[edge - px(4), top], [edge, top], [edge, bottom], [edge - px(4), bottom]], { stroke: TC, strokeWidth: 1 }) : null,
        quiet.length ? Plot.text([(top + bottom) / 2], {
          x: edge, y: (d) => d, dx: 6, textAnchor: "start",
          text: () => `${plural(quiet.length, "question", "questions")} where no post counted,${phone ? "\n" : " "}all at 50%`,
          fill: TC, fontWeight: 600,
        }) : null,
      ],
    }));
    const ends = document.createElement("div");
    ends.className = "so-ends";
    ends.innerHTML = "<span>← confidently wrong</span><span>coin flip</span><span>confidently right →</span>";
    host.append(ends);
  }

  // ------------------------------------------------------------ a week before: question by question

  function drawScatter(host, fullWidth) {
    const width = Math.min(fullWidth, 760);
    const phone = width < 600;
    const q = syn.quadrants || {};
    const band = syn.archive_outcome_probability_range;
    const br = phone ? "\n" : " ";
    const radius = d3.scaleSqrt().domain([0, 10]).range([2.2, phone ? 8 : 11]).clamp(false);
    const rOf = (d) => radius(Math.max(d.n_authors || 0, 0));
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
    const biggest = perQuestion.reduce((a, d) => (!a || (d.n_authors || 0) > (a.n_authors || 0) ? d : a), null);
    const leftmostQuiet = perQuestion.filter((d) => !(d.n_authors > 0)).sort((a, b) => a.p_outcome_market - b.p_outcome_market)[0];
    const marks = [
      Plot.ruleX([0.5], { stroke: GUIDE }),
      Plot.ruleY([0.5], { stroke: GUIDE }),
      Plot.line([[0, 0], [1, 1]], { stroke: GUIDE, strokeDasharray: "4,4" }),
      phone ? null : Plot.text([{}], {
        x: 0.2, y: 0.2, dx: -6, dy: -10, rotate: -36,
        text: () => "tweet consensus closer above this line", fill: MUTED,
      }),
      // Rings: the comparison date falls after the release of the model that read the posts.
      Plot.dot(perQuestion.filter((d) => d.after_release), {
        x: "p_outcome_market", y: "p_outcome_archive", r: (d) => rOf(d) + 3.2, fill: "none", stroke: INK, strokeWidth: 1.2,
      }),
      Plot.dot(perQuestion, {
        x: "p_outcome_market", y: "p_outcome_archive", r: rOf,
        fill: (d) => (d.n_authors > 0 ? GUIDE : PAPER), fillOpacity: 0.85, stroke: INK2, strokeWidth: 0.9,
        href: questionHref, ...questionTip,
      }),
      cornerMark("end", "top"), cornerMark("end", "bottom"), cornerMark("start", "top"), cornerMark("start", "bottom"),
    ];
    if (!phone && biggest && biggest.n_authors > 0) {
      marks.push(Plot.text([biggest], {
        x: "p_outcome_market", y: "p_outcome_archive", dy: -(rOf(biggest) + 5), textAnchor: "end", lineAnchor: "bottom",
        text: (d) => people(d.n_authors), fill: INK2,
      }));
    }
    if (!phone && leftmostQuiet) {
      marks.push(Plot.text([leftmostQuiet], {
        x: "p_outcome_market", y: "p_outcome_archive", dy: -12, dx: -10, textAnchor: "start", lineAnchor: "bottom",
        text: () => "hollow: no post counted", fill: INK2,
      }));
    }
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
      r: { type: "identity" },
      marks,
    }));
  }

  // ------------------------------------------------------------ topics and venues

  function drawGroups(host, width) {
    const intervals = host.dataset.intervals === "1";
    const rowsOf = (block, kind) => Object.entries(block || {})
      .map(([key, e]) => ({
        id: `${kind}:${key}`, key, kind, label: e.label || key, n: e.n,
        m: e.market_mean_p_outcome, a: e.archive_mean_p_outcome,
        gap: e.archive_minus_market_p_outcome, lo: e.archive_minus_market_p_outcome_lo, hi: e.archive_minus_market_p_outcome_hi,
        href: `questions.html?${kind}=${encodeURIComponent(key)}`,
      }))
      .filter((d) => num(d.n) && d.n > 0 && num(d.m) && num(d.a))
      .sort((p, q) => q.n - p.n || d3.ascending(p.label, q.label));
    const domains = rowsOf(R.domains, "domain");
    const venues = rowsOf(R.venues, "venue");
    if (!domains.length && !venues.length) return;

    const head = R.headline || {};
    const lines = [];
    const overallM = num(head.market_mean_p_outcome) ? head.market_mean_p_outcome : (syn.mean_p_outcome || {}).market;
    const overallA = num(head.archive_mean_p_outcome) ? head.archive_mean_p_outcome : (syn.mean_p_outcome || {}).archive;
    if (num(overallM) && num(overallA)) {
      lines.push({
        id: "all", kind: "all", label: "All questions", n: head.n || syn.n, m: overallM, a: overallA,
        gap: head.archive_minus_market_p_outcome, lo: head.archive_minus_market_p_outcome_lo, hi: head.archive_minus_market_p_outcome_hi,
        href: "questions.html",
      });
    }
    if (domains.length) lines.push({ id: "h:domain", header: true, label: "Topics" }, ...domains);
    if (venues.length) lines.push({ id: "h:venue", header: true, label: "Venues" }, ...venues);
    const rows = lines.filter((d) => !d.header);
    const small = (d) => d.n < 5;

    const phone = width < 640;
    const rowH = 30;
    const margin = { top: 72, bottom: 24 };
    const height = margin.top + lines.length * rowH + margin.bottom;
    const ranged = rows.filter((d) => num(d.lo) && num(d.hi));
    const hasIntervals = !phone && intervals && ranged.length > 0;
    const rightWidth = hasIntervals ? 240 : 0;
    const leftWidth = width - rightWidth - (hasIntervals ? 24 : 0);
    const labelWidth = phone ? 124 : 210;
    // Both panels share one band scale so their rows line up.
    const y = { type: "band", domain: lines.map((d) => d.id), axis: null, padding: 0 };
    const first = rows[0];
    const valueLabels = (who, color, source) => {
      const ahead = (d) => (who === "m" ? d.m >= d.a : d.a > d.m);
      return [
        Plot.text(rows.filter(ahead), {
          x: who, y: "id", text: (d) => (d === first && !phone ? `${pct(d[who])}  ${source}` : pct(d[who])), dx: 9, textAnchor: "start",
          fill: (d) => (small(d) ? MUTED : color), fontWeight: 600,
        }),
        Plot.text(rows.filter((d) => !ahead(d)), {
          x: who, y: "id", text: (d) => (d === first && !phone ? `${source}  ${pct(d[who])}` : pct(d[who])), dx: -9, textAnchor: "end",
          fill: (d) => (small(d) ? MUTED : color), fontWeight: 600,
        }),
      ];
    };
    const venueRows = rows.filter((d) => d.kind === "venue" && VENUE[d.key]);
    const left = Plot.plot({
      width: leftWidth, height, marginLeft: labelWidth, marginRight: 32, marginTop: margin.top, marginBottom: margin.bottom, style,
      ariaLabel: rows.map((d) => `${d.label}: markets ${pct(d.m)}, tweet consensus ${pct(d.a)}`).join("; "),
      x: {
        domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, axis: "top", grid: true,
        label: "chance given to what actually happened →", labelAnchor: "right", labelOffset: 34, labelArrow: "none",
      },
      y,
      color: { type: "identity" },
      marks: [
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
        Plot.ruleY(rows, { y: "id", x1: "m", x2: "a", stroke: RULE, strokeWidth: 2 }),
        Plot.dot(rows, { x: "m", y: "id", r: 5, fill: INK, fillOpacity: (d) => (small(d) ? 0.3 : 1), stroke: PAPER }),
        Plot.dot(rows, { x: "a", y: "id", r: 5, fill: TC, fillOpacity: (d) => (small(d) ? 0.3 : 1), stroke: PAPER }),
        ...valueLabels("m", INK, "Markets"),
        ...valueLabels("a", TC, "Tweet consensus"),
        ...[[(d) => d.kind === "all", 700], [(d) => d.kind === "domain", 400]].map(([pick, weight]) => Plot.text(rows.filter(pick), {
          y: "id", frameAnchor: "left", dx: -labelWidth, textAnchor: "start", text: "label", href: "href",
          fill: (d) => (small(d) ? MUTED : INK2), fontWeight: weight, fontSize: phone ? 12 : 14,
        })),
        // Venue names take the venue's colour, after its shape.
        Plot.dot(venueRows, {
          y: "id", frameAnchor: "left", dx: -labelWidth + 5, r: 4.5, symbol: (d) => VENUE[d.key].symbol, fill: (d) => VENUE[d.key].color,
        }),
        Plot.text(venueRows, {
          y: "id", frameAnchor: "left", dx: -labelWidth + 16, textAnchor: "start", text: "label", href: "href",
          fill: (d) => VENUE[d.key].color, fontWeight: 600, fontSize: phone ? 12 : 14,
        }),
        Plot.text(rows.filter((d) => d.kind === "venue" && !VENUE[d.key]), {
          y: "id", frameAnchor: "left", dx: -labelWidth, textAnchor: "start", text: "label", href: "href", fill: INK2, fontSize: phone ? 12 : 14,
        }),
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

    // The gap in average chance, tweet consensus minus markets: right of zero, the tweet
    // consensus put more on what happened.
    const reach = d3.max(ranged, (d) => Math.max(Math.abs(d.lo), Math.abs(d.hi))) * 1.08;
    const xLo = Math.min(d3.min(ranged, (d) => d.lo) * 1.08, -reach * 0.35);
    const xHi = Math.max(d3.max(ranged, (d) => d.hi) * 1.08, reach * 0.35);
    const shade = (d) => (small(d) ? GUIDE : INK2);
    const gapTip = (d) => `${d.label}\nTweet consensus minus markets: ${points(d.gap)} points\n95% interval ${points(d.lo)} to ${points(d.hi)} points`;
    const right = Plot.plot({
      width: rightWidth, height, marginLeft: 8, marginRight: 8, marginTop: margin.top, marginBottom: margin.bottom, style,
      ariaLabel: "Difference in average chance on what happened, tweet consensus minus markets, with 95% intervals, by topic and venue",
      x: { domain: [xLo, xHi], axis: null },
      color: { type: "identity" },
      y,
      marks: [
        Plot.ruleX([0], { stroke: GUIDE }),
        Plot.ruleY(ranged, { y: "id", x1: "lo", x2: "hi", stroke: shade, strokeWidth: 2 }),
        Plot.tickX(ranged, { x: "lo", y: "id", stroke: shade, insetTop: 10, insetBottom: 10 }),
        Plot.tickX(ranged, { x: "hi", y: "id", stroke: shade, insetTop: 10, insetBottom: 10 }),
        Plot.dot(ranged.filter((d) => num(d.gap)), { x: "gap", y: "id", r: 3.5, fill: shade, title: gapTip, tip: { ...tipStyle } }),
        Plot.text(["Difference, with 95% interval"], { frameAnchor: "top-left", dy: -44, textAnchor: "start", lineAnchor: "bottom", text: (d) => d, fill: INK2, fontWeight: 600 }),
        Plot.text(["← markets\ncloser"], { frameAnchor: "top-left", dy: -10, textAnchor: "start", lineAnchor: "bottom", text: (d) => d, fill: MUTED }),
        Plot.text(["tweet consensus\ncloser →"], { frameAnchor: "top-right", dy: -10, textAnchor: "end", lineAnchor: "bottom", text: (d) => d, fill: MUTED }),
      ],
    });
    const side = document.createElement("div");
    side.append(right);
    host.append(side);
  }

  // ------------------------------------------------------------ mount

  mount("study-life", drawLife);
  mount("study-key", drawKey);
  drawTiles();
  if (syn.n && perQuestion.length && syn.mean_p_outcome) {
    mount("hero-rows", drawRows);
    mount("hero-scatter", drawScatter);
  }
  mount("study-groups", drawGroups);
})();
