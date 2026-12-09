"""Render the shared-market overview and its interactive question explorer."""

from __future__ import annotations

import json
from html import escape
from typing import Any

from idea_markets.report.study_results import with_study_results


def _compact_claim_for_html(claim: dict[str, Any]) -> dict[str, Any]:
    """Store identical scored post views once. Context and scores may vary between samples."""
    checkpoints = claim.get("checkpoints", [])
    if not checkpoints or not all(isinstance(cp.get("tweets"), list) for cp in checkpoints):
        return claim
    views: list[dict] = []
    by_id: dict[str, list[int]] = {}

    def references(rows: list[dict]) -> list[int]:
        indexes = []
        for row in rows:
            versions = by_id.setdefault(row["tweet_id"], [])
            for index in versions:
                if views[index] == row:
                    break
            else:
                index = len(views)
                views.append(row)
                versions.append(index)
            indexes.append(index)
        return indexes

    packed = {**claim, "tweets": references(claim["tweets"])}
    packed["checkpoints"] = [{**cp, "tweets": references(cp["tweets"])} for cp in checkpoints]
    headline_index = next((i for i, cp in enumerate(checkpoints) if cp == claim["headline"]), None)
    if headline_index is not None:
        packed["headline"] = headline_index
    packed["scored_post_views"] = views
    return packed


def render_explorer_html(payload: dict[str, Any], *, open_snapshot: dict | None = None) -> str:
    """Render the study overview and question explorer as a local HTML file."""
    from idea_markets.report.study_overview import (
        HERO_JS,
        OVERVIEW_CSS,
        render_study_overview,
        study_date,
    )

    payload = with_study_results(payload)
    summary = payload["summary"]
    release = study_date(summary.get("jev_release_utc"))
    scorer = escape(str(summary.get("jev_model") or "unspecified"))
    footer = f"Pinned stance scorer <code>{scorer}</code>" + (f" · released {release}" if release else "")
    open_section = open_css = open_link = ""
    if open_snapshot is not None:
        from idea_markets.report.open_questions import OPEN_QUESTIONS_CSS, render_open_questions

        open_section = render_open_questions(open_snapshot)
        open_css = OPEN_QUESTIONS_CSS
        open_link = '<a href="#open-questions">Open questions</a>'

    overview = render_study_overview(payload["study_results"], payload["summary"])
    embedded = {**payload, "claims": [_compact_claim_for_html(c) for c in payload.get("claims", [])]}
    safe_json = json.dumps(embedded, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("</", "<\\/")
    return (
        _HTML_TEMPLATE.replace("__OVERVIEW_CSS__", OVERVIEW_CSS + open_css)
        .replace("__OPEN_LINK__", open_link)
        .replace("__OPEN_QUESTIONS__", open_section)
        .replace("__SCORER__", footer)
        .replace("__STUDY_OVERVIEW__", overview)
        .replace("__HERO_JS__", HERO_JS)
        .replace("__EXPLORER_DATA__", safe_json)
    )


_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<link rel="icon" href="data:," />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Are Community Archive Tweets Earlier or More Accurate Than Prediction Markets?</title>
<style>
  /* Community Archive's faces: Petrona for titles, Manrope for text and figures. */
  @font-face {
    font-family: "Petrona"; font-style: normal; font-weight: 600; font-display: swap;
    src: url("fonts/petrona-600-latin.woff2") format("woff2");
    unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
  }
  @font-face {
    font-family: "Petrona"; font-style: normal; font-weight: 600; font-display: swap;
    src: url("fonts/petrona-600-latin-ext.woff2") format("woff2");
    unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF;
  }
  @font-face {
    font-family: "Manrope"; font-style: normal; font-weight: 200 800; font-display: swap;
    src: url("fonts/manrope-latin.woff2") format("woff2");
    unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
  }
  @font-face {
    font-family: "Manrope"; font-style: normal; font-weight: 200 800; font-display: swap;
    src: url("fonts/manrope-latin-ext.woff2") format("woff2");
    unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF;
  }
  @font-face {
    font-family: "IBM Plex Mono"; font-style: normal; font-weight: 400; font-display: swap;
    src: url("fonts/ibm-plex-mono-400-latin.woff2") format("woff2");
  }
  @font-face {
    font-family: "IBM Plex Mono"; font-style: normal; font-weight: 700; font-display: swap;
    src: url("fonts/ibm-plex-mono-700-latin.woff2") format("woff2");
  }

  :root {
    /* White page and neutral greys from Community Archive's design system. */
    --paper: #FFFFFF;
    --paper-tint: #F4F7FA;
    --paper-hover: #F4F4F5;
    --paper-active: #E5EFEA;
    --ink: #18181B;
    --ink-2: #3F3F46;
    --ink-3: #566780;
    --rule: #E4E4E7;
    --rule-strong: #A1A1AA;
    --poly: #1D4ED8;
    --kalshi: #C2410C;
    --manifold: #7C3AED;
    --twitter: #0F5C54;
    --yes: #157347;
    --no: #B42318;
    --echo: #B45309;
    --serif: "Petrona", Georgia, serif;
    --sans: "Manrope", -apple-system, BlinkMacSystemFont, sans-serif;
    --mono: "IBM Plex Mono", ui-monospace, Menlo, monospace;
  }

  * { box-sizing: border-box; }
  ::selection { background: #CFE8E1; color: var(--ink); }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--paper);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 15px;
    line-height: 1.52;
    -webkit-font-smoothing: antialiased;
  }
  a { color: var(--twitter); text-underline-offset: 3px; text-decoration-thickness: 1px; }
  a:focus-visible, button:focus-visible, input:focus-visible {
    outline: 2px solid var(--twitter); outline-offset: 2px;
  }

  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #CEC7B9; border-radius: 99px; }
  ::-webkit-scrollbar-thumb:hover { background: #A9A192; }

  .page { max-width: 1440px; margin: 0 auto; padding: 1.1rem 1.75rem 4rem; }

  /* Editorial Masthead — compact, zero gradient banner, zero eyebrow/kicker */
  .masthead {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .35rem 1.5rem;
    padding-bottom: .75rem;
    border-bottom: 2px solid var(--ink);
  }
  .masthead-main { display: flex; flex-direction: column; gap: .22rem; }
  .masthead-name {
    font-family: var(--serif);
    font-size: clamp(1.5rem, 2.2vw, 2.02rem);
    font-weight: 600;
    letter-spacing: -0.02em;
    line-height: 1.15;
    margin: 0;
    color: var(--ink);
    text-wrap: balance;
  }
  .masthead-sub {
    margin: 0;
    font-size: .84rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .masthead-nav {
    display: flex;
    align-items: center;
    gap: 1rem;
    font-size: .8rem;
    color: var(--ink-2);
  }
  .masthead-nav a { color: var(--ink-2); text-decoration: none; border-bottom: 1px solid transparent; }
  .masthead-nav a:hover { color: var(--ink); border-bottom-color: var(--ink); }

  /* Editorial Takeaway & Single-Row Sensitivity Controls (zero duplicate widgets) */
  .summary-band {
    padding: .85rem 0 .85rem;
    border-bottom: 1px solid var(--rule);
  }
  .summary-lead {
    font-family: var(--serif);
    font-size: 1.07rem;
    line-height: 1.54;
    color: var(--ink);
    max-width: 96ch;
    margin: 0;
  }
  .summary-out {
    font-family: var(--mono);
    font-size: .88rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }
  .summary-out.mkt { color: var(--poly); }
  .summary-out.tw { color: var(--twitter); }
  .summary-out.pos { color: var(--yes); }
  .summary-out.neg { color: var(--no); }
  .control-strip {
    display: flex;
    align-items: center;
    gap: .5rem 1rem;
    flex-wrap: wrap;
    margin-top: .65rem;
    padding-top: .58rem;
    border-top: 1px solid var(--rule);
    font-family: var(--sans);
    font-size: .78rem;
    color: var(--ink-2);
  }
  .ctrl-group {
    display: inline-flex;
    align-items: center;
    gap: .4rem;
    font-variant-numeric: tabular-nums;
  }
  .ctrl-label { color: var(--ink-3); font-weight: 500; }
  .ctrl-group input[type=range] {
    width: 88px;
    accent-color: var(--twitter);
    cursor: pointer;
  }
  .ctrl-group output {
    font-family: var(--mono);
    font-size: .74rem;
    font-weight: 600;
    color: var(--ink);
    min-width: 2.3rem;
  }
  .preset-group {
    display: inline-flex;
    align-items: center;
    gap: .25rem;
    flex-wrap: wrap;
  }
  .preset-btn {
    background: transparent;
    border: 1px solid var(--rule-strong);
    padding: .2rem .55rem;
    border-radius: 3px;
    font: inherit;
    font-size: .76rem;
    color: var(--ink-2);
    cursor: pointer;
    transition: background .1s, color .1s, border-color .1s;
  }
  .preset-btn:hover { background: var(--paper-tint); color: var(--ink); }
  .preset-btn.active { background: var(--ink); border-color: var(--ink); color: var(--paper); font-weight: 600; }
  .formula-drawer {
    margin-left: auto;
    font-size: .76rem;
    color: var(--ink-2);
  }
  .formula-drawer summary {
    cursor: pointer;
    color: var(--ink-2);
    user-select: none;
    list-style: none;
    border-bottom: 1px dashed var(--rule-strong);
    display: inline-block;
  }
  .formula-drawer summary::-webkit-details-marker { display: none; }
  .formula-drawer summary:hover { color: var(--ink); border-bottom-color: var(--ink); }
  .formula-panel {
    width: 100%;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: .65rem 1.35rem;
    margin-top: .55rem;
    padding-top: .55rem;
    border-top: 1px dashed var(--rule);
    font-size: .76rem;
  }

  /* Asymmetric 2-Column Workspace — flat paper, hairline rule, zero nested cards */
  .workspace {
    display: grid;
    grid-template-columns: minmax(400px, 472px) 1fr;
    gap: 0;
    border-bottom: 1px solid var(--rule);
    align-items: start;
  }
  @media (max-width: 1060px) { .workspace { grid-template-columns: 1fr; } }

  /* Left Rail: Stratified 7-Domain + Multi-Venue Claim Index */
  .index-rail {
    border-right: 1px solid var(--rule);
    padding: .85rem 1.15rem 1.25rem 0;
    position: sticky;
    top: 0;
    max-height: 100vh;
    display: flex;
    flex-direction: column;
  }
  @media (max-width: 1060px) {
    .index-rail {
      border-right: none;
      border-bottom: 1px solid var(--rule);
      position: static;
      max-height: none;
      padding-right: 0;
    }
  }
  .rail-controls {
    display: flex;
    flex-direction: column;
    gap: .48rem;
    padding-bottom: .7rem;
    border-bottom: 1px solid var(--rule);
  }
  .rail-search {
    width: 100%;
    padding: .4rem .6rem;
    font: inherit;
    font-size: .84rem;
    background: #FFFDF9;
    border: 1px solid var(--rule-strong);
    border-radius: 4px;
    color: var(--ink);
  }
  .rail-search::placeholder { color: var(--ink-3); }

  .filter-block { display: flex; flex-direction: column; gap: .24rem; }
  .filter-strip {
    display: flex;
    flex-wrap: wrap;
    gap: .2rem .22rem;
    align-items: center;
  }
  .seg {
    display: inline-flex;
    align-items: center;
    gap: .28rem;
    background: transparent;
    border: 1px solid transparent;
    padding: .18rem .44rem;
    border-radius: 3px;
    font: inherit;
    font-size: .74rem;
    color: var(--ink-2);
    cursor: pointer;
    line-height: 1.25;
    font-variant-numeric: tabular-nums;
    transition: background .1s, color .1s;
  }
  .seg:hover { background: var(--paper-tint); color: var(--ink); }
  .seg.active { background: var(--ink); color: var(--paper); font-weight: 600; }
  .seg .cnt {
    font-family: var(--mono);
    font-size: .68rem;
    opacity: .72;
  }
  .seg.active .cnt { opacity: .88; }
  .seg-divider {
    border-top: 1px solid var(--rule);
    padding-top: .38rem;
  }

  .axis-legend {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: .42rem 0 .34rem;
    font-size: .71rem;
    color: var(--ink-3);
    border-bottom: 1px solid var(--rule);
    font-variant-numeric: tabular-nums;
    gap: .4rem;
    flex-wrap: wrap;
  }
  .legend-items { display: inline-flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
  .legend-item { display: inline-flex; align-items: center; gap: .22rem; color: var(--ink-2); }
  .glyph-svg { display: inline-block; vertical-align: -1.5px; flex-shrink: 0; }

  .claim-list {
    overflow-y: auto;
    flex: 1;
  }
  .claim-row {
    display: block;
    width: 100%;
    text-align: left;
    background: transparent;
    border: none;
    border-bottom: 1px solid var(--rule);
    padding: .58rem .52rem;
    cursor: pointer;
    font: inherit;
    color: inherit;
    transition: background .1s;
  }
  .claim-row:hover { background: var(--paper-hover); }
  .claim-row.selected { background: var(--paper-active); }
  .claim-row-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: .5rem;
  }
  .claim-q {
    font-size: .86rem;
    font-weight: 500;
    line-height: 1.3;
    color: var(--ink);
  }
  .claim-row.selected .claim-q { font-weight: 600; }
  .claim-delta {
    font-family: var(--mono);
    font-size: .75rem;
    font-weight: 700;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .claim-delta.pos { color: var(--yes); }
  .claim-delta.neg { color: var(--no); }
  .claim-delta.flat { color: var(--ink-3); }
  .claim-meta-line {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: .45rem;
    margin-top: .22rem;
    font-size: .72rem;
    color: var(--ink-3);
    font-variant-numeric: tabular-nums;
  }
  .claim-venues-line {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: .4rem;
    margin-top: .18rem;
    font-size: .72rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .venue-chain { display: inline-flex; align-items: center; gap: .28rem; flex-wrap: wrap; }
  .venue-plus { color: var(--ink-3); font-size: .68rem; }
  .clean-flag { color: var(--twitter); font-weight: 600; }
  .out-yes { color: var(--yes); font-weight: 600; }
  .out-no { color: var(--no); font-weight: 600; }
  .slope-strip { margin-top: .26rem; height: 20px; width: 100%; display: block; }

  /* Right Canvas: Multi-Venue Scrubbable Temporal Inspector */
  .inspector {
    padding: 1rem 0 1.5rem 1.65rem;
    min-width: 0;
  }
  @media (max-width: 1060px) { .inspector { padding: 1.25rem 0; } }
  .inspector h2 {
    font-family: var(--serif);
    font-size: clamp(1.35rem, 2vw, 1.72rem);
    font-weight: 600;
    line-height: 1.2;
    letter-spacing: -0.015em;
    margin: 0 0 .38rem;
    max-width: 52ch;
    text-wrap: balance;
  }
  .inspector-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: .2rem .5rem;
    margin-bottom: .55rem;
    font-size: .79rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .inspector-meta .sep { color: var(--rule-strong); }
  .prose-verdict {
    margin: 0 0 .85rem;
    max-width: 74ch;
    color: var(--ink-2);
    font-size: .92rem;
  }
  .prose-verdict strong { color: var(--ink); font-weight: 600; }
  .prose-verdict code { font-family: var(--mono); font-size: .82rem; }

  /* Scrubbable Multi-Venue Timeline Graphic */
  .timeline-stage {
    padding: .62rem 0 .45rem;
    border-top: 1px solid var(--rule);
    border-bottom: 1px solid var(--rule);
    margin-bottom: .95rem;
  }
  .scrub-readout {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .35rem 1rem;
    margin-bottom: .35rem;
    font-size: .79rem;
    font-variant-numeric: tabular-nums;
  }
  .scrub-readout .clock { font-family: var(--mono); font-weight: 700; color: var(--ink); }
  .scrub-readout .vals { display: flex; gap: .75rem 1rem; flex-wrap: wrap; align-items: baseline; }
  .scrub-item { display: inline-flex; align-items: center; gap: .26rem; font-weight: 600; }
  .scrub-brier { font-family: var(--mono); font-weight: 400; font-size: .72rem; color: var(--ink-3); }
  .scrub-readout .v-hint { color: var(--ink-3); font-size: .73rem; }

  #timeline-svg {
    width: 100%;
    height: auto;
    display: block;
    cursor: crosshair;
    user-select: none;
    touch-action: none;
  }
  .tweet-dot { cursor: pointer; transition: r .1s, opacity .12s; }

  /* Compact Tufte Cross-Venue Comparison Table */
  .cv-section { margin: .95rem 0 1.1rem; }
  .cv-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .4rem 1rem;
    margin-bottom: .38rem;
  }
  .cv-head h3, .evidence-head h3 {
    font-family: var(--serif);
    font-size: 1.06rem;
    font-weight: 600;
    margin: 0;
  }
  .cv-note { font-size: .75rem; color: var(--ink-3); font-variant-numeric: tabular-nums; }
  .cv-table-wrap { overflow-x: auto; }
  table.tufte {
    width: 100%;
    border-collapse: collapse;
    font-size: .8rem;
    font-variant-numeric: tabular-nums;
    border-top: 1.5px solid var(--ink);
    border-bottom: 1.5px solid var(--ink);
  }
  table.tufte th {
    text-align: left;
    font-weight: 600;
    color: var(--ink-2);
    padding: .44rem .42rem;
    border-bottom: 1px solid var(--rule-strong);
    font-size: .73rem;
    white-space: nowrap;
  }
  table.tufte td {
    padding: .44rem .42rem;
    border-bottom: 1px solid var(--rule);
    vertical-align: top;
  }
  table.tufte tr:last-child td { border-bottom: none; }
  table.tufte tr.group-start td { border-top: 1px solid var(--rule-strong); }
  table.tufte tr.tw-ref-row td {
    border-top: 1px solid var(--rule-strong);
    background: var(--paper-tint);
  }
  table.tufte th.num, table.tufte td.num { text-align: right; font-family: var(--mono); white-space: nowrap; }
  .cv-venue-cell { white-space: nowrap; font-weight: 600; display: inline-flex; align-items: center; gap: .32rem; }
  .cv-q-cell { max-width: 34ch; line-height: 1.35; color: var(--ink); }
  .cv-q-note { display: block; font-size: .71rem; color: var(--ink-3); margin-top: .12rem; }
  .grade-tag {
    font-family: var(--mono);
    font-size: .71rem;
    font-weight: 600;
    white-space: nowrap;
    color: var(--ink-2);
  }
  .grade-tag.shifted { color: var(--echo); }
  .grade-tag.inverted { color: var(--kalshi); }
  .grade-tag.exact { color: var(--twitter); }

  /* Linked Evidence Stream */
  .evidence-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .5rem;
    margin: 1rem 0 .45rem;
  }
  .seg-group { display: inline-flex; gap: .15rem; flex-wrap: wrap; }
  .tweet-stream {
    border-top: 1px solid var(--rule);
    max-height: 420px;
    overflow-y: auto;
  }
  .tw-item {
    display: grid;
    grid-template-columns: 76px 1fr 140px;
    gap: .75rem;
    padding: .62rem .4rem;
    border-bottom: 1px solid var(--rule);
    align-items: start;
    transition: background .1s, opacity .15s;
  }
  @media (max-width: 720px) { .tw-item { grid-template-columns: 1fr; gap: .3rem; } }
  .tw-item:hover, .tw-item.hl { background: var(--paper-active); }
  .tw-item.excluded { opacity: .45; }
  .tw-when {
    font-family: var(--mono);
    font-size: .73rem;
    color: var(--ink-3);
    font-variant-numeric: tabular-nums;
    padding-top: .1rem;
  }
  .tw-when strong { display: block; color: var(--ink-2); font-weight: 700; }
  .tw-body {
    font-size: .87rem;
    line-height: 1.46;
    color: var(--ink);
    max-width: 66ch;
    word-break: break-word;
  }
  .tw-text {
    white-space: pre-wrap;
    margin: 0;
  }
  .tw-parent {
    font-size: .78rem;
    color: var(--ink-3);
    margin-bottom: .28rem;
    padding-left: .55rem;
    border-left: 2px solid var(--rule-strong);
  }
  .tw-tags {
    margin-top: .32rem;
    font-size: .72rem;
    color: var(--ink-3);
    font-family: var(--sans);
  }
  .tw-tags .echo-tag { color: var(--echo); font-weight: 600; }
  .tw-tags .excl-tag { color: var(--ink-3); font-style: italic; }
  .page-footer {
    margin-top: 2.25rem;
    padding-top: .9rem;
    border-top: 1px solid var(--rule);
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .5rem 1.25rem;
    font-size: .76rem;
    color: var(--ink-3);
  }
  .page-footer nav { display: flex; gap: 1rem; flex-wrap: wrap; }
  .page-footer a { color: var(--ink-2); text-decoration: none; border-bottom: 1px solid var(--rule-strong); }
  .page-footer a:hover { color: var(--ink); border-bottom-color: var(--ink); }
  .tw-gauge {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: .2rem;
    font-family: var(--mono);
    font-size: .73rem;
    font-variant-numeric: tabular-nums;
    padding-top: .14rem;
  }
  .gauge-bar {
    width: 110px;
    height: 6px;
    background: var(--rule);
    border-radius: 99px;
    position: relative;
  }
  .gauge-mid { position: absolute; left: 50%; top: -2px; bottom: -2px; width: 1px; background: var(--ink-3); }
  .gauge-fill { position: absolute; top: 0; bottom: 0; border-radius: 99px; }

  /* Below-the-fold Editorial Apparatus */
  .appendix {
    display: grid;
    grid-template-columns: 1.35fr 1fr;
    gap: 2.25rem;
    padding-top: 2rem;
    align-items: start;
  }
  .appendix > div { min-width: 0; }
  @media (max-width: 1020px) { .appendix { grid-template-columns: minmax(0, 1fr); } }
  @media (max-width: 720px) {
    .page { padding: .8rem .85rem 2rem; }
    .workspace { grid-template-columns: minmax(0, 1fr); }
    .claim-list { max-height: 42vh; }
    .control-strip .preset-group { flex-wrap: wrap; }
    .formula-panel .ctrl-group { flex-wrap: wrap; }
    .stream-filters { flex-wrap: wrap; }
  }
  .appendix h2 {
    font-family: var(--serif);
    font-size: 1.3rem;
    font-weight: 600;
    margin: 0 0 .35rem;
    letter-spacing: -0.01em;
  }
  .appendix h2.sub-h { margin-top: 1.65rem; }
  .appendix p.lead {
    margin: 0 0 .82rem;
    color: var(--ink-2);
    font-size: .87rem;
    max-width: 66ch;
  }
  .appendix p.lead code { font-family: var(--mono); font-size: .8rem; }
  .caveat-list {
    list-style: none;
    padding: 0;
    margin: 0;
    border-top: 1px solid var(--rule);
  }
  .caveat-list li {
    padding: .58rem 0;
    border-bottom: 1px solid var(--rule);
    font-size: .86rem;
    color: var(--ink-2);
    max-width: 65ch;
  }
  .caveat-list li strong { color: var(--ink); }
  .caveat-list li code { font-family: var(--mono); font-size: .78rem; }
  .status-pass { color: var(--yes); font-weight: 700; font-family: var(--mono); }
  .status-flag { color: var(--echo); font-weight: 700; font-family: var(--mono); }
  .masthead-name { font-size: 1.35rem; text-decoration: none; }
  .masthead-name span { font-weight: 400; color: var(--ink-3); }
  .masthead-nav { flex-wrap: wrap; }
  .masthead-name:hover { color: var(--twitter); }
  .sample-caption { margin: .2rem 0 .5rem; max-width: 74ch; font-size: .83rem; color: var(--ink-2); }
  #sample-clock { font: inherit; color: var(--ink); background: var(--paper); border: 1px solid var(--rule); padding: .25rem; }
  .question-section-title { font-family: var(--serif); font-size: 2rem; line-height: 1.2; margin: 0 0 .3rem; }
  #questions { padding-top: 1.6rem; border-top: 2px solid var(--ink); }
  #questions .summary-lead { font: 1rem/1.5 var(--sans); max-width: 75ch; }
  @media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
  __OVERVIEW_CSS__
</style>
</head>
<body>
<div class="page">
  <header class="masthead">
    <div class="masthead-main">
      <a class="masthead-name" href="#study">Community Archive <span>/</span> Prediction markets</a>
    </div>
    <nav class="masthead-nav" aria-label="Sections">
      <a href="#study">Study results</a>
      __OPEN_LINK__
      <a href="#questions">Resolved questions</a>
      <a href="#caveats">Study notes</a>
      <a href="previous-study.html">70-question study</a>
      <a href="explorer_data.json" download>Download data</a>
    </nav>
  </header>

  <main id="study">
    __STUDY_OVERVIEW__
    __OPEN_QUESTIONS__

  <section class="summary-band" id="questions" data-testid="kpi-grid" aria-live="polite">
    <h2 class="question-section-title">Explore the resolved questions</h2>
    <p class="summary-lead" id="tangle-summary"></p>
    <div class="control-strip">
      <span class="ctrl-label">How quickly tweets move off 50/50:</span>
      <span class="preset-group" role="group" aria-label="Tweet sensitivity presets">
        <button class="preset-btn" id="pre-frozen">Cautious (default)</button>
        <button class="preset-btn" id="pre-moderate">Balanced</button>
        <button class="preset-btn" id="pre-raw">Take tweets at face value</button>
      </span>
      <details class="formula-drawer" id="formula-drawer">
        <summary>Adjust scoring assumptions ▾</summary>
        <div class="formula-panel">
          <label class="ctrl-group" title="Equivalent number of full-strength independent voices needed to move halfway from 50% toward consensus">
            <span class="ctrl-label">Voices needed to move off 50%</span>
            <input type="range" id="sl-k0" data-testid="slider-k0" min="0.2" max="10" step="0.2" />
            <output id="val-k0" for="sl-k0"></output>
          </label>
          <label class="ctrl-group" title="How many days until an older tweet carries half its original weight">
            <span class="ctrl-label">Tweet memory</span>
            <input type="range" id="sl-hl" data-testid="slider-hl" min="1" max="45" step="1" />
            <output id="val-hl" for="sl-hl"></output>
          </label>
          <label class="ctrl-group" title="Drop tweets below this on-topic relevance score">
            <span class="ctrl-label">Topic relevance floor</span>
            <input type="range" id="sl-rel" data-testid="slider-rel" min="0" max="0.8" step="0.05" />
            <output id="val-rel" for="sl-rel"></output>
          </label>
          <span class="ctrl-group">
            <button class="preset-btn" id="t-tier" data-testid="toggle-tier"></button>
            <button class="preset-btn" id="t-echo" data-testid="toggle-echo"></button>
          </span>
        </div>
      </details>
    </div>
  </section>

  <div class="workspace">
    <aside class="index-rail" aria-label="Questions overview">
      <div class="rail-controls">
        <p id="study-slice-note" class="sample-caption" hidden>
          <span></span> <button type="button" class="preset-btn">Show all questions</button>
        </p>
        <input type="search" id="search-input" class="rail-search" data-testid="search-claims" placeholder="Search questions, venues, or domains…" />
        <div class="filter-block">
          <div class="filter-strip" id="dom-segs" role="group" aria-label="Domain filter"></div>
          <div class="filter-strip seg-divider" id="plat-segs" role="group" aria-label="Venue coverage filter"></div>
        </div>
      </div>

      <div class="axis-legend">
        <span class="legend-items" id="rail-legend"></span>
        <span title="Who was closer to the final outcome (measured by Brier error gap)">Closer</span>
      </div>

      <div class="claim-list" id="claim-list" data-testid="claim-list"></div>
    </aside>

    <section class="inspector" id="claim-detail" data-testid="claim-detail" aria-label="Selected question"></section>
  </div>

  <section class="appendix">
    <div id="findings">
      <h2>Accuracy under your settings</h2>
      <p class="lead">Each question uses its seven-day checkpoint when available, otherwise the 75% checkpoint or the latest priced checkpoint. Here a difference of at most 0.005 in squared error counts as a tie.</p>
      <div class="cv-table-wrap">
      <table class="tufte" id="table-breakdown" data-testid="table-breakdown">
        <thead>
          <tr>
            <th>Slice</th>
            <th class="num">Questions</th>
            <th class="num">Tweets took a side</th>
            <th class="num">Market error</th>
            <th class="num">Twitter error</th>
            <th class="num">Closer</th>
            <th class="num">TW / Mkt wins</th>
          </tr>
        </thead>
        <tbody></tbody>
      </table>
      </div>

      <h2 id="controls" class="sub-h">Checks on the scoring method</h2>
      <p class="lead">One sampled question tests whether removing future rows changes its score and how the scorer responds to reversed wording.</p>
      <div class="cv-table-wrap">
      <table class="tufte" id="table-controls" data-testid="table-controls">
        <thead>
          <tr><th>Check</th><th>Status</th><th class="num">Measured</th><th>What it tests</th></tr>
        </thead>
        <tbody></tbody>
      </table>
      </div>
    </div>

    <div id="caveats">
      <h2>Study notes</h2>
      <p class="lead">Question selection, archive coverage and the assumptions behind the scores.</p>
      <ul class="caveat-list" id="caveats-list"></ul>
    </div>
  </section>

  </main>
  <footer class="page-footer">
    <span>Community Archive × Prediction Markets · __SCORER__</span>
    <nav aria-label="Technical artifacts">
      <a href="explorer_data.json">Download study data</a>
    </nav>
  </footer>
</div>

<script type="application/json" id="explorer-data">__EXPLORER_DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById("explorer-data").textContent);
const S = DATA.summary;
const CLAIMS = DATA.claims || [];
function studyDate(value) {
  if (!value || !Number.isFinite(Date.parse(value))) return "";
  return new Date(value).toLocaleDateString("en-US", {timeZone:"UTC", month:"long", day:"numeric", year:"numeric"});
}
const releaseDate = studyDate(S.jev_release_utc);
const archiveCutoff = studyDate(S.archive_cutoff_utc);
const cutoffLabel = clean => clean
  ? "On or after scorer release" + (releaseDate ? " (" + releaseDate + ")" : "")
  : "Before scorer release" + (releaseDate ? " (" + releaseDate + ")" : "");
for (const c of CLAIMS) {
  if (c.scored_post_views) {
    const views = c.scored_post_views;
    c.tweets = c.tweets.map(i => views[i]);
    for (const cp of c.checkpoints) cp.tweets = cp.tweets.map(i => views[i]);
    if (Number.isInteger(c.headline)) c.headline = c.checkpoints[c.headline];
    delete c.scored_post_views;
  }
}

const PLAT = {
  polymarket: { label: "Polymarket", short: "Poly", color: "#1D4ED8", shape: "circle" },
  kalshi:     { label: "Kalshi",     short: "Kalshi", color: "#C2410C", shape: "triangle" },
  manifold:   { label: "Manifold",   short: "Manifold", color: "#7C3AED", shape: "square" },
  twitter:    { label: "Twitter",    short: "Twitter", color: "#0F5C54", shape: "diamond" },
};

const DOMAIN_LABELS_JS = Object.fromEntries((S.domains || []).map(d => [d.key, d.label]));
const SEVEN_DOMAINS = Array.from(new Set(CLAIMS.map(c => c.domain))).map(key => ({
  key, label: DOMAIN_LABELS_JS[key] || CLAIMS.find(c => c.domain === key)?.domain_label || key
}));

// Live Bret Victor explorable parameters (defaults match bayesian_decoupled S6)
const PARAMS = {
  aggMode: "bayesian_decoupled", // bayesian_decoupled | legacy_beta
  k0: 2.0,                       // k_eff in bayesian_decoupled, prior_k0 in legacy_beta
  halfLifeDays: 30.0,
  staleHalfLifeDays: 180.0,
  rhoThread: 0.5,
  evidenceWeight: 0.5,
  aExt: 1.0,
  directionLogitScale: 2.0,
  echoMode: "noecho",            // noecho | aware | all | echo
  tierMode: "tier1",             // tier1 | all
  minRel: 0.5,
};

let filterPlat = "all"; // all | multi | polymarket | kalshi | manifold
let filterDom = "all";  // all | <7 domain keys>
let searchQ = "";
let studySlice = null;
let scrubTs = null;
let hoveredTweetId = null;
let tweetFilter = "active";
let isScrubbing = false;
let activeTimelineGeom = null;

const cleanTitle = (s) => String(s ?? "").replace(/\s*\((?:Bans|Starts|Hottest|Yes|No)\)\s*$/i, "").trim();

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const pct = (x) => (x == null || Number.isNaN(x) ? "—" : (x * 100).toFixed(1) + "%");
const pct0 = (x) => (x == null || Number.isNaN(x) ? "—" : Math.round(x * 100) + "%");
const fmt = (x, d=3) => (x == null || Number.isNaN(x) ? "—" : Number(x).toFixed(d));
const signed = (x, d=3) => (x == null || Number.isNaN(x) ? "—" : (x > 0 ? "+" : "") + Number(x).toFixed(d));

// Pick an informative multi-venue claim with actual active tweets as the default landing selection
function pickInitialClaimId() {
  if (!CLAIMS.length) return null;
  if (S.cohort_mode === "reviewed_shared") return CLAIMS[0].id;
  const multi = CLAIMS.filter(c => c.n_venues >= 2);
  const pool = multi.length ? multi : CLAIMS;
  const ranked = [...pool].sort((a, b) => {
    const da = Math.abs((a.headline?.p_tw_noecho ?? 0.5) - 0.5);
    const db = Math.abs((b.headline?.p_tw_noecho ?? 0.5) - 0.5);
    if (Math.abs(db - da) > 0.005) return db - da;
    return (b.n_venues - a.n_venues);
  });
  return ranked[0].id;
}
let selectedId = pickInitialClaimId();

function formatVolume(v) {
  const parts = [];
  if (v.volume != null && v.volume > 0) {
    const n = Number(v.volume);
    const shortNum = n >= 1e9 ? (n / 1e9).toFixed(2) + "B"
      : n >= 1e6 ? (n / 1e6).toFixed(1) + "M"
      : n >= 1e3 ? (n / 1e3).toFixed(1) + "k"
      : Math.round(n).toString();
    if (v.volume_unit === "usdc") parts.push("$" + shortNum);
    else if (v.volume_unit === "contracts") parts.push(shortNum + " ctr");
    else if (v.volume_unit === "mana") parts.push(shortNum + " M$");
    else parts.push(shortNum);
  }
  if (v.participants != null && v.participants > 0) {
    const p = Number(v.participants);
    parts.push((p >= 1e3 ? (p / 1e3).toFixed(1) + "k" : p) + " bettors");
  }
  return parts.length ? parts.join(" · ") : "—";
}

function markerSVGElement(platform, cx, cy, r=4.1, hollow=false, strokeBg="#F8F6F1") {
  const meta = PLAT[platform] || PLAT.polymarket;
  const fill = hollow ? strokeBg : meta.color;
  const stroke = hollow ? meta.color : strokeBg;
  const sw = hollow ? 1.7 : 1.2;
  if (meta.shape === "circle") {
    return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
  }
  if (meta.shape === "triangle") {
    const h = r * 1.18, w = r * 1.15;
    const pts = `${cx.toFixed(1)},${(cy - h).toFixed(1)} ${(cx + w).toFixed(1)},${(cy + h * 0.8).toFixed(1)} ${(cx - w).toFixed(1)},${(cy + h * 0.8).toFixed(1)}`;
    return `<polygon points="${pts}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round" />`;
  }
  if (meta.shape === "square") {
    const s = r * 1.72;
    return `<rect x="${(cx - s/2).toFixed(1)}" y="${(cy - s/2).toFixed(1)}" width="${s.toFixed(1)}" height="${s.toFixed(1)}" rx="0.8" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
  }
  // diamond (Twitter)
  const d = r * 1.15;
  const pts = `${cx.toFixed(1)},${(cy - d).toFixed(1)} ${(cx + d).toFixed(1)},${cy.toFixed(1)} ${cx.toFixed(1)},${(cy + d).toFixed(1)} ${(cx - d).toFixed(1)},${cy.toFixed(1)}`;
  return `<polygon points="${pts}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
}

function inlineGlyph(platform, size=10, hollow=false) {
  const half = size / 2;
  const r = size * 0.36;
  return `<svg class="glyph-svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true">${markerSVGElement(platform, half, half, r, hollow, "#F8F6F1")}</svg>`;
}

function logOddsJS(p) {
  const pc = Math.min(1 - 1e-6, Math.max(1e-6, p));
  return Math.log(pc / (1 - pc));
}

function expitJS(x) {
  return x >= 0 ? 1 / (1 + Math.exp(-x)) : Math.exp(x) / (1 + Math.exp(x));
}

function kishNeffJS(weights) {
  if (!weights.length) return 0;
  const largest = Math.max(...weights);
  if (largest <= 0) return 0;
  const norm = weights.map(w => w / largest);
  const s1 = norm.reduce((a, b) => a + b, 0);
  const s2 = norm.reduce((a, b) => a + b * b, 0);
  return s2 > 0 ? (s1 * s1) / s2 : 0;
}

function allowsEchoJS(tw, echoMode, evidenceWeight) {
  const echo = Boolean(tw.is_echo);
  if (echoMode === "echo") return echo;
  if (echoMode === "all") return true;
  if (echoMode === "aware") {
    if (!echo) return true;
    if (tw.echo_tier !== "X1_explicit" && tw.echo_tier !== "X2_attributed_odds") return false;
    if (tw.act === "market_relay") return false;
    const ownP = tw.own_forecast_prob != null ? tw.own_forecast_prob : (tw.act === "own_forecast" ? (tw.act_weight ?? 1.0) : 0.0);
    const evP = tw.primary_evidence_prob != null ? tw.primary_evidence_prob : (tw.act === "primary_evidence" ? (tw.act_weight ?? 1.0) : 0.0);
    const relayP = tw.market_relay_prob != null ? tw.market_relay_prob : 0.0;
    return (ownP + evidenceWeight * evP) > relayP;
  }
  return !echo;
}

// Exact mirror of Python S6 bayesian_decoupled (and legacy_beta) causal aggregation
function aggregateJS(tweets, tMs, params) {
  const cutoff = tMs - 3600 * 1000;
  const mode = params.aggMode || "bayesian_decoupled";
  const evidenceWeight = params.evidenceWeight != null ? params.evidenceWeight : 0.5;
  const rhoThread = params.rhoThread != null ? params.rhoThread : 0.5;
  const aExt = params.aExt != null ? params.aExt : 1.0;
  const dirScale = params.directionLogitScale != null ? params.directionLogitScale : 2.0;
  const staleHL = params.staleHalfLifeDays != null ? params.staleHalfLifeDays : 180.0;

  const seenCluster = new Set();
  const byAuthor = new Map();
  let used = 0, eligible = 0, echoes = 0;
  let minAgeDays = null;

  const ordered = [...tweets].sort((a, b) => {
    const dt = Date.parse(a.created_at) - Date.parse(b.created_at);
    return dt !== 0 ? dt : String(a.tweet_id).localeCompare(String(b.tweet_id));
  });

  for (const tw of ordered) {
    const twMs = Date.parse(tw.created_at);
    if (twMs > cutoff) continue;
    if (params.tierMode === "tier1" && tw.context_tier !== 1) continue;
    eligible++;
    if (tw.is_echo) echoes++;
    if (!allowsEchoJS(tw, params.echoMode, mode === "bayesian_decoupled" ? evidenceWeight : 1.0)) continue;
    if (tw.rel < params.minRel) continue;

    let actSoft;
    if (mode === "legacy_beta") {
      actSoft = tw.act_weight != null ? tw.act_weight : (tw.act === "own_forecast" || tw.act === "primary_evidence" ? 1.0 : 0.0);
    } else if (tw.own_forecast_prob != null || tw.primary_evidence_prob != null) {
      actSoft = Math.min(1.0, (tw.own_forecast_prob || 0) + evidenceWeight * (tw.primary_evidence_prob || 0));
    } else {
      const baseW = tw.act_weight != null ? tw.act_weight : (tw.act === "own_forecast" || tw.act === "primary_evidence" ? 1.0 : 0.0);
      actSoft = tw.act === "primary_evidence" ? baseW * evidenceWeight : baseW;
    }
    const cond = tw.cond != null ? tw.cond : 0.0;
    const ev = tw.rel * actSoft * (1 - 0.5 * cond);
    const cid = tw.copy_cluster_id || tw.tweet_id;
    if (ev <= 0 || seenCluster.has(cid)) continue;
    const ageDays = (tMs - twMs) / 86400000;
    const dec = Math.pow(2, -ageDays / params.halfLifeDays);
    const w = ev * dec;
    if (w <= 0) continue;
    seenCluster.add(cid);

    const acct = tw.account_id || tw.tweet_id;
    if (!byAuthor.has(acct)) byAuthor.set(acct, []);
    let dVal = tw.direction;
    let zVal = dirScale * tw.direction;
    if (mode !== "legacy_beta" && tw.explicit_prob != null) {
      zVal = Math.max(-4.0, Math.min(4.0, logOddsJS(tw.explicit_prob)));
      dVal = 2.0 * tw.explicit_prob - 1.0;
    }
    const isReplyNode = Boolean(tw.is_thread_child || (tw.conversation_id && tw.conversation_id !== tw.tweet_id));
    byAuthor.get(acct).push({ ev, dec, w, d: dVal, z: zVal, convId: tw.conversation_id || null, isReplyNode });
    minAgeDays = minAgeDays == null ? ageDays : Math.min(minAgeDays, ageDays);
    used++;
  }

  const pi = 0.5;
  if (mode === "legacy_beta") {
    let A = 0, B = 0;
    const caps = [];
    for (const vals of byAuthor.values()) {
      const tot = vals.reduce((s, v) => s + v.w, 0);
      const X = vals.reduce((s, v) => s + v.w * v.d, 0) / tot;
      const cap = Math.min(1.0, tot);
      caps.push(cap);
      if (X > 0) A += cap * X;
      else B += cap * (-X);
    }
    const q = (A + B) > 0 ? (params.k0 * pi + A) / (params.k0 + A + B) : pi;
    const neff = kishNeffJS(caps);
    return { p: q, nAuthors: caps.length, nEff: neff, nInd: neff, nUsed: used, echoShare: eligible > 0 ? echoes / eligible : 0 };
  }

  const authorRecs = [];
  for (const [acct, vals] of byAuthor.entries()) {
    const wRaw = vals.reduce((s, v) => s + v.ev, 0);
    const wDec = vals.reduce((s, v) => s + v.w, 0);
    const uA = Math.min(1.0, wRaw);
    const rA = wDec / wRaw;
    const xA = vals.reduce((s, v) => s + v.w * v.d, 0) / wDec;
    const zA = vals.reduce((s, v) => s + v.w * v.z, 0) / wDec;
    const gWeights = new Map();
    const gChild = new Map();
    for (const v of vals) {
      const gkey = v.convId || ("solo:" + acct);
      gWeights.set(gkey, (gWeights.get(gkey) || 0) + v.w);
      if (v.isReplyNode) gChild.set(gkey, (gChild.get(gkey) || 0) + v.w);
    }
    const gShares = [];
    for (const [gkey, wk] of gWeights.entries()) {
      gShares.push({ gkey, share: wk / wDec, isReplyGroup: (gChild.get(gkey) || 0) > 0.5 * wk });
    }
    authorRecs.push({ acct, uA, rA, xA, zA, gShares });
  }

  if (!authorRecs.length) {
    return { p: pi, nAuthors: 0, nEff: 0, nInd: 0, nUsed: 0, echoShare: eligible > 0 ? echoes / eligible : 0 };
  }

  const maxR = Math.max(...authorRecs.map(r => r.rA));
  const staleFactor = (staleHL == null || minAgeDays == null) ? 1.0 : Math.pow(2, -minAgeDays / staleHL);
  const baseV = new Map();
  const threadMembers = new Map();
  for (const rec of authorRecs) {
    const bv = rec.uA * (rec.rA / maxR) * staleFactor;
    baseV.set(rec.acct, bv);
    for (const g of rec.gShares) {
      if (!threadMembers.has(g.gkey)) threadMembers.set(g.gkey, []);
      threadMembers.get(g.gkey).push(bv * g.share);
    }
  }
  const threadDiscounts = new Map();
  for (const [gkey, ws] of threadMembers.entries()) {
    if (ws.length > 1) {
      const tNeff = kishNeffJS(ws);
      threadDiscounts.set(gkey, tNeff > 1.0 ? 1.0 / (1.0 + (tNeff - 1.0) * rhoThread) : 1.0);
    } else {
      threadDiscounts.set(gkey, 1.0);
    }
  }

  const adjWeights = [];
  let sumWZ = 0;
  for (const rec of authorRecs) {
    let vA = 0;
    for (const g of rec.gShares) {
      let part = baseV.get(rec.acct) * g.share * threadDiscounts.get(g.gkey);
      if (threadMembers.get(g.gkey).length === 1 && g.isReplyGroup) {
        part *= (1.0 - 0.5 * rhoThread);
      }
      vA += part;
    }
    adjWeights.push(vA);
    sumWZ += vA * rec.zA;
  }
  const totalV = adjWeights.reduce((a, b) => a + b, 0);
  const neff = kishNeffJS(adjWeights);
  const nInd = Math.min(neff, totalV);
  let q = pi;
  if (totalV > 0 && nInd > 0) {
    const zBar = sumWZ / totalV;
    const shrink = nInd / (nInd + params.k0);
    q = expitJS(logOddsJS(pi) + aExt * shrink * zBar);
  }
  return {
    p: q,
    nAuthors: adjWeights.length,
    nEff: neff,
    nInd,
    nUsed: used,
    echoShare: eligible > 0 ? echoes / eligible : 0,
  };
}

// Strict causal as-of price, with expiry based on the last substantive update.
function asOfVenueJS(venue, tMs) {
  const quotes = venue.quotes;
  if (!quotes) {
    const prior = (venue.curve || []).filter(pt => Date.parse(pt.t) <= tMs);
    return prior.length ? prior[prior.length - 1].p : null;
  }
  let lo = 0, hi = quotes.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (quotes[mid][0] <= tMs) lo = mid + 1;
    else hi = mid;
  }
  const last = quotes[lo - 1];
  return last && tMs <= last[2] ? last[1] : null;
}

function consensusMarketAt(claim, tMs) {
  const prices = claim.venues.filter(v => v.is_exact)
    .map(v => asOfVenueJS(v, tMs)).filter(p => p != null);
  return prices.length ? prices.reduce((a, b) => a + b, 0) / prices.length : null;
}

function latestSample(claim, tMs) {
  let sample = null;
  for (const cp of claim.checkpoints) {
    const at = Date.parse(cp.t);
    if (at <= tMs && (!sample || at > Date.parse(sample.t))) sample = cp;
  }
  return sample;
}

function sampleTweetsAt(claim, tMs) {
  if (!claim.checkpoints.some(cp => Array.isArray(cp.tweets))) return claim.tweets;
  return latestSample(claim, tMs)?.tweets || [];
}

function evalClaimHeadline(claim) {
  const hMs = Date.parse(claim.headline.t);
  const pMkt = claim.headline.p_market;
  const sig = aggregateJS(claim.headline.tweets || sampleTweetsAt(claim, hMs), hMs, PARAMS);
  const bMkt = Math.pow(pMkt - claim.y, 2);
  const bTw = Math.pow(sig.p - claim.y, 2);
  return {
    pMkt,
    venueP: claim.headline.venue_p || {},
    pTw: sig.p,
    nAuthors: sig.nAuthors,
    nEff: sig.nEff,
    nUsed: sig.nUsed,
    echoShare: sig.echoShare,
    bMkt,
    bTw,
    bDiff: bMkt - bTw,
  };
}

function matchesSearch(c, q) {
  if (!q) return true;
  if (c.title.toLowerCase().includes(q)) return true;
  if ((DOMAIN_LABELS_JS[c.domain] || c.domain_label || c.domain).toLowerCase().includes(q)) return true;
  if (c.platforms.some(p => p.includes(q))) return true;
  if (c.venues.some(v => v.question.toLowerCase().includes(q))) return true;
  return false;
}

function matchesPlat(c, plat) {
  if (plat === "all") return true;
  if (plat === "multi") return c.n_venues >= 2;
  return c.platforms.includes(plat);
}

function matchesDom(c, dom) {
  if (dom === "all") return true;
  return c.domain === dom;
}

function studySliceClaims() {
  if (!studySlice) return CLAIMS;
  return CLAIMS.filter(c => {
    const platform = studySlice.venue;
    if (platform && !c.venues.some(v => v.platform === platform && v.is_exact && v.y === c.y)) return false;
    return c.checkpoints.some(cp =>
      (studySlice.clock === "timing" || cp.label === "T-7d") && cp.p_tw_noecho != null &&
      cp.p_market != null && (!platform || cp.venue_p?.[platform] != null)
    );
  });
}

function visibleClaims() {
  return studySliceClaims().filter(c => matchesPlat(c, filterPlat) && matchesDom(c, filterDom) && matchesSearch(c, searchQ));
}

function renderRailLegend() {
  const el = document.getElementById("rail-legend");
  el.innerHTML = ["polymarket", "kalshi", "manifold", "twitter"].map(k =>
    `<span class="legend-item">${inlineGlyph(k, 10)}<span>${PLAT[k].short}</span></span>`
  ).join("");
}

function renderFilterBars() {
  const pool = studySliceClaims();
  const note = document.getElementById("study-slice-note");
  note.hidden = !studySlice;
  if (studySlice) {
    note.querySelector("span").textContent = studySlice.clock === "timing" ? "Showing the venue timing sample." : "Showing paired forecasts a week out.";
  }
  const baseForDom = pool.filter(c => matchesPlat(c, filterPlat) && matchesSearch(c, searchQ));
  const domEl = document.getElementById("dom-segs");
  const domButtons = [
    { key: "all", label: "All", count: baseForDom.length },
    ...SEVEN_DOMAINS.map(d => ({
      key: d.key,
      label: d.label,
      count: baseForDom.filter(c => c.domain === d.key).length,
    })),
  ];
  domEl.innerHTML = domButtons.map(b => `
    <button class="seg ${filterDom === b.key ? 'active' : ''}" data-dom="${esc(b.key)}" data-testid="filter-dom-${esc(b.key)}">
      <span>${esc(b.label)}</span><span class="cnt">${b.count}</span>
    </button>
  `).join("");
  domEl.querySelectorAll(".seg").forEach(btn => {
    btn.addEventListener("click", () => {
      studySlice = null;
      filterDom = btn.dataset.dom;
      renderFilterBars();
      renderClaimList();
      renderInspector();
    });
  });

  const baseForPlat = pool.filter(c => matchesDom(c, filterDom) && matchesSearch(c, searchQ));
  const platEl = document.getElementById("plat-segs");
  const platButtons = [
    { key: "all", label: "All", count: baseForPlat.length, glyph: "" },
    { key: "multi", label: "2+ Markets", count: baseForPlat.filter(c => c.n_venues >= 2).length, glyph: "" },
    { key: "polymarket", label: "Polymarket", count: baseForPlat.filter(c => c.platforms.includes("polymarket")).length, glyph: inlineGlyph("polymarket", 9) },
    { key: "kalshi", label: "Kalshi", count: baseForPlat.filter(c => c.platforms.includes("kalshi")).length, glyph: inlineGlyph("kalshi", 9) },
    { key: "manifold", label: "Manifold", count: baseForPlat.filter(c => c.platforms.includes("manifold")).length, glyph: inlineGlyph("manifold", 9) },
  ];
  platEl.innerHTML = platButtons.map(b => `
    <button class="seg ${filterPlat === b.key ? 'active' : ''}" data-plat="${esc(b.key)}" data-testid="filter-plat-${esc(b.key)}">
      ${b.glyph}<span>${esc(b.label)}</span><span class="cnt">${b.count}</span>
    </button>
  `).join("");
  platEl.querySelectorAll(".seg").forEach(btn => {
    btn.addEventListener("click", () => {
      studySlice = null;
      filterPlat = btn.dataset.plat;
      renderFilterBars();
      renderClaimList();
      renderInspector();
    });
  });
}

function renderTangleBar() {
  const evals = CLAIMS.map(c => ({ c, e: evalClaimHeadline(c) }));
  const nActive = evals.filter(x => x.e.nAuthors > 0).length;
  document.getElementById("tangle-summary").textContent =
    `Inspect ${CLAIMS.length} questions, their market prices and the posts scored for each one. With the settings below, posts contribute to ${nActive} question estimates at the selected headline checkpoints.`;

  for (const [id, value, label] of [
    ["k0", PARAMS.k0, PARAMS.k0.toFixed(1)],
    ["hl", PARAMS.halfLifeDays, PARAMS.halfLifeDays + "d"],
    ["rel", PARAMS.minRel, Math.round(PARAMS.minRel * 100) + "%"],
  ]) {
    document.getElementById("sl-" + id).value = value;
    document.getElementById("val-" + id).value = label;
  }

  const tierBtn = document.getElementById("t-tier");
  tierBtn.textContent = PARAMS.tierMode === "tier1" ? "Standalone tweets only" : "Include @-replies";
  tierBtn.classList.toggle("active", PARAMS.tierMode !== "tier1");

  const echoBtn = document.getElementById("t-echo");
  echoBtn.textContent = PARAMS.echoMode === "noecho" ? "Exclude market quotes"
    : PARAMS.echoMode === "aware" ? "Include market-aware forecasts"
    : PARAMS.echoMode === "all" ? "Include market quotes" : "Market quotes only";
  echoBtn.classList.toggle("active", PARAMS.echoMode !== "noecho");

  const isFrozen = PARAMS.k0 === 2.0 && PARAMS.halfLifeDays === 30 && PARAMS.tierMode === "tier1" && PARAMS.echoMode === "noecho" && PARAMS.minRel === 0.5;
  const isMod = PARAMS.k0 === 1.0 && PARAMS.halfLifeDays === 30 && PARAMS.tierMode === "all";
  const isRaw = PARAMS.k0 === 0.2 && PARAMS.halfLifeDays === 45 && PARAMS.tierMode === "all";
  document.getElementById("pre-frozen").classList.toggle("active", isFrozen);
  document.getElementById("pre-moderate").classList.toggle("active", isMod);
  document.getElementById("pre-raw").classList.toggle("active", isRaw);
}

// Keep controls mounted throughout pointer and keyboard interaction.
document.getElementById("sl-k0").addEventListener("input", (e) => { PARAMS.k0 = parseFloat(e.target.value); updateAll(); });
document.getElementById("sl-hl").addEventListener("input", (e) => { PARAMS.halfLifeDays = parseInt(e.target.value, 10); updateAll(); });
document.getElementById("sl-rel").addEventListener("input", (e) => { PARAMS.minRel = parseFloat(e.target.value); updateAll(); });
document.getElementById("t-tier").addEventListener("click", () => {
  PARAMS.tierMode = PARAMS.tierMode === "tier1" ? "all" : "tier1";
  updateAll();
});
document.getElementById("t-echo").addEventListener("click", () => {
  const seq = ["noecho", "aware", "all", "echo"];
  PARAMS.echoMode = seq[(seq.indexOf(PARAMS.echoMode) + 1) % seq.length];
  updateAll();
});
document.getElementById("pre-frozen").addEventListener("click", () => {
  PARAMS.aggMode = "bayesian_decoupled"; PARAMS.k0 = 2.0; PARAMS.halfLifeDays = 30; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "tier1"; PARAMS.minRel = 0.5;
  updateAll();
});
document.getElementById("pre-moderate").addEventListener("click", () => {
  PARAMS.k0 = 1.0; PARAMS.halfLifeDays = 30; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "all"; PARAMS.minRel = 0.0;
  updateAll();
});
document.getElementById("pre-raw").addEventListener("click", () => {
  PARAMS.k0 = 0.2; PARAMS.halfLifeDays = 45; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "all"; PARAMS.minRel = 0.0;
  updateAll();
});

function slopeStripSVG(claim, ev) {
  const W = 408, H = 20, pad = 7, midY = 10;
  const x = (p) => pad + p * (W - 2 * pad);
  const xm = x(ev.pMkt), xt = x(ev.pTw), xy = x(claim.y);
  const gapColor = Math.abs(ev.pTw - claim.y) < Math.abs(ev.pMkt - claim.y) ? "#157347" : "#B42318";

  // Plot every matched venue's distinct geometric marker simultaneously on 0%..100%
  const venueMarkers = claim.venues.map(v => {
    const vp = ev.venueP[v.platform];
    if (vp == null) return "";
    return markerSVGElement(v.platform, x(vp), midY, 4.1, !v.is_exact, "#F8F6F1");
  }).join("");

  const twFill = ev.nAuthors > 0 ? "#0F5C54" : "#9E978B";
  const d = 4.5;
  const twPts = `${xt.toFixed(1)},${(midY - d).toFixed(1)} ${(xt + d).toFixed(1)},${midY} ${xt.toFixed(1)},${(midY + d).toFixed(1)} ${(xt - d).toFixed(1)},${midY}`;

  return `
    <svg class="slope-strip" viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <line x1="${pad}" x2="${W - pad}" y1="${midY}" y2="${midY}" stroke="#DDD7CB" stroke-width="1.5" />
      <line x1="${x(0.5)}" x2="${x(0.5)}" y1="5.5" y2="14.5" stroke="#C5BEB0" stroke-width="1" />
      <line x1="${xy}" x2="${xy}" y1="2.5" y2="17.5" stroke="${claim.y === 1 ? '#157347' : '#B42318'}" stroke-width="2.5" />
      <line x1="${xm}" x2="${xt}" y1="${midY}" y2="${midY}" stroke="${gapColor}" stroke-width="2" opacity="0.58" />
      ${venueMarkers}
      <polygon points="${twPts}" fill="${twFill}" stroke="#F8F6F1" stroke-width="1.1" />
    </svg>
  `;
}

function venueChainHTML(venues, compact=false) {
  return venues.map((v, i) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const name = compact ? meta.label : meta.label;
    const suffix = v.grade === "B_shifted" ? "*" : (v.grade === "A_invertible" ? " (inv)" : "");
    const sep = i > 0 ? `<span class="venue-plus">+</span>` : "";
    return `${sep}<span style="color:${meta.color};font-weight:500">${inlineGlyph(v.platform, 9, !v.is_exact)} ${esc(name)}${suffix}</span>`;
  }).join("");
}

function renderClaimList() {
  const list = document.getElementById("claim-list");
  const arr = visibleClaims();
  if (!arr.length) {
    selectedId = null;
    list.innerHTML = `<p style="color:var(--ink-3);padding:1rem .5rem;font-size:.85rem">No canonical claims match this filter.</p>`;
    return;
  }
  if (!arr.some(c => c.id === selectedId)) {
    selectedId = arr[0].id;
    scrubTs = null;
  }
  list.innerHTML = arr.map(c => {
    const e = evalClaimHeadline(c);
    const dCls = e.bDiff > 0.005 ? "pos" : e.bDiff < -0.005 ? "neg" : "flat";
    const dStr = e.nAuthors === 0 ? "—"
      : e.bDiff > 0.005 ? `TW +${e.bDiff.toFixed(2)}`
      : e.bDiff < -0.005 ? `Mkt +${Math.abs(e.bDiff).toFixed(2)}`
      : "Tied";
    return `
      <button class="claim-row ${c.id === selectedId ? 'selected' : ''}" aria-pressed="${c.id === selectedId}" data-claim-id="${esc(c.id)}">
        <div class="claim-row-top">
          <span class="claim-q">${esc(cleanTitle(c.title))}</span>
          <span class="claim-delta ${dCls}" title="Market error ${e.bMkt.toFixed(3)} vs Twitter error ${e.bTw.toFixed(3)}">${dStr}</span>
        </div>
        <div class="claim-meta-line">
          <span class="venue-chain">${venueChainHTML(c.venues, true)}</span>
          <span><span class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</span>${c.is_clean_post_cutoff ? ' · <span class="clean-flag">after scorer release</span>' : ''}</span>
        </div>
        ${slopeStripSVG(c, e)}
      </button>
    `;
  }).join("");

  list.querySelectorAll(".claim-row").forEach(btn => {
    btn.addEventListener("click", () => {
      selectedId = btn.dataset.claimId;
      scrubTs = null;
      hoveredTweetId = null;
      tweetFilter = "active";
      renderClaimList();
      renderInspector();
      if (window.matchMedia("(max-width: 760px)").matches) {
        document.querySelector("#claim-detail h2")?.focus();
      } else {
        list.querySelector(".claim-row.selected")?.focus({preventScroll: true});
      }
    });
  });
}

function buildDynamicCurve(claim) {
  const tMin = Date.parse(claim.open_ts);
  const tMax = Date.parse(claim.t_star);
  const grid = [];
  const N = 32;
  const gridTimes = new Set(Array.from({ length: N + 1 }, (_, i) => tMin + i / N * (tMax - tMin)));
  for (const cp of claim.checkpoints) {
    const t = Date.parse(cp.t);
    gridTimes.add(t);
    if (Array.isArray(cp.tweets) && t > tMin) gridTimes.add(t - 1);
  }
  for (const tMs of [...gridTimes].sort((a, b) => a - b)) {
    const sample = sampleTweetsAt(claim, tMs);
    const sig = aggregateJS(sample, tMs, PARAMS);
    const sigAll = aggregateJS(sample, tMs, { ...PARAMS, echoMode: "all" });
    grid.push({ tMs, pTw: sig.p, pAll: sigAll.p, nAuthors: sig.nAuthors, nEff: sig.nEff });
  }
  return { tMin, tMax, grid };
}

function tweetExclusionReason(tw, cursorMs) {
  const twMs = Date.parse(tw.created_at);
  if (twMs > cursorMs - 3600 * 1000) return "after t − 1h";
  if (PARAMS.tierMode === "tier1" && tw.context_tier !== 1) return "tier 2 reply";
  if (tw.rel < PARAMS.minRel) return "below rel floor";
  if (!allowsEchoJS(tw, PARAMS.echoMode, PARAMS.evidenceWeight ?? 0.5)) {
    return PARAMS.echoMode === "echo" ? "non-echo" : "market echo";
  }
  const actW = tw.act_weight != null ? tw.act_weight : 0;
  if (actW <= 0) return tw.act.replace(/_/g, " ");
  return null;
}

function layoutEndLabels(items, yTop, yBot, minGap=14) {
  const sorted = items.map(it => ({ ...it, yAdj: Math.max(yTop, Math.min(yBot, it.yRaw)) }))
    .sort((a, b) => a.yRaw - b.yRaw);
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i].yAdj < sorted[i - 1].yAdj + minGap) {
      sorted[i].yAdj = sorted[i - 1].yAdj + minGap;
    }
  }
  if (sorted.length && sorted[sorted.length - 1].yAdj > yBot) {
    sorted[sorted.length - 1].yAdj = yBot;
    for (let i = sorted.length - 2; i >= 0; i--) {
      if (sorted[i].yAdj > sorted[i + 1].yAdj - minGap) {
        sorted[i].yAdj = sorted[i + 1].yAdj - minGap;
      }
    }
  }
  if (sorted.length && sorted[0].yAdj < yTop) {
    sorted[0].yAdj = yTop;
    for (let i = 1; i < sorted.length; i++) {
      if (sorted[i].yAdj < sorted[i - 1].yAdj + minGap) {
        sorted[i].yAdj = sorted[i - 1].yAdj + minGap;
      }
    }
  }
  return sorted;
}

function venuePathSVG(venue, tMin, tMax, xOf, yProb) {
  if (Array.isArray(venue.quotes)) {
    const commands = [];
    let endMs = null, endP = null;
    const quotes = venue.quotes;
    for (let i = 0; i < quotes.length; i++) {
      const [at, p, expiry] = quotes[i];
      const start = Math.max(tMin, at);
      const end = Math.min(tMax, expiry, quotes[i + 1]?.[0] ?? tMax);
      if (start > end) continue;
      const move = start === endMs ? "L" : "M";
      commands.push(`${move}${xOf(start).toFixed(1)},${yProb(p).toFixed(1)}H${xOf(end).toFixed(1)}`);
      endMs = end;
      endP = p;
    }
    return {d: commands.join(" "), endP, endMs};
  }
  const curve = venue.curve || [];
  const pts = [];
  let prevBefore = null;
  for (const pt of curve) {
    const ms = Date.parse(pt.t);
    if (ms < tMin) {
      prevBefore = pt;
    } else if (ms <= tMax) {
      if (pts.length === 0 && prevBefore) {
        pts.push({ ms: tMin, p: prevBefore.p });
      }
      pts.push({ ms, p: pt.p });
    }
  }
  if (!pts.length && prevBefore) {
    pts.push({ ms: tMin, p: prevBefore.p }, { ms: tMax, p: prevBefore.p });
  }
  if (!pts.length) return { d: "", endP: null, endMs: null };
  const d = pts.map((pt, i) => `${i ? "L" : "M"}${xOf(pt.ms).toFixed(1)},${yProb(pt.p).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  return { d, endP: last.p, endMs: last.ms };
}

function renderInspector() {
  const el = document.getElementById("claim-detail");
  const prevStreamScroll = el.querySelector("#tweet-stream")?.scrollTop || 0;
  const c = CLAIMS.find(x => x.id === selectedId);
  if (!c) {
    el.innerHTML = "<p>No questions match these filters.</p><button type='button' class='preset-btn' id='clear-question-filters'>Clear search and filters</button>";
    document.getElementById("clear-question-filters").onclick = () => {
      document.getElementById("search-input").value = "";
      studySlice = null;
      filterDom = filterPlat = "all";
      searchQ = "";
      updateAll();
      document.getElementById("search-input").focus();
    };
    return;
  }

  const { tMin, tMax, grid } = buildDynamicCurve(c);
  if (scrubTs == null || scrubTs < tMin || scrubTs > tMax) {
    scrubTs = Date.parse(c.headline.t);
  }
  const pConsAt = consensusMarketAt(c, scrubTs);
  const sampleTweets = sampleTweetsAt(c, scrubTs);
  const perCheckpoint = c.checkpoints.some(cp => Array.isArray(cp.tweets));
  const sample = latestSample(c, scrubTs);
  const sigAt = aggregateJS(sampleTweets, scrubTs, PARAMS);
  const bConsAt = pConsAt == null ? null : Math.pow(pConsAt - c.y, 2);
  const bTwAt = Math.pow(sigAt.p - c.y, 2);
  const bDiffAt = bConsAt == null ? null : bConsAt - bTwAt;
  const daysLeft = ((tMax - scrubTs) / 86400000).toFixed(1);
  const curDate = new Date(scrubTs).toISOString().slice(0, 10);

  // Per-venue live probabilities and Brier scores at scrubbed t
  const liveVenues = c.venues.map(v => {
    const pAt = asOfVenueJS(v, scrubTs);
    const bAt = pAt != null ? Math.pow(pAt - v.y, 2) : null;
    const bDeltaVsTw = bAt != null && v.is_exact ? (Math.pow(pAt - c.y, 2) - bTwAt) : null;
    return { v, pAt, bAt, bDeltaVsTw };
  });

  // Shared SVG geometry: probability panel + stance rug
  const W = 824, H = 340, PL = 46, PR = 136, PT = 18, P_SPLIT = 212, RUG_TOP = 232, RUG_BOT = 306;
  const spanMs = Math.max(tMax - tMin, 86400000);
  const xOf = (ms) => PL + ((ms - tMin) / spanMs) * (W - PL - PR);
  const yProb = (p) => PT + (1 - p) * (P_SPLIT - PT);
  const yStance = (d) => RUG_TOP + ((1 - d) / 2) * (RUG_BOT - RUG_TOP);
  activeTimelineGeom = { W, PL, PR, tMin, tMax, spanMs };

  const twPath = grid.map((g, i) => `${i ? "L" : "M"}${xOf(g.tMs).toFixed(1)},${yProb(g.pTw).toFixed(1)}`).join(" ");
  const allPath = grid.map((g, i) => `${i ? "L" : "M"}${xOf(g.tMs).toFixed(1)},${yProb(g.pAll).toFixed(1)}`).join(" ");

  const endLabelInputs = [];
  const venueCurvesSVG = c.venues.map(v => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const res = venuePathSVG(v, tMin, tMax, xOf, yProb);
    if (!res.d) return "";
    const isShifted = !v.is_exact;
    if (res.endP != null) {
      endLabelInputs.push({
        key: v.platform,
        label: `${meta.label}${isShifted ? "*" : ""} ${pct0(res.endP)}`,
        color: meta.color,
        yRaw: yProb(res.endP),
        xEnd: xOf(res.endMs),
        italic: isShifted,
      });
    }
    return `<path d="${res.d}" fill="none" stroke="${meta.color}" stroke-width="${isShifted ? 1.85 : 2.2}" ${isShifted ? 'stroke-dasharray="2.5 3.5" opacity="0.86"' : ""} />`;
  }).join("");

  const twEndP = grid[grid.length - 1].pTw;
  endLabelInputs.push({
    key: "twitter",
    label: `Twitter ${pct0(twEndP)}`,
    color: PLAT.twitter.color,
    yRaw: yProb(twEndP),
    xEnd: W - PR,
    italic: false,
  });

  const placedLabels = layoutEndLabels(endLabelInputs, PT + 6, P_SPLIT - 4, 17);
  const endLabelsSVG = placedLabels.map(lb => {
    const leader = Math.abs(lb.yAdj - lb.yRaw) > 3
      ? `<path d="M${(W - PR + 2).toFixed(1)},${lb.yRaw.toFixed(1)} L${(W - PR + 8).toFixed(1)},${lb.yAdj.toFixed(1)}" fill="none" stroke="#C5BEB0" stroke-width="0.9" />`
      : "";
    return `${leader}<text x="${W - PR + 11}" y="${(lb.yAdj + 3.5).toFixed(1)}" font-size="10.8" font-weight="600" ${lb.italic ? 'font-style="italic"' : ""} fill="${lb.color}">${esc(lb.label)}</text>`;
  }).join("");

  const cx = xOf(scrubTs);
  const yt = yProb(sigAt.p);
  const cursorMarkersSVG = liveVenues.map(({ v, pAt }) => {
    if (pAt == null) return "";
    return markerSVGElement(v.platform, cx, yProb(pAt), 4.4, !v.is_exact, "#F8F6F1");
  }).join("") + markerSVGElement("twitter", cx, yt, 4.8, false, "#F8F6F1");

  const probGrid = [0, 0.25, 0.5, 0.75, 1.0].map(v => `
    <line x1="${PL}" x2="${W - PR}" y1="${yProb(v)}" y2="${yProb(v)}" stroke="${v === 0.5 ? '#C5BEB0' : '#EAE4D8'}" stroke-dasharray="${v === 0.5 ? '3 3' : ''}" />
    <text x="${PL - 8}" y="${yProb(v) + 3.5}" text-anchor="end" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${Math.round(v * 100)}%</text>
  `).join("");

  const tweetDots = sampleTweets.map(tw => {
    const ms = Date.parse(tw.created_at);
    if (ms < tMin || ms > tMax) return "";
    const tx = xOf(ms), ty = yStance(tw.direction), midY = yStance(0);
    const excl = tweetExclusionReason(tw, scrubTs);
    const isHl = tw.tweet_id === hoveredTweetId;
    const strokeCol = tw.is_echo ? "#B45309" : (tw.direction >= 0 ? "#157347" : "#B42318");
    const fillCol = tw.is_echo ? "#F8F6F1" : strokeCol;
    const opacity = isHl ? 1 : (excl ? 0.22 : 0.86);
    return `
      <line x1="${tx.toFixed(1)}" x2="${tx.toFixed(1)}" y1="${midY.toFixed(1)}" y2="${ty.toFixed(1)}" stroke="${strokeCol}" stroke-width="${isHl ? 2.2 : 1.1}" opacity="${opacity * 0.7}" />
      <circle class="tweet-dot" data-tid="${esc(tw.tweet_id)}" cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="${isHl ? 5.8 : 3.6}" fill="${fillCol}" stroke="${strokeCol}" stroke-width="${tw.is_echo ? 1.8 : 1}" opacity="${opacity}">
        <title>${tw.created_at.slice(0,10)} · dir ${signed(tw.direction,2)} · rel ${pct(tw.rel)} · ${tw.act}${excl ? ' ['+excl+']' : ''}&#10;${esc(tw.text.slice(0,140))}</title>
      </circle>
    `;
  }).join("");

  const d0 = new Date(tMin).toISOString().slice(0, 10);
  const dMid = new Date((tMin + tMax) / 2).toISOString().slice(0, 10);
  const d1 = new Date(tMax).toISOString().slice(0, 10);

  // Scrub readout: live probabilities & Brier for EVERY matched venue + Twitter
  const scrubVenueItems = liveVenues.map(({ v, pAt, bAt }) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    return `<span class="scrub-item" style="color:${meta.color}">${inlineGlyph(v.platform, 9, !v.is_exact)}${esc(meta.short)} ${pct(pAt)} <span class="scrub-brier">(B ${fmt(bAt, 3)})</span></span>`;
  }).join("");

  // Cross-venue comparison table rows
  const hasShifted = c.venues.some(v => !v.is_exact);
  const gradeLabelClean = (v) => v.grade === "anchor" ? "Primary"
    : v.grade === "A_exact" ? "Exact"
    : v.grade === "A_invertible" ? "Inverted"
    : "Related*";
  const cvRowsHTML = liveVenues.map(({ v, pAt, bAt, bDeltaVsTw }) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const gradeCls = v.grade === "B_shifted" ? "shifted" : v.grade === "A_invertible" ? "inverted" : v.grade === "A_exact" ? "exact" : "";
    const dColor = bDeltaVsTw == null ? "" : bDeltaVsTw > 0.005 ? "color:var(--yes);font-weight:700" : bDeltaVsTw < -0.005 ? "color:var(--no);font-weight:700" : "";
    const qNotes = [];
    if (S.cohort_mode === "reviewed_shared" && v.grade !== "anchor" && v.match_reason) {
      qNotes.push(v.match_reason);
    }
    if (v.polarity === -1) qNotes.push("probabilities inverted to match canonical YES");
    if (!v.outcome_consistent) qNotes.push(`settled ${v.outcome} after polarity alignment; differs from the primary venue`);
    const dText = bDeltaVsTw == null ? "—"
      : bDeltaVsTw > 0.005 ? `Twitter by ${bDeltaVsTw.toFixed(2)}`
      : bDeltaVsTw < -0.005 ? `${meta.short} by ${Math.abs(bDeltaVsTw).toFixed(2)}`
      : "Tied";
    const sourceLinks = Object.entries(v.source_links || {}).map(([label, url]) =>
      `<a href="${esc(url)}">${esc(label)}</a>`
    ).join(" · ");
    return `
      <tr>
        <td><span class="cv-venue-cell" style="color:${meta.color}">${inlineGlyph(v.platform, 10, !v.is_exact)}${esc(meta.label)}</span></td>
        <td class="cv-q-cell">${esc(v.question)}${qNotes.length ? `<span class="cv-q-note">${esc(qNotes.join(" · "))}</span>` : ""}${sourceLinks ? `<span class="cv-q-note">${sourceLinks}</span>` : ""}</td>
        <td><span class="grade-tag ${gradeCls}">${esc(gradeLabelClean(v))}</span></td>
        <td class="num">${v.resolution_ts ? v.resolution_ts.slice(0, 10) : "—"} <span class="${v.outcome === 'YES' ? 'out-yes' : 'out-no'}">${v.outcome}</span></td>
        <td class="num">${esc(formatVolume(v))}</td>
        <td class="num" style="color:${meta.color};font-weight:600">${pct(pAt)}</td>
        <td class="num">${fmt(bAt, 3)}</td>
        <td class="num" style="${dColor}">${dText}</td>
      </tr>
    `;
  }).join("");

  const twRefRowHTML = `
    <tr class="tw-ref-row">
      <td><span class="cv-venue-cell" style="color:var(--twitter)">${inlineGlyph("twitter", 10)}Twitter (CA)</span></td>
      <td class="cv-q-cell">Community Archive pooled stance (${sigAt.nAuthors} ${sigAt.nAuthors === 1 ? "person" : "people"})</td>
      <td><span class="grade-tag">Tweets</span></td>
      <td class="num">${c.resolution_ts.slice(0, 10)} <span class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</span></td>
      <td class="num">${sigAt.nUsed} tweets</td>
      <td class="num" style="color:var(--twitter);font-weight:600">${pct(sigAt.p)}</td>
      <td class="num">${fmt(bTwAt, 3)}</td>
      <td class="num">—</td>
    </tr>
  `;

  // Filter & rank evidence stream (highest evidence contribution first so signal tweets surface immediately!)
  const activeCount = sampleTweets.filter(tw => !tweetExclusionReason(tw, scrubTs)).length;
  const echoCount = sampleTweets.filter(tw => tw.is_echo).length;
  const effFilter = (tweetFilter === "active" && activeCount === 0) ? "all" : tweetFilter;
  const twWeightAt = (tw) => {
    const excl = tweetExclusionReason(tw, scrubTs);
    if (excl) return -1;
    const ageDays = Math.max(0, (scrubTs - Date.parse(tw.created_at)) / 86400000);
    const ev = tw.rel * (tw.act_weight || 0) * (1 - 0.5 * (tw.cond || 0));
    return ev * Math.pow(2, -ageDays / PARAMS.halfLifeDays);
  };
  const stream = sampleTweets.filter(tw => {
    const excl = tweetExclusionReason(tw, scrubTs);
    if (effFilter === "active") return !excl;
    if (effFilter === "echo") return tw.is_echo;
    if (effFilter === "yes") return tw.direction > 0.1;
    if (effFilter === "no") return tw.direction < -0.1;
    return true;
  }).sort((a, b) => (twWeightAt(b) - twWeightAt(a)) || (b.rel - a.rel));

  const quoted = liveVenues.filter(({ v, pAt }) => v.is_exact && pAt != null);
  const mktNoun = quoted.length > 1 ? `the ${quoted.length} exact-match markets` : quoted[0]?.v.platform_label;
  const nearPrior = Math.abs(sigAt.p - 0.5) < 0.03;
  const verdictHtml = pConsAt == null
    ? `No fresh market quote was available on ${curDate}. The archive estimate was <strong>${pct0(sigAt.p)}</strong> from ${sigAt.nAuthors} contributing accounts.`
    : sigAt.nAuthors === 0
    ? `${daysLeft} days before the study endpoint, no archive tweets passed the active filter, so Twitter sat at 50/50 while ${esc(mktNoun)} priced it at <strong>${pct0(pConsAt)}</strong>.`
    : nearPrior
      ? `${daysLeft} days before the study endpoint, ${esc(mktNoun)} priced this at <strong>${pct0(pConsAt)}</strong> while ${sigAt.nAuthors} people in the archive left Twitter right near 50/50 (<strong>${pct0(sigAt.p)}</strong>). It resolved <strong>${c.outcome}</strong>.`
      : `${daysLeft} days before the study endpoint, ${sigAt.nAuthors} people in the archive leaned <strong>${sigAt.p > 0.5 ? "YES" : "NO"} (${pct0(sigAt.p)})</strong> while ${esc(mktNoun)} priced it at <strong>${pct0(pConsAt)}</strong> — against resolved <strong>${c.outcome}</strong>, ${bDiffAt > 0.005 ? `<strong style="color:var(--yes)">the archive tweets were closer</strong>` : bDiffAt < -0.005 ? `<strong style="color:var(--no)">markets were closer</strong>` : "they were virtually tied"}.`;

  const actLabel = (a) => ({
    own_forecast: "Forecast",
    primary_evidence: "Primary evidence",
    market_echo: "Market quote",
    commentary: "Commentary",
    joke_sarcasm: "Joke / sarcasm",
    other: "Unrelated / other",
  }[a] || a.replace(/_/g, " "));
  const exclLabel = (r) => ({
    "after t − 1h": "posted after t",
    "tier 2 reply": "reply without parent context",
    "below rel floor": "below relevance floor",
    "market echo": "quotes market odds",
    "non-echo": "not a market quote",
  }[r] || r);

  const streamHtml = stream.length ? stream.map(tw => {
    const excl = tweetExclusionReason(tw, scrubTs);
    const wPct = Math.abs(tw.direction) * 50;
    const left = tw.direction >= 0 ? 50 : 50 - wPct;
    const col = tw.direction >= 0 ? "var(--yes)" : "var(--no)";
    const tagParts = [
      esc(actLabel(tw.act)),
      tw.context_tier === 1 ? "Standalone" : "Reply (no parent)",
      `${Math.round(tw.rel * 100)}% relevant`,
    ];
    if (tw.is_echo) tagParts.push(`<span class="echo-tag">Quotes market</span>`);
    if (excl) tagParts.push(`<span class="excl-tag">Excluded: ${esc(exclLabel(excl))}</span>`);
    return `<div class="tw-item ${excl ? 'excluded' : ''} ${tw.tweet_id === hoveredTweetId ? 'hl' : ''}" data-tid="${esc(tw.tweet_id)}"><div class="tw-when"><strong>-${tw.days_before}d</strong>${tw.created_at.slice(0, 10)}</div><div class="tw-body">${tw.parent_text ? `<div class="tw-parent">In reply to: ${esc(tw.parent_text.slice(0, 160))}</div>` : ''}<p class="tw-text">${esc(tw.text.trim())}</p><a href="https://x.com/i/web/status/${encodeURIComponent(tw.tweet_id)}" target="_blank" rel="noopener noreferrer">${tw.username ? "@" + esc(tw.username) : "Original post"}</a><div class="tw-tags">${tagParts.join(" · ")}</div></div><div class="tw-gauge"><div class="gauge-bar"><div class="gauge-mid"></div><div class="gauge-fill" style="left:${left}%;width:${wPct}%;background:${col}"></div></div><span style="color:${col}">${signed(tw.direction, 2)} ${tw.direction >= 0 ? 'YES' : 'NO'}</span></div></div>`;
  }).join("") : `<p style="color:var(--ink-3);padding:1rem .4rem;font-size:.86rem">No tweets match this filter. Try switching to <em>Standalone + replies</em> above or scrubbing time forward.</p>`;

  el.innerHTML = `
    <h2 tabindex="-1">${esc(cleanTitle(c.title))}</h2>
    <div class="inspector-meta">
      <strong>${esc(DOMAIN_LABELS_JS[c.domain] || c.domain_label || c.domain)}</strong>
      <span class="sep">·</span>
      <span>Resolved <strong class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</strong> (${c.resolution_ts.slice(0, 10)})</span>
      <span class="sep">·</span>
      <span style="color:${c.is_clean_post_cutoff ? 'var(--twitter)' : 'var(--echo)'}">${cutoffLabel(c.is_clean_post_cutoff)}</span>
    </div>
    ${c.reviewed_yes_condition ? `<details class="formula-drawer"><summary>What counts as YES?</summary><p>${esc(c.reviewed_yes_condition)}</p></details>` : ""}
    <p class="prose-verdict">${verdictHtml}</p>

    <div class="timeline-stage">
      <div class="scrub-readout">
        <span class="clock" id="scrub-clock">As of ${curDate} (−${daysLeft}d before the study endpoint)</span>
        <label class="v-hint" for="sample-clock">Jump to checkpoint
          <select id="sample-clock" aria-label="Jump to checkpoint">
            <option value="" ${c.checkpoints.some(cp => Date.parse(cp.t) === scrubTs) ? "" : "selected"} disabled>Choose a checkpoint</option>
            ${c.checkpoints.map(cp => `<option value="${Date.parse(cp.t)}" ${Date.parse(cp.t) === scrubTs ? "selected" : ""}>${esc(cp.label)} · ${cp.t.slice(0, 10)}</option>`).join("")}
          </select>
        </label>
      </div>
      ${perCheckpoint ? `<p class="sample-caption">${sample ? `Archive sample from ${esc(sample.t.slice(0, 10))}. ${sample.retrieval_cutoff ? `The search stopped at ${esc(sample.retrieval_cutoff.slice(0, 16).replace("T", " "))} UTC. ` : ""}${sample.withheld_posts ? `The current public release withholds ${sample.withheld_posts} sampled posts. The interactive estimate uses the available posts. ` : ""}Post weights decay until the next sample.` : "Before the first sample, the archive estimate begins at 50%."} Drag the chart to change the date.</p>` : ""}
      <svg id="timeline-svg" data-testid="timeline-svg" role="img" aria-label="Forecasts and sampled post positions across time" viewBox="0 0 ${W} ${H}">
        <defs>
          <pattern id="fut-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="#D8D1C3" stroke-width="1.2" />
          </pattern>
        </defs>
        ${probGrid}
        <rect x="${cx.toFixed(1)}" y="${PT}" width="${Math.max(0, (W - PR) - cx).toFixed(1)}" height="${(RUG_BOT - PT).toFixed(1)}" fill="url(#fut-hatch)" opacity="0.55" />
        ${(W - PR) - cx > 54 ? `<text x="${(cx + 6).toFixed(1)}" y="${PT + 11}" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#635E55">future</text>` : ''}

        ${venueCurvesSVG}
        <path d="${allPath}" fill="none" stroke="#9A9386" stroke-width="1.3" stroke-dasharray="4 3" />
        <path d="${twPath}" fill="none" stroke="#0F5C54" stroke-width="2.5" />

        <line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${PT}" y2="${RUG_BOT}" stroke="#171715" stroke-width="1.2" stroke-dasharray="2 2" />
        ${cursorMarkersSVG}
        ${endLabelsSVG}

        <line x1="${PL}" x2="${W - PR}" y1="${yStance(0)}" y2="${yStance(0)}" stroke="#C5BEB0" stroke-width="1" />
        <text x="${PL - 8}" y="${RUG_TOP + 6}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#157347">+1</text>
        <text x="${PL - 8}" y="${yStance(0) + 3}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#635E55">0</text>
        <text x="${PL - 8}" y="${RUG_BOT}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#B42318">−1</text>
        <text x="${W - PR + 11}" y="${yStance(0) + 3}" font-size="10" fill="#635E55">Tweet stance</text>
        ${tweetDots}

        <text x="${PL}" y="${H - 8}" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${d0}</text>
        <text x="${(PL + W - PR) / 2}" y="${H - 8}" text-anchor="middle" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${dMid}</text>
        <text x="${W - PR}" y="${H - 8}" text-anchor="end" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${d1} (study endpoint)</text>
      </svg>
    </div>

    <div class="cv-section">
      <div class="cv-head">
        <h3>Platform-by-Platform Comparison (${curDate})</h3>
        <span class="cv-note">Solid lines = exact match${hasShifted ? " · Dotted (*) = slightly different deadline/threshold" : ""}</span>
      </div>
      <div class="cv-table-wrap">
        <table class="tufte" id="cross-venue-table" data-testid="cross-venue-table">
          <thead>
            <tr>
              <th>Venue</th>
              <th>Exact Question on Platform</th>
              <th>Match</th>
              <th class="num">Outcome</th>
              <th class="num">Volume</th>
              <th class="num">Price</th>
              <th class="num">Error</th>
              <th class="num">Closer</th>
            </tr>
          </thead>
          <tbody>${cvRowsHTML}${twRefRowHTML}</tbody>
        </table>
      </div>
    </div>

    <div class="evidence-head">
      <h3>Tweets Behind the Score (${activeCount} active of ${sampleTweets.length} retrieved)</h3>
      <div class="seg-group" id="tw-segs">
        <button class="seg ${effFilter === 'active' ? 'active' : ''}" data-tf="active">Active (${activeCount})</button>
        <button class="seg ${effFilter === 'all' ? 'active' : ''}" data-tf="all">All (${sampleTweets.length})</button>
        <button class="seg ${effFilter === 'yes' ? 'active' : ''}" data-tf="yes">YES</button>
        <button class="seg ${effFilter === 'no' ? 'active' : ''}" data-tf="no">NO</button>
        ${echoCount > 0 ? `<button class="seg ${effFilter === 'echo' ? 'active' : ''}" data-tf="echo">Market quotes (${echoCount})</button>` : ''}
      </div>
    </div>
    <div class="tweet-stream" id="tweet-stream">${streamHtml}</div>
  `;

  const streamEl = el.querySelector("#tweet-stream");
  if (streamEl && prevStreamScroll) streamEl.scrollTop = prevStreamScroll;

  document.getElementById("sample-clock").addEventListener("change", evt => {
    scrubTs = Number(evt.target.value);
    hoveredTweetId = null;
    renderInspector();
    document.getElementById("sample-clock").focus({preventScroll: true});
  });
  const svg = document.getElementById("timeline-svg");
  svg.addEventListener("pointerdown", (ev) => {
    if (ev.target.classList.contains("tweet-dot")) return;
    isScrubbing = true;
    scrubFromClientX(ev.clientX);
  });

  svg.querySelectorAll(".tweet-dot").forEach(dot => {
    dot.addEventListener("click", () => {
      hoveredTweetId = dot.dataset.tid;
      renderInspector();
      const row = document.querySelector(`.tw-item[data-tid="${CSS.escape(dot.dataset.tid)}"]`);
      if (row) row.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
  });
  el.querySelectorAll(".tw-item").forEach(row => {
    row.addEventListener("mouseenter", () => {
      const tid = row.dataset.tid;
      if (hoveredTweetId !== tid) {
        hoveredTweetId = tid;
        svg.querySelectorAll(".tweet-dot").forEach(d => {
          const m = d.dataset.tid === tid;
          d.setAttribute("r", m ? "6" : "3.6");
          if (m) d.setAttribute("opacity", "1");
        });
      }
    });
  });
  el.querySelectorAll("#tw-segs .seg").forEach(btn => {
    btn.addEventListener("click", () => { tweetFilter = btn.dataset.tf; renderInspector(); });
  });
}

function scrubFromClientX(clientX) {
  const svg = document.getElementById("timeline-svg");
  if (!svg || !activeTimelineGeom) return;
  const { W, PL, PR, tMin, spanMs } = activeTimelineGeom;
  const rect = svg.getBoundingClientRect();
  if (rect.width <= 0) return;
  const relX = ((clientX - rect.left) / rect.width) * W;
  const frac = Math.max(0, Math.min(1, (relX - PL) / (W - PL - PR)));
  scrubTs = tMin + frac * spanMs;
  renderInspector();
}

window.addEventListener("pointermove", (ev) => {
  if (isScrubbing) scrubFromClientX(ev.clientX);
});
window.addEventListener("pointerup", () => { isScrubbing = false; });

function breakdownRowHTML(name, evals, groupStart=false, glyphHtml="") {
  const trCls = groupStart ? ' class="group-start"' : "";
  if (!evals.length) {
    return `<tr${trCls}><td>${glyphHtml}${esc(name)}</td><td class="num">0</td><td class="num">0</td><td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td></tr>`;
  }
  const avgM = evals.reduce((a, e) => a + e.bMkt, 0) / evals.length;
  const avgT = evals.reduce((a, e) => a + e.bTw, 0) / evals.length;
  const avgD = avgM - avgT;
  const moved = evals.filter(e => Math.abs((e.pTw ?? 0.5) - 0.5) >= 0.05).length;
  const twW = evals.filter(e => e.bDiff > 0.005).length;
  const mW = evals.filter(e => e.bDiff < -0.005).length;
  const dStyle = avgD > 0.005 ? "color:var(--yes);font-weight:700" : avgD < -0.005 ? "color:var(--no);font-weight:700" : "";
  const closerStr = avgD > 0.005 ? `TW +${avgD.toFixed(2)}` : avgD < -0.005 ? `Mkt +${Math.abs(avgD).toFixed(2)}` : "Tied";
  return `<tr${trCls}><td>${glyphHtml}${esc(name)}</td><td class="num">${evals.length}</td><td class="num">${moved}</td><td class="num">${avgM.toFixed(3)}</td><td class="num">${avgT.toFixed(3)}</td><td class="num" style="${dStyle}">${closerStr}</td><td class="num">${twW} / ${mW}</td></tr>`;
}

function evalPlatformSlice(platKey) {
  const out = [];
  for (const c of CLAIMS) {
    const leg = c.venues.find(v => v.platform === platKey);
    if (!leg || !leg.is_exact || leg.outcome_consistent === false) continue;
    const pLeg = c.headline.venue_p ? c.headline.venue_p[platKey] : null;
    if (pLeg == null) continue;
    const base = evalClaimHeadline(c);
    const bMkt = Math.pow(pLeg - c.y, 2);
    out.push({
      bMkt,
      bTw: base.bTw,
      bDiff: bMkt - base.bTw,
      pTw: base.pTw,
      nAuthors: base.nAuthors,
    });
  }
  return out;
}

function renderAppendix() {
  const rows = [];
  rows.push(breakdownRowHTML(`All ${CLAIMS.length} questions`, CLAIMS.map(evalClaimHeadline), false));
  rows.push(breakdownRowHTML("Multi-venue matched (2–3 markets)", CLAIMS.filter(c => c.n_venues >= 2).map(evalClaimHeadline), false));
  rows.push(breakdownRowHTML(cutoffLabel(true), CLAIMS.filter(c => c.is_clean_post_cutoff).map(evalClaimHeadline), false));

  SEVEN_DOMAINS.forEach((d, idx) => {
    rows.push(breakdownRowHTML(
      d.label,
      CLAIMS.filter(c => c.domain === d.key).map(evalClaimHeadline),
      idx === 0
    ));
  });

  ["polymarket", "kalshi", "manifold"].forEach((p, idx) => {
    rows.push(breakdownRowHTML(
      PLAT[p].label,
      evalPlatformSlice(p),
      idx === 0,
      inlineGlyph(p, 9) + " "
    ));
  });

  document.querySelector("#table-breakdown tbody").innerHTML = rows.join("");

  const controlCopy = {
    physical_truncation: {
      name: "Future-data cutoff test",
      desc: "Checks whether deleting tweets after the checkpoint changes the score on the sampled question.",
    },
    negation_flip: {
      name: "Negation-symmetry test",
      desc: "Compares the scores for the original and reversed questions. A difference above 0.05 is flagged.",
    },
  };
  const ct = document.querySelector("#table-controls tbody");
  ct.innerHTML = (DATA.controls || []).map(c => {
    const info = controlCopy[c.control_name] || { name: c.control_name, desc: c.threshold_desc };
    return `
      <tr>
        <td><strong>${esc(info.name)}</strong></td>
        <td class="${c.passed ? 'status-pass' : 'status-flag'}">${c.passed ? 'PASS' : 'FLAGGED'}</td>
        <td class="num">${fmt(c.observed_value, 4)}</td>
        <td>${esc(info.desc)}</td>
      </tr>
    `;
  }).join("");


  const negation = DATA.controls?.find(test => test.control_name === "negation_flip");
  document.getElementById("caveats-list").innerHTML = `
    ${negation && !negation.passed ? `<li><strong>Reversing the question.</strong> Reversing the wording should reverse the stance score. Across ${esc(negation.details?.n ?? "the sampled")} posts in the check, the largest absolute sum of the original and reversed scores was ${fmt(negation.observed_value, 4)}, above the 0.05 tolerance.</li>` : ""}
    <li><strong>Archive coverage.</strong> These forecasts draw on posts from people who contributed to the Community Archive.${archiveCutoff ? " The recorded cutoff for this scored study was " + archiveCutoff + "." : ""} The coverage counts above show how many questions had a contributing author.</li>
    ${S.cohort_mode === "reviewed_shared" ? "<li><strong>Question selection.</strong> The study includes reviewed market questions. Shared questions were ranked by venue coverage and within-venue volume percentile. Archive discussion also informed question selection.</li>" : ""}
    <li><strong>Study endpoint.</strong> The study ends at the earlier of the anchor market's resolution or the first recorded time its YES price stayed at or above 97% or at or below 3% through resolution. The seven-day comparison uses the week before this endpoint.</li>
    <li><strong>Market prices.</strong> ${S.cohort_mode === "reviewed_shared" ? "The market estimate averages available exact or polarity-reversed prices with a substantive update in the preceding seven days. Some separately traded contracts copy or link to a market on another venue, and may use that market to settle. Each pair counts as one question." : "The live discovery sample groups resolved markets by domain and checks counterpart wording, deadlines, and rules."} For reversed questions, the YES price is <code>1 − p</code>. Dotted lines show markets with different deadlines that are left out of the average.</li>
    <li><strong>Archive search.</strong> The archive search combines terms in post text, matching URLs, and linked conversations${S.semantic_search ? ", with semantic neighbors" : ""}. ${S.sampling_scheme === "per_checkpoint" || CLAIMS.some(c => c.checkpoints.some(cp => Array.isArray(cp.tweets))) ? `At each priced checkpoint the search samples up to ${S.max_tweets_per_checkpoint ?? S.max_tweets_per_claim ?? 28} posts across ${S.bin_width_days ? S.bin_width_days + "-day " : ""}windows in the preceding year. Posts must be at least one hour old. Between checkpoints the chart carries the latest sample forward and reduces the weight of older posts.` : `Each question has a retrospective sample of up to ${S.max_tweets_per_claim ?? 28} posts across ${S.bin_width_days ? S.bin_width_days + "-day " : ""}windows in the year before its final checkpoint. Earlier estimates replay that sample using only posts at least one hour old.`} ${S.relevance_gate ? "A first-pass relevance filter runs before stance scoring." : "Sampled posts go directly to stance scoring."}</li>
    <li><strong>Scorer release.</strong> The pinned model, <code>${esc(S.jev_model)}</code>, supplied the stance estimates${releaseDate ? " (model released " + releaseDate + ")" : ""}. Earlier outcomes could have been in its training data. The scoring rule caps each author's vote and ignores likes and follower counts.</li>
  `;
}

function updateAll() {
  renderRailLegend();
  renderTangleBar();
  renderFilterBars();
  renderClaimList();
  renderInspector();
  renderAppendix();
}

function openQuestionGroup(link) {
  filterDom = link?.dataset.studyDomain || "all";
  filterPlat = link?.dataset.studyVenue || "all";
  studySlice = link?.dataset.studySample ? {clock: link.dataset.studySample, venue: link.dataset.studyVenue} : null;
  document.getElementById("search-input").value = searchQ = "";
  renderFilterBars();
  renderClaimList();
  renderInspector();
}
document.getElementById("study-slice-note").querySelector("button").onclick = () => openQuestionGroup();
document.querySelectorAll('a[href="#questions"]').forEach(link => {
  link.addEventListener("click", () => openQuestionGroup(link));
});

document.getElementById("search-input").addEventListener("input", (e) => {
  searchQ = e.target.value.trim().toLowerCase();
  renderFilterBars();
  renderClaimList();
  renderInspector();
});

document.getElementById("claim-list").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const arr = visibleClaims();
  const idx = arr.findIndex(c => c.id === selectedId);
  if (idx < 0) return;
  const next = e.key === "ArrowDown" ? Math.min(arr.length - 1, idx + 1) : Math.max(0, idx - 1);
  if (next !== idx) {
    e.preventDefault();
    selectedId = arr[next].id;
    scrubTs = null;
    hoveredTweetId = null;
    renderClaimList();
    renderInspector();
    document.querySelector(".claim-row.selected")?.focus();
  }
});

updateAll();
</script>
<script src="vendor/d3.min.js"></script>
<script src="vendor/plot.umd.min.js"></script>
<script>__HERO_JS__</script>
</body>
</html>
"""
