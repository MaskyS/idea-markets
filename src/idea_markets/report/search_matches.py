"""Render a selectable sample from the lexical search before and after its cutoff."""

import hashlib
from html import escape
from urllib.parse import urlencode


def audit_filename(claim_id, *, channel="primary"):
    digest = hashlib.sha256(claim_id.encode()).hexdigest()[:16]
    prefix = {"primary": "search", "supplemental": "subject", "election": "election"}[channel]
    return f"{prefix}-{digest}.html"


def render_matches(claim, posts, names, eligible, *, channel="primary"):
    audit = claim["search_audit"] if channel == "primary" else claim["search_audit"][channel]
    retrieval = claim["retrieval"]
    supplemental_ids = set(retrieval.get("supplemental_ids", []))
    election_ids = set(retrieval.get("election_ids", []))
    directional_ids = set(retrieval.get("directional_overflow_ids", []))
    description = "These posts matched the original lexical query."
    query_details = ""
    if channel == "election":
        description = ("These posts matched the additional query for this electoral contest. "
                       "A post can also match the original query.")
        query = retrieval["election_query"]
        groups = query["concepts"][:query["required_count"]]
        terms = " AND ".join("(" + " / ".join(escape(w) for w in group) + ")" for group in groups)
        priority = escape(query.get("priority_pattern", ""))
        query_details = (f"<details><summary>Election query terms</summary><p>{terms}</p>"
                         f"<p>Directional phrases can also qualify a post. The expression used was</p>"
                         f"<code>{priority}</code></details>")
    elif channel == "supplemental":
        aliases = " / ".join(retrieval["supplemental_query"]["concepts"][0])
        description = f"These posts matched the additional search for {escape(aliases)}. A post can also match the original query."
        if retrieval.get("supplemental_subject") == "named institution":
            description += (" These are raw text matches. The scoring sample checks short names such as BOJ "
                            "for uppercase spelling or nearby financial terms to exclude unrelated uses.")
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
                "contributed": "Direct headline contributor",
                "scored": "Scored",
                "unscored": "Outside scoring sample",
            }[status]
            if tid in supplemental_ids:
                label += " · Added by subject-name search"
            if tid in directional_ids:
                label += " · Additional directional match"
            elif tid in election_ids:
                label += " · Added by election search"
            if phase == "after":
                label = "After the evidence cutoff"
            url = "https://x.com/i/status/" + tid
            cards.append(
                f'<article data-period="{phase}" data-status="{status}"><header>'
                f'<a href="{escape(url)}">{escape(byline)}</a>'
                f"<time>{escape(record['created_at'][:16])} UTC</time></header>"
                f"<p>{escape(body)}</p><small>{label}</small></article>"
            )
    before, after = audit["before"], audit["after"]
    title = escape(claim["title"])
    dest = "./?" + urlencode({"claim": claim["id"]}) + "#claim-detail"
    share = 100 * before["scored"] / before["matches"] if before["matches"] else 0
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="robots" content="noindex,follow">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Search matches · {title}</title>
<style>
@font-face{{font-family:Newsreader;src:url('./fonts/newsreader-latin.woff2')}}
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:54rem;padding:2rem 1.25rem 5rem;background:#faf9f6;color:#272c2b;font:1rem/1.5 system-ui}}
h1,h2{{font:normal clamp(1.8rem,5vw,3rem)/1.12 Newsreader,Georgia,serif;max-width:23em;margin:1.1rem 0}}h2{{font-size:1.6rem}}a{{color:#165854}}
.stats{{display:flex;gap:1rem 2rem;flex-wrap:wrap;list-style:none;padding:0}}.stats b{{display:block;font:2rem Georgia,serif}}
.track{{background:#dcdcd6;height:.45rem}}.track i{{display:block;background:#27665f;height:100%}}
details code{{overflow-wrap:anywhere;white-space:pre-wrap}}fieldset{{display:flex;flex-wrap:wrap;gap:.6em 1em;border:0;padding:0}}label{{display:grid;font-size:.85rem}}
select,input{{padding:.45em;font:inherit;max-width:100%}}article{{padding:1rem 0;border-top:1px solid #d3d5cf}}
header{{display:flex;gap:.75rem;align-items:baseline;flex-wrap:wrap}}time,small{{color:#515852;font-size:.85rem}}
article p{{white-space:pre-wrap;overflow-wrap:anywhere;margin:.45em 0}}[hidden]{{display:none}}
</style><main><a href="{escape(dest)}">← Return to the claim</a><h1>{title}</h1><h2>What the archive search found</h2>
<p>{description} The scorer also receives posts through semantic search.
Topic matches include advocacy, news, jokes and forecasts.</p>{query_details}
<ul class="stats"><li><b>{before["matches"]:,}</b>lexical matches by cutoff</li>
<li><b>{before["scored"]:,}</b>of those reached scoring</li><li><b>{after["matches"]:,}</b>later matches through close</li></ul>
<div class="track" aria-hidden="true"><i style="width:{share:.2f}%"></i></div>
<p>The evidence window ran from {escape(audit["start"][:10])} through {escape(audit["cutoff"][:16].replace("T", " "))} UTC.
Posts after that cutoff are listed separately through {escape(audit["close"][:10])} and have no weight in the earlier estimates.</p>
<h2>Inspect matching posts</h2><p>Each period shows all matches up to 384. For larger sets the page shows a reproducible sample chosen by a hash of the post ID. Only verified text from the current public archive appears.</p>
<fieldset><legend hidden>Filter matching posts</legend>
<label>Period<select id="period"><option value="before">Available by cutoff</option><option value="after">After cutoff</option></select></label>
<label>Selection<select id="selection"><option value="">All matches</option><option value="unscored">Outside scoring sample</option><option value="scored">Reached scorer</option><option value="contributed">Direct headline contributors</option></select></label>
<label>Find in these posts<input id="find" type="search"></label></fieldset>
<p id="count" aria-live="polite"></p><section>{"".join(cards)}</section></main>
<script>
const period=document.querySelector('#period'), selection=document.querySelector('#selection'), find=document.querySelector('#find');
const cards=[...document.querySelectorAll('article')];
function update(){{
  let n=0;
  selection.disabled=period.value==='after';
  const filter=selection.disabled?'':selection.value;
  for(const card of cards){{
    const status=card.dataset.status;
    const selected=!filter||status===filter||(filter==='scored'&&status==='contributed');
    card.hidden=!(card.dataset.period===period.value&&selected&&card.textContent.toLowerCase().includes(find.value.trim().toLowerCase()));
    if(!card.hidden)n++;
  }}
  document.querySelector('#count').textContent=n+' visible '+(n===1?'post':'posts');
}}
for(const field of [period,selection,find]) field.addEventListener('input',update);
update();
</script></html>"""
