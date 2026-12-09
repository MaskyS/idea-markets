"""Search audit pages: a selectable sample of the keyword search before and after its cutoff.

Each page belongs to one question. Its breadcrumb and links lead back to that question on the
Questions page when the current study includes it, otherwise to the earlier study. The page
calls the cutoff "the comparison date": the date the tweet consensus is compared with markets.
"""

import hashlib
import re
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from html import escape
from urllib.parse import urlencode

from idea_markets.report.site_shell import page

CHANNEL_NAMES = {
    "primary": ("search", "Posts the search found"),
    "supplemental": ("subject", "Posts found for this name"),
    "election": ("election", "Posts found for this election"),
}
# A topic tag some market titles carry after the question mark, such as "(Bans)".
TRAILING_TAG = re.compile(r"\?\s*\([^()]*\)\s*$")


def audit_filename(claim_id, *, channel="primary"):
    digest = hashlib.sha256(claim_id.encode()).hexdigest()[:16]
    return f"{CHANNEL_NAMES[channel][0]}-{digest}.html"


def question_link(claim_id: str, current_ids: Collection[str]) -> str:
    """Where a question lives: the Questions page for the current study, else the earlier study."""
    if claim_id in current_ids:
        return "questions.html?" + urlencode({"q": claim_id})
    return "previous-study.html?" + urlencode({"claim": claim_id})


def _when(value: str, *, clock: bool = False) -> str:
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return escape(value)
    if moment.tzinfo:
        moment = moment.astimezone(UTC)
    label = f"{moment:%B} {moment.day}, {moment.year}"
    if clock:
        label += f", {moment:%H:%M} UTC"
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ" if moment.tzinfo else "%Y-%m-%dT%H:%M:%S")
    return f'<time datetime="{stamp}">{label}</time>'


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _moment(value: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


def clean_title(title: str) -> str:
    """The question without a trailing topic tag: "Will X? (Bans)" -> "Will X?"."""
    return TRAILING_TAG.sub("?", title).strip() or title


def _share_bar(matched: int, reached: int, later: int) -> str:
    """Matches by and after the comparison date as one bar, split by whether they were scored."""
    parts = [
        ("scored", reached, f"{reached:,} scored"),
        ("unscored", matched - reached, f"{matched - reached:,} not scored"),
        ("after", later, f"{later:,} after the comparison date"),
    ]
    parts = [p for p in parts if p[1] > 0]
    total = sum(n for _, n, _ in parts)
    if not total:
        return ""
    summary = (
        f"{_plural(matched, 'post')} matched by the comparison date, {reached:,} of them scored; "
        f"{later:,} more after it, through the market's close."
    )
    cells, labels = [], []
    for i, (key, n, text) in enumerate(parts):
        width = 100 * n / total
        cells.append(f'<i class="au-seg au-{key}" style="flex-basis:{width:.3f}%"></i>')
        align = "end" if i == len(parts) - 1 and i > 0 else "start"
        labels.append(
            f'<span class="au-lab au-{key}" style="flex-basis:{width:.3f}%" data-align="{align}">'
            f"<b>{text.split(' ', 1)[0]}</b> {text.split(' ', 1)[1]}</span>"
        )
    return (
        f'<figure class="au-bar"><figcaption class="au-sr">{summary}</figcaption>'
        f'<div class="au-labels" aria-hidden="true">{"".join(labels)}</div>'
        f'<div class="au-track" aria-hidden="true">{"".join(cells)}</div></figure>'
    )


def _date_strip(start: str, cutoff: str, close: str) -> str:
    """The search window and the period after it, drawn to scale."""
    a, b, c = _moment(start), _moment(cutoff), _moment(close)
    if not (a and b and c) or not (a < b <= c):
        return (
            f'<p class="au-window">Search window {_when(start)} to {_when(cutoff, clock=True)}. '
            f"Posts after that, through {_when(close)}, did not count.</p>"
        )
    span = (c - a).total_seconds()
    before = 100 * (b - a).total_seconds() / span
    cut_side = "end" if before > 60 else "start"
    return (
        '<figure class="au-strip">'
        f'<figcaption class="au-sr">The search covered {_when(start)} to '
        f"{_when(cutoff, clock=True)}. Posts written after that, through {_when(close)}, are "
        "listed separately and did not count toward the tweet consensus.</figcaption>"
        f'<div class="au-strip-top" aria-hidden="true"><span class="au-strip-cut" '
        f'style="left:{before:.3f}%" data-align="{cut_side}">{_when(cutoff, clock=True)}'
        "<small>comparison date</small></span></div>"
        '<div class="au-strip-line" aria-hidden="true">'
        f'<i class="au-strip-in" style="flex-basis:{before:.3f}%"><span>search window</span></i>'
        f'<i class="au-strip-out" style="flex-basis:{100 - before:.3f}%"></i></div>'
        '<div class="au-strip-ends" aria-hidden="true">'
        f"<span>{_when(start)}<small>search starts</small></span>"
        f"<span>{_when(close)}<small>market closes</small></span></div></figure>"
    )


def render_matches(
    claim,
    posts,
    names,
    eligible,
    *,
    channel="primary",
    current_ids: Collection[str] = frozenset(),
    scorer: Mapping | None = None,
):
    audit = claim["search_audit"] if channel == "primary" else claim["search_audit"][channel]
    retrieval = claim["retrieval"]
    supplemental_ids = set(retrieval.get("supplemental_ids", []))
    election_ids = set(retrieval.get("election_ids", []))
    directional_ids = set(retrieval.get("directional_overflow_ids", []))
    description = "Posts by Community Archive accounts that matched this question's search terms."
    query_details = ""
    if channel == "election":
        description = (
            "Posts that matched the extra search for this election. A post can also match the "
            "main search terms."
        )
        query = retrieval["election_query"]
        groups = query["concepts"][: query["required_count"]]
        terms = " AND ".join("(" + " / ".join(escape(w) for w in group) + ")" for group in groups)
        priority = escape(query.get("priority_pattern", ""))
        query_details = (
            '<details class="au-query"><summary>Election search terms</summary>'
            f"<p><code>{terms}</code></p><p>A post that uses wording that takes a side, matched by "
            f"this pattern, can also qualify:</p><p><code>{priority}</code></p></details>"
        )
    elif channel == "supplemental":
        aliases = " / ".join(retrieval["supplemental_query"]["concepts"][0])
        description = (
            f"Posts that matched the extra search for {escape(aliases)}. A post can also match the "
            "main search terms."
        )
        if retrieval.get("supplemental_subject") == "named institution":
            description += (
                " These are raw text matches. Before scoring, a short name such as BOJ had to be in "
                "capitals or near financial terms, to rule out unrelated uses."
            )
    scored = {t["tweet_id"] for t in claim["tweets"]}
    contributing = set(claim["headline"]["contributing_ids"])
    cards = []
    for phase in ("before", "after"):
        for record in sorted(
            audit[phase]["sample"], key=lambda r: (r["created_at"], r["tweet_id"])
        ):
            tid = record["tweet_id"]
            post = posts.get(tid)
            if not post or post[0] != record["account_id"] or post[0] not in eligible:
                continue
            author, body = post[:2]
            if hashlib.sha256(body.encode()).hexdigest() != record["sha256"]:
                continue
            handle = names.get(author)
            byline = "@" + handle if handle else "Original post"
            status = (
                "contributed" if tid in contributing else "scored" if tid in scored else "unscored"
            )
            label = {
                "contributed": "Counted in the tweet consensus at the comparison date",
                "scored": "Scored",
                "unscored": "Not scored",
            }[status]
            if tid in supplemental_ids:
                label += " · found by the name search"
            if tid in directional_ids:
                label += " · extra match on wording that takes a side"
            elif tid in election_ids:
                label += " · found by the election search"
            if phase == "after":
                label = "Written after the comparison date"
            url = "https://x.com/i/status/" + tid
            cards.append(
                f'<article class="au-post" data-period="{phase}" data-status="{status}"><header>'
                f'<a href="{escape(url)}">{escape(byline)}</a>{_when(record["created_at"])}</header>'
                f"<p>{escape(body)}</p><small>{label}</small></article>"
            )
    before, after = audit["before"], audit["after"]
    title = clean_title(claim["title"])
    current = claim["id"] in current_ids
    back = question_link(claim["id"], current_ids)
    crumb_name = CHANNEL_NAMES[channel][1]
    found_title = {
        "primary": "What the search found",
        "supplemental": "What the name search found",
        "election": "What the election search found",
    }[channel]
    if current:
        breadcrumb = [("Questions", "questions.html"), (title, back), (crumb_name, None)]
        origin = (
            '<p class="pg-meta">This search ran for the earlier study. The counts are from that '
            f'run. <a href="{escape(question_link(claim["id"], ()))}">See it in the earlier '
            "study</a></p>"
        )
    else:
        breadcrumb = [("Earlier study", "previous-study.html"), (title, back), (crumb_name, None)]
        origin = ""
    matched, reached, later = before["matches"], before["scored"], after["matches"]
    body = f"""
<div class="au">
  <header class="pg-head">
    <h1>{escape(title)}</h1>
    <p class="pg-lede">{description} Posts found by meaning-based search also reached the model;
    they aren't listed here. Matches include news, jokes and advocacy as well as forecasts.</p>
    {origin}
  </header>
  <section class="au-sec" aria-labelledby="au-found">
    <h2 id="au-found">{found_title}</h2>
    {_share_bar(matched, reached, later)}
    {_date_strip(audit["start"], audit["cutoff"], audit["close"])}
    {query_details}
  </section>
  <section class="au-sec" aria-labelledby="au-posts">
    <h2 id="au-posts">Matching posts</h2>
    <form class="au-filters" role="search" onsubmit="return false">
      <label>Period<select id="period"><option value="before">Before the comparison date</option>
      <option value="after">After the comparison date</option></select></label>
      <label>Show<select id="selection"><option value="">All matches</option>
      <option value="unscored">Not scored</option><option value="scored">Scored</option>
      <option value="contributed">Counted in the tweet consensus</option></select></label>
      <label>Find in these posts<input id="find" type="search"></label>
    </form>
    <p id="count" class="au-count" aria-live="polite" data-before="{matched}"
    data-after="{later}"></p>
    <div class="au-list">{"".join(cards)}</div>
  </section>
</div>"""
    page_name = CHANNEL_NAMES[channel][1]
    return page(
        title=f"{page_name}: {title}",
        description=(
            f'Posts that matched the search for "{title}", before and after its comparison date.'
        ),
        body=body,
        css=AUDIT_CSS,
        js=AUDIT_JS,
        active="questions" if current else None,
        breadcrumb=breadcrumb,
        scorer=scorer,
        path=audit_filename(claim["id"], channel=channel),
        robots="noindex,follow",
    )


AUDIT_CSS = r"""
.au { max-width: 860px; }
.au-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.au-sec { padding: 1.75rem 0 .5rem; border-top: 1px solid var(--rule); margin-top: 1rem; }
.au h2 { font-family: var(--sans); font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0 0 1rem; }
.au p { max-width: 68ch; }

.au-bar { margin: 0 0 1.75rem; }
.au-labels { display: flex; font-size: var(--fs-sm); color: var(--ink-2); margin-bottom: .4rem; line-height: 1.3; }
.au-lab { display: flex; gap: .3rem; flex-grow: 0; flex-shrink: 0; min-width: 0; white-space: nowrap; }
.au-lab[data-align="end"] { justify-content: flex-end; }
.au-lab b { font-weight: 700; color: var(--ink); }
.au-lab.au-scored, .au-lab.au-scored b { color: var(--tc); }
.au-track { display: flex; height: 12px; }
.au-seg { display: block; height: 100%; flex-grow: 0; flex-shrink: 0; }
.au-seg + .au-seg { border-left: 2px solid var(--paper); }
.au-seg.au-scored { background: var(--tc); }
.au-seg.au-unscored { background: var(--tc-tint); box-shadow: inset 0 0 0 1px #C9DCD8; }
.au-seg.au-after {
  background: repeating-linear-gradient(135deg, var(--rule) 0 3px, var(--paper) 3px 6px);
  box-shadow: inset 0 0 0 1px var(--rule); border-left-width: 4px;
}

.au-strip { margin: 0 0 1.5rem; font-size: var(--fs-sm); color: var(--ink); }
.au-strip small { display: block; font-size: var(--fs-xs); color: var(--ink-3); }
.au-strip-top { position: relative; height: 2.6rem; }
.au-strip-cut { position: absolute; bottom: .45rem; white-space: nowrap; line-height: 1.3; }
.au-strip-cut[data-align="end"] { transform: translateX(-100%); text-align: right; }
.au-strip-line { display: flex; align-items: center; height: 14px; }
.au-strip-line i { display: block; font-style: normal; flex-grow: 0; flex-shrink: 0; }
.au-strip-in { position: relative; border-top: 3px solid var(--ink-2); }
.au-strip-in::before, .au-strip-in::after {
  content: ""; position: absolute; top: -8.5px; height: 14px; border-left: 2px solid var(--ink);
}
.au-strip-in::before { left: 0; }
.au-strip-in::after { right: -1px; }
.au-strip-in span { position: absolute; left: .5rem; top: .35rem; font-size: var(--fs-xs); color: var(--ink-3); }
.au-strip-out { border-top: 2px dashed var(--rule-strong); }
.au-strip-ends { display: flex; justify-content: space-between; gap: 1rem; margin-top: 1.4rem; line-height: 1.3; }
.au-strip-ends span:last-child { text-align: right; }
.au-window { font-size: var(--fs-sm); color: var(--ink-2); }

.au-query { margin: .5rem 0 1rem; font-size: var(--fs-sm); color: var(--ink-2); }
.au-query summary { cursor: pointer; width: fit-content; }
.au-query code { font-family: var(--mono); font-size: var(--fs-xs); overflow-wrap: anywhere; white-space: pre-wrap; }
.au-filters { display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; align-items: end; margin: 0 0 .5rem; }
.au-filters label { display: grid; gap: .25rem; font-size: var(--fs-sm); font-weight: 600; color: var(--ink-2); }
.au-filters select, .au-filters input {
  font: inherit; font-weight: 400; font-size: var(--fs-sm); color: var(--ink); background: var(--paper);
  border: 1px solid var(--rule-strong); border-radius: 6px; padding: .4rem .55rem; min-width: 12rem;
}
.au-count { font-size: var(--fs-sm); color: var(--ink-3); margin: .5rem 0; }
.au-post { padding: .9rem 0; border-top: 1px solid var(--rule); }
.au-post header { display: flex; gap: .75rem; align-items: baseline; flex-wrap: wrap; font-size: var(--fs-sm); }
.au-post header a { font-weight: 600; color: var(--ink); }
.au-post time { color: var(--ink-3); }
.au-post p { white-space: pre-wrap; overflow-wrap: anywhere; margin: .35rem 0; }
.au-post small { font-size: var(--fs-xs); color: var(--ink-3); }
.au-post[data-status="contributed"] small { color: var(--tc); font-weight: 600; }
"""

AUDIT_JS = r"""
const period = document.querySelector("#period"), selection = document.querySelector("#selection");
const find = document.querySelector("#find"), count = document.querySelector("#count");
const cards = [...document.querySelectorAll(".au-post")];
function update() {
  let n = 0;
  selection.disabled = period.value === "after";
  const filter = selection.disabled ? "" : selection.value;
  const needle = find.value.trim().toLowerCase();
  for (const card of cards) {
    const status = card.dataset.status;
    const selected = !filter || status === filter || (filter === "scored" && status === "contributed");
    card.hidden = !(card.dataset.period === period.value && selected && card.textContent.toLowerCase().includes(needle));
    if (!card.hidden) n++;
  }
  // With no filter, say how many of the period's matches the list holds.
  const total = Number(count.dataset[period.value]) || 0;
  const unfiltered = !filter && !needle;
  count.textContent = unfiltered && total > n
    ? `Showing ${n.toLocaleString()} of ${total.toLocaleString()} matches`
    : n.toLocaleString() + (n === 1 ? " post shown" : " posts shown");
}
for (const field of [period, selection, find]) field.addEventListener("input", update);
update();
"""
