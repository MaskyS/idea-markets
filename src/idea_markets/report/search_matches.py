"""Search audit pages: a selectable sample of the keyword search before and after its cutoff.

Each page belongs to one question. Its breadcrumb and links lead back to that question on the
Questions page when the current study includes it, otherwise to the earlier study.
"""

import hashlib
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from html import escape
from urllib.parse import urlencode

from idea_markets.report.site_shell import page

CHANNEL_NAMES = {
    "primary": ("search", "Search audit"),
    "supplemental": ("subject", "Name search audit"),
    "election": ("election", "Election search audit"),
}
SHOWN_LIMIT = 384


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
                label = "Written after the cutoff"
            url = "https://x.com/i/status/" + tid
            cards.append(
                f'<article class="au-post" data-period="{phase}" data-status="{status}"><header>'
                f'<a href="{escape(url)}">{escape(byline)}</a>{_when(record["created_at"])}</header>'
                f"<p>{escape(body)}</p><small>{label}</small></article>"
            )
    before, after = audit["before"], audit["after"]
    title = claim["title"]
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
            '<p class="pg-meta">These counts come from the earlier study, which also included this '
            f'question. <a href="{escape(question_link(claim["id"], ()))}">See it in the earlier '
            "study</a></p>"
        )
    else:
        breadcrumb = [("Earlier study", "previous-study.html"), (title, back), (crumb_name, None)]
        origin = ""
    matched, reached, later = before["matches"], before["scored"], after["matches"]
    share = 100 * reached / matched if matched else 0
    bar = ""
    if matched:
        caption = f"{reached:,} of {matched:,} matches by the cutoff were scored ({round(share)}%)."
        bar = (
            f'<figure class="au-bar"><div class="au-track" role="img" aria-label="{caption}">'
            f'<i style="width:{share:.2f}%"></i></div><figcaption>{caption}</figcaption></figure>'
        )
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
    <ul class="au-stats">
      <li><b>{_plural(matched, "post")}</b> matched by the cutoff</li>
      <li><b>{reached:,}</b> of them scored</li>
      <li><b>{later:,}</b> more matched after the cutoff, through the market's close</li>
    </ul>
    {bar}
    <p>The search covered {_when(audit["start"])} to {_when(audit["cutoff"], clock=True)}. Posts
    written after that are listed separately, through {_when(audit["close"])}, and did not count
    toward the tweet consensus.</p>
    {query_details}
  </section>
  <section class="au-sec" aria-labelledby="au-posts">
    <h2 id="au-posts">Matching posts</h2>
    <p class="au-note">Each period lists every match up to {SHOWN_LIMIT}. Larger sets show a fixed
    sample chosen by post ID. Only posts whose public text is unchanged appear.</p>
    <form class="au-filters" role="search" onsubmit="return false">
      <label>Period<select id="period"><option value="before">Written by the cutoff</option>
      <option value="after">Written after the cutoff</option></select></label>
      <label>Show<select id="selection"><option value="">All matches</option>
      <option value="unscored">Not scored</option><option value="scored">Scored</option>
      <option value="contributed">Counted in the tweet consensus</option></select></label>
      <label>Find in these posts<input id="find" type="search"></label>
    </form>
    <p id="count" class="au-count" aria-live="polite"></p>
    <div class="au-list">{"".join(cards)}</div>
  </section>
</div>"""
    page_name = CHANNEL_NAMES[channel][1]
    return page(
        title=f"{page_name}: {title}",
        description=f"Posts that matched the search for “{title}”, before and after its cutoff.",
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
.au-sec { padding: 1.75rem 0 .5rem; border-top: 1px solid var(--rule); margin-top: 1rem; }
.au h2 { font-family: var(--sans); font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0 0 .75rem; }
.au p { max-width: 68ch; }
.au-stats { list-style: none; margin: 0 0 1rem; padding: 0; display: flex; flex-wrap: wrap; gap: .25rem 2rem; color: var(--ink-2); }
.au-stats b { color: var(--ink); font-weight: 700; }
.au-bar { margin: 0 0 1.25rem; max-width: 30rem; }
.au-track { height: 8px; background: var(--rule); border-radius: 4px; overflow: hidden; }
.au-track i { display: block; height: 100%; background: var(--tc); }
.au-bar figcaption { font-size: var(--fs-sm); color: var(--ink-3); margin-top: .35rem; }
.au-query { margin: .5rem 0 1rem; font-size: var(--fs-sm); color: var(--ink-2); }
.au-query summary { cursor: pointer; width: fit-content; }
.au-query code { font-family: var(--mono); font-size: var(--fs-xs); overflow-wrap: anywhere; white-space: pre-wrap; }
.au-note { font-size: var(--fs-sm); color: var(--ink-3); }
.au-filters { display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; align-items: end; margin: 1rem 0 .5rem; }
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
const find = document.querySelector("#find");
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
  document.querySelector("#count").textContent = n + (n === 1 ? " post shown" : " posts shown");
}
for (const field of [period, selection, find]) field.addEventListener("input", update);
update();
"""
