# Design system: Community Archive × prediction markets

The published site compares prediction-market prices with the **tweet consensus**. That's a
probability pooled from posts by accounts that opted in to Community Archive. These rules
apply to every page the build writes. Tokens live in `src/idea_markets/report/tokens.py`.

## Reader and register

- The reader is a curious member of the public, so plain language comes first. Method details
  go on the Method page, one link away.
- Use a calm, factual register. Titles name what the page or chart shows. Don't write
  headlines that frame a race, or anything sensational.
- Every published figure comes from the build pipeline (`study_results` and its blocks).
  Pages lay figures out and never recompute them. All sections use one tie rule (`TIE_EPS`)
  and one side rule: a source "leaned the right way" when it put more than 50% on what
  actually happened.

## Pages

| Page | File | Contents |
|---|---|---|
| Study | `index.html` | Title, summary, the two synthesis charts, accuracy over time, calibration, results by topic and venue |
| Questions | `questions.html` | The question list (sortable) and the question view (chart, resolution, posts, venues) |
| Open questions | `open.html` | Current market prices next to the tweet consensus for unresolved contracts |
| Method | `method.html` | How the tweet consensus is built, its settings (the study's and the open snapshot's), when sources are compared, calibration and skill against always guessing 50%, robustness to settings, before and after the model's release, checks, data notes, the AI model |
| Search audits | `search-*.html`, `election-*.html`, `subject-*.html` | Belong to a question. The breadcrumb leads back to it. |
| Earlier study | `previous-study.html` | The 70-question study, kept as published in its original design, with a banner pointing to the current study |

Every page uses one shell:
- a masthead ("Community Archive / Prediction markets")
- navigation: Study · Questions · Open questions · Method · Download data
- a breadcrumb on child pages
- a footer naming the pinned scorer

## Colour

Colour encodes the source and nothing else:
- Markets are ink (`--market`).
- The tweet consensus is teal (`--tc`, tint `--tc-tint`).
- Venues each have a brand-adjacent hue, a shape and a label: Polymarket blue ●
  (`--venue-1`), Kalshi green ▲ (`--venue-2`), Manifold violet ■ (`--venue-3`). The shades
  are dark enough for text on white. Line-end labels and venue names take the venue's
  colour. The owner chose these over a colour-blind-safe palette, so shape and label stay
  mandatory alongside colour.
- Small official venue logos may sit beside venue names in tables and lists, never inside
  charts, and only within each venue's brand terms.
- Outcomes are written out ("Resolved YES"). Never green and red.
- "Closer" and "better" verdicts are words with neutral weight, not colours.
- Status is a small drawn icon plus text. `--flag` may accent a flagged item.

## Type

- Petrona 600 is for page titles (`h1`) only.
- Manrope is for everything else: headings, text, labels and all numbers, with tabular
  figures.
- IBM Plex Mono is for identifiers only, such as the scorer name or a contract ID. Never use
  it for numbers or headings.
- Scale: `--fs-xs` 12 · `--fs-sm` 14 · body 15 · `--fs-md` 16 · `--fs-lg` 20 · `--fs-xl` 28 ·
  `--fs-2xl` 36 px. Don't use other sizes.
- Weights are 400, 600 and 700. Headings are sentence case. Running text stays under 75
  characters per line.

## Charts

- **Library.** Observable Plot (vendored under `site/vendor`) draws charts. A small D3 layer
  may own a draggable or keyboard-driven date marker.
- **Labelling.**
  - Label lines and marks directly; don't add a separate legend.
  - Every label shows the value at the moment the chart is showing. Never mix an end value
    with a value at another date.
  - Probability axes are fixed at 0–100%.
- **Encoding.**
  - Comparisons of accuracy use **chance given to what actually happened**: further right or
    higher means closer to the outcome.
  - A single question's history uses chance of YES over time, with the outcome marked.
- **Uncertainty and counts.** Show n wherever a figure is an average. Draw intervals when
  the pipeline supplies them. Grey out groups with fewer than 5 questions.
- **Interaction.**
  - On a time series, hovering (and the arrow keys) moves the "as of" date.
  - Values, labels and the sentence above the chart follow that date.
  - Everything after it is dimmed.
- **Resolution.** Draw a diamond at 0% or 100% on the resolution date, labelled "Resolved
  YES" or "Resolved NO".
- **Inputs around a pooled estimate.** Show the pooled line, with its inputs as faint
  same-hue marks sized by weight. Hovering an input highlights it in the posts table.

## Copy

- **Names.**
  - Call the pooled probability "the tweet consensus". Never "archive estimate", "Twitter",
    "TW" or "archive tweets".
  - Call the inputs "posts". Call the outcome "what actually happened".
- **Plain words for jargon.**
  - Not "T-7d", "study endpoint" or "−7.0d": say "a week before the outcome became clear".
  - Not "checkpoint": say "as of <date>".
  - Not "stance": say "leans YES/NO".
  - Not "canonical claim": say "question".
  - Not "exact/primary match": say "same rules" or "similar rules".
- **Don't explain what a chart or number already shows.** Don't announce interactions ("Drag
  the chart to…"); make them discoverable instead.
- **Cut filler and hedges.** Correct plurals, and write numbers as digits.
- **Method goes on the Method page.** Results pages state results.

## Module contracts

- `tokens.TOKENS_CSS` is included once per page, first.
- Page renderers return fragments plus their CSS and JS. `report/pages.py` wraps them in the
  shell and writes the files.
- `study_overview.render_study_overview(results, summary, open_snapshot=None)` returns the Study page body. It
  exports `OVERVIEW_CSS` and `HERO_JS`.
- `shared_explorer.render_questions_parts(payload)` returns
  `{"html", "css", "js", "data_json"}` for the Questions page. Every price the dated readout
  shows is an exact as-of value computed in Python at a landing date: each whole day since
  the market opened, the checked dates and the clear and resolution events. Hover, clicks
  and keys snap to landing dates; the drawn line may be thinned, but the readout never reads
  from it.
- `open_questions.render_open_questions(snapshot)` returns the Open questions body. It exports
  `OPEN_QUESTIONS_CSS`.
- `method.render_method(results, summary, controls=, open_snapshot=)` returns the Method page
  body, with every chart's data in `#method-data`. It exports `METHOD_CSS` and `METHOD_JS`.
