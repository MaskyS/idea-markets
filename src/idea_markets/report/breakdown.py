"""Self-contained headline accuracy comparison for the Explorer appendix."""

BREAKDOWN_HTML = """
<section class="accuracy" id="accuracy-breakdown" aria-labelledby="accuracy-heading">
  <h2 id="accuracy-heading">Accuracy by domain and platform</h2>
  <p class="lead">Compare mean Brier error at each question’s headline checkpoint. Lower is better.
    A 50% forecast scores 0.250 for either outcome.</p>
  <div class="accuracy-views" role="group" aria-label="Group headline scores">
    <button type="button" data-accuracy-view="domain" aria-pressed="true">By domain</button>
    <button type="button" data-accuracy-view="platform" aria-pressed="false">By platform</button>
    <button type="button" data-accuracy-view="sample" aria-pressed="false">Study groups</button>
  </div>
  <p class="accuracy-scope" id="accuracy-scope" aria-live="polite"></p>
  <figure class="accuracy-figure" aria-label="Mean Brier error for markets and the archive">
    <figcaption class="accuracy-legend">
      <span><i class="accuracy-mark market"></i>Market</span>
      <span><i class="accuracy-mark archive"></i>Archive</span>
      <span><i class="accuracy-prior"></i>50% prior</span>
    </figcaption>
    <div id="accuracy-plot"></div>
  </figure>
  <details class="accuracy-details">
    <summary>Exact scores and question counts</summary>
    <div class="accuracy-scroll" tabindex="0" role="region" aria-label="Detailed accuracy table">
      <table class="tufte" id="table-breakdown" data-testid="table-breakdown">
        <caption>Headline scores. Wins count questions with a Brier advantage greater than 0.005.</caption>
        <thead><tr><th scope="col">Group</th><th scope="col">Questions</th>
          <th scope="col">With posts</th><th scope="col">Prior only</th>
          <th scope="col">Market error</th><th scope="col">Archive error</th>
          <th scope="col">Market wins</th><th scope="col">Archive wins</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </details>
</section>
"""

BREAKDOWN_CSS = """
.accuracy {
  --accuracy-market: var(--ink, #212421);
  --accuracy-archive: var(--twitter, #0f5c54);
  --accuracy-grid: var(--rule, #ddd7cb);
  container-type: inline-size;
  min-width: 0;
}
.accuracy-views { display: flex; flex-wrap: wrap; gap: .35rem; margin: 1rem 0 .7rem; }
.accuracy-views button {
  appearance: none; font: inherit; font-size: .82rem; font-weight: 600; color: var(--ink-2);
  padding: .42rem .68rem; line-height: 1.2; border: 1px solid var(--rule-strong);
  border-radius: .25rem; background: transparent; cursor: pointer;
}
.accuracy-views button[aria-pressed="true"] { color: var(--paper); background: var(--ink); border-color: var(--ink); }
.accuracy-scope, .accuracy-details caption { font-size: .8rem; line-height: 1.5; color: var(--ink-2); }
.accuracy-scope { margin: 0 0 .72rem; }
.accuracy-figure { margin: 0; }
.accuracy-legend { display: flex; flex-wrap: wrap; gap: .4rem 1.15rem; align-items: center; font-size: .79rem; font-weight: 600; }
.accuracy-legend span { display: inline-flex; align-items: center; gap: .4rem; }
.accuracy-mark { display: inline-block; width: .56rem; height: .56rem; background: var(--accuracy-market); border-radius: 50%; }
.accuracy-mark.archive { border-radius: 0; background: var(--accuracy-archive); transform: rotate(45deg) scale(.9); }
.accuracy-prior { height: 13px; border-left: 2px dashed var(--ink-3); }
.accuracy-row { display: grid; grid-template-columns: minmax(7.5rem, 38%) minmax(0, 1fr);
  align-items: center; column-gap: .55rem; border-bottom: 1px solid var(--accuracy-grid); }
.accuracy-row strong { display: block; font-size: .88rem; line-height: 1.22; color: var(--ink); }
.accuracy-row small { display: block; margin-top: .25rem; font-size: .73rem; line-height: 1.4; color: var(--ink-2); }
.accuracy-label { padding: .4rem 0; }
.accuracy-svg { display: block; overflow: visible; width: 100%; height: 53px; }
.accuracy-svg text { font: 10.5px var(--mono, monospace); font-variant-numeric: tabular-nums; }
.accuracy-axis { padding-top: .42rem; border-bottom-color: var(--rule-strong); }
.accuracy-axis .accuracy-svg { height: 23px; }
.accuracy-axis .accuracy-svg text { fill: var(--ink-3); }
.accuracy-axis small { font-size: .72rem; margin: 0; }
.accuracy-none { color: var(--ink-3); font-size: .78rem; padding: 1rem 0; }
.accuracy-empty { border-block: 1px solid var(--rule); margin-top: .7rem; padding: 1rem 0; font-size: .88rem; }
.accuracy-details { margin-top: .8rem; }
.accuracy-details summary { cursor: pointer; color: var(--ink-2); font-size: .83rem; font-weight: 600; }
.accuracy-scroll { overflow-x: auto; margin-top: .6rem; }
.accuracy-details table { width: 100%; }
.accuracy-details caption { text-align: left; margin: 0 0 .45rem; }
.accuracy-details th:not(:first-child), .accuracy-details td:not(:first-child) { text-align: right; }
@container (max-width: 390px) {
  .accuracy-row { grid-template-columns: minmax(6rem, 35%) minmax(0, 1fr); column-gap: .4rem; }
  .accuracy-row strong { font-size: .82rem; }
  .accuracy-row small { font-size: .69rem; }
  .accuracy-views button { min-height: 38px; }
}
"""

BREAKDOWN_JS = r"""
let accuracyView = "domain";

function accuracyGroups(items, view) {
  const group = (name, matches) => ({
    name, scores: items.filter(({claim, score}) => matches(claim, score)).map(item => item.score),
  });
  if (view === "domain") return SEVEN_DOMAINS.map(d => group(d.label, c => c.domain === d.key));
  if (view === "sample") return [
    group("All selected questions", () => true),
    group("Questions with contributing posts", (_, score) => score.nUsed > 0),
    group("Prior-only questions", (_, score) => score.nUsed === 0),
    group("Multiple venues", c => c.n_venues >= 2),
    group("After model release", c => c.is_clean_post_cutoff),
  ];
  return ["polymarket", "kalshi", "manifold"].map(platform => {
    const scores = [];
    for (const {claim, score} of items) {
      const quote = claim.headline.venue_p?.[platform];
      const leg = claim.venues.find(v => v.platform === platform &&
        (v.grade === "anchor" || v.is_exact) && v.outcome_consistent);
      if (leg && Number.isFinite(quote)) {
        const bMkt = (quote - claim.y) ** 2;
        scores.push({...score, bMkt, bDiff: bMkt - score.bTw});
      }
    }
    return {name: PLAT[platform].label, scores};
  });
}

function accuracySummary({name, scores}) {
  const valid = scores.filter(e => Number.isFinite(e.bMkt) && Number.isFinite(e.bTw));
  const n = valid.length;
  const covered = valid.filter(e => e.nUsed > 0).length;
  const mean = field => n ? valid.reduce((total, e) => total + e[field], 0) / n : null;
  return {name, n, covered, prior: n - covered, market: mean("bMkt"), archive: mean("bTw"),
          marketWins: valid.filter(e => e.bDiff < -.005).length,
          archiveWins: valid.filter(e => e.bDiff > .005).length};
}

function accuracyAxisPosition(value, limit) {
  // Inset the plot edges so even a score of exactly zero can show its complete marker.
  return (3 + 94 * value / limit).toFixed(4) + "%";
}

function accuracyTickAnchor(value, limit) {
  return value / limit < .09 ? "start" : value / limit > .91 ? "end" : "middle";
}

function accuracyRow(row, limit, ticks) {
  const questions = row.n === 1 ? "question" : "questions";
  const label = `<div class="accuracy-label"><strong>${esc(row.name)}</strong><small>${row.n}
    ${questions} · ${row.prior} prior only</small></div>`;
  if (!row.n) return `<div class="accuracy-row">${label}<span class="accuracy-none">No comparable scores</span></div>`;

  const x = value => accuracyAxisPosition(value, limit);
  const grid = ticks.map(t => {
    const prior = t === .25;
    return `<line x1="${x(t)}" x2="${x(t)}" y1="0" y2="53"
      stroke="var(${prior ? "--ink-3" : "--accuracy-grid"})" ${prior ? 'stroke-dasharray="2 3"' : ""}/>`;
  }).join("");
  const valueLabel = (score, y, color) => `<text x="${x(score)}" y="${y}"
    fill="var(--accuracy-${color})" text-anchor="${accuracyTickAnchor(score, limit)}">${score.toFixed(3)}</text>`;
  return `<div class="accuracy-row" data-accuracy-n="${row.n}" data-accuracy-covered="${row.covered}">
    ${label}
    <svg class="accuracy-svg" role="img" aria-label="Market ${row.market.toFixed(3)}, archive ${row.archive.toFixed(3)}">
      ${grid}
      <line x1="${x(row.market)}" y1="21" x2="${x(row.archive)}" y2="32" stroke="var(--ink-3)" stroke-width="1.3"/>
      ${valueLabel(row.market, 12, "market")}
      <circle cx="${x(row.market)}" cy="21" r="4" fill="var(--accuracy-market)"/>
      <svg x="${x(row.archive)}" y="32" width="1" height="1" overflow="visible">
        <path d="M 0 -5 L 5 0 L 0 5 L -5 0 Z" fill="var(--accuracy-archive)"/>
      </svg>
      ${valueLabel(row.archive, 48, "archive")}
    </svg></div>`;
}

function renderAccuracyBreakdown(claims) {
  const root = document.getElementById("accuracy-breakdown");
  if (!root) return;
  const items = claims.filter(c => c.accuracy_eligible !== false).map(claim => ({claim, score: evalClaimHeadline(claim)}));
  const groups = Object.fromEntries(["domain", "platform", "sample"].map(view =>
    [view, accuracyGroups(items, view).map(accuracySummary)]));
  const rows = groups[accuracyView];
  const groupsWithData = rows.filter(row => row.n > 0);
  // Keep the same axis across all three views for this cohort and these settings.
  const allScores = Object.values(groups).flat().filter(row => row.n > 0);
  const highest = Math.max(.5, ...allScores.flatMap(row => [row.market, row.archive]));
  const limit = Math.min(1, Math.ceil(highest * 4) / 4);
  const ticks = Array.from({length: Math.round(limit * 4) + 1}, (_, i) => i / 4);
  const axis = ticks.map(t => `<text x="${accuracyAxisPosition(t, limit)}" y="16"
      text-anchor="${accuracyTickAnchor(t, limit)}">${t.toFixed(2)}</text>`).join("");
  const countText = `${claims.length} selected ${claims.length === 1 ? "question" : "questions"}.`;
  const excludedText = items.length < claims.length ? ` ${claims.length - items.length} excluded because historical contract wording could not be verified.` : "";
  const scopeText = accuracyView === "platform"
    ? "Each venue uses its own price on matching contracts with an available headline quote. A question can appear on multiple venues."
    : "Markets use each question’s headline price. Questions without contributing posts use the 50% archive prior.";
  root.querySelector("#accuracy-scope").textContent = countText + excludedText + " " + scopeText;
  root.querySelector("#accuracy-plot").innerHTML = groupsWithData.length
    ? `<div class="accuracy-row accuracy-axis" aria-hidden="true"><small>Mean Brier error</small>
         <svg class="accuracy-svg">${axis}</svg></div>${rows.map(row => accuracyRow(row, limit, ticks)).join("")}`
    : `<p class="accuracy-empty">${claims.length ? "No comparable headline quotes for these groups." : "No questions match the current filters."}</p>`;
  const number = value => value === null ? "—" : value.toFixed(3);
  root.querySelector("#table-breakdown tbody").innerHTML = rows.map(row =>
    `<tr><th scope="row">${esc(row.name)}</th><td>${row.n}</td><td>${row.covered}</td>
      <td>${row.prior}</td><td>${number(row.market)}</td><td>${number(row.archive)}</td>
      <td>${row.marketWins}</td><td>${row.archiveWins}</td></tr>`
  ).join("");
  for (const btn of root.querySelectorAll("[data-accuracy-view]")) {
    btn.setAttribute("aria-pressed", String(btn.dataset.accuracyView === accuracyView));
    btn.onclick = () => {
      accuracyView = btn.dataset.accuracyView;
      renderAccuracyBreakdown(claims);
    };
  }
}
"""
