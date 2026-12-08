"""Archive subject-match denominators for the scored sample."""

from html import escape
from urllib.parse import urlencode


def render_search_coverage(claims):
    measured = [c for c in claims if c.get("retrieval", {}).get("subject_coverage")]
    if not measured:
        return ""
    rows = []
    for claim in sorted(measured, key=lambda c: -c["retrieval"]["subject_coverage"]["mentions"]):
        retrieval = claim["retrieval"]
        counts = retrieval["subject_coverage"]
        matched = counts["mentions"]
        included = counts["scored_mentions"]
        share = 100 * included / matched if matched else 0
        alias = " / ".join(retrieval["query"]["concepts"][0][:3])
        link = "?" + urlencode({"claim": claim["id"]}) + "#claim-detail"
        extra = retrieval.get("adaptive_added", 0)
        budget_note = f"<small>+{extra:,} adaptive</small>" if extra else ""
        rows.append(
            f'<tr><th scope="row"><a href="{escape(link)}">{escape(claim["title"])}</a>'
            f"<small>{escape(alias)}</small></th><td>{matched:,}</td><td>{included:,}"
            f'<span class="subject-track" aria-hidden="true"><i style="width:{share:.3f}%"></i></span></td>'
            f"<td>{len(claim['tweets']):,}{budget_note}</td></tr>"
        )
    return f"""
    <details id="search-coverage" class="search-coverage">
      <summary>Search coverage across {len(measured)} questions</summary>
      <p>Original archive posts from listing open through the last evidence cutoff. The first number counts posts matching any of the subject terms, including incidental uses such as “house.” The bar shows the fraction of those posts scored. Other search routes can add candidates to the final column.</p>
      <table class="tufte"><thead><tr><th scope="col">Question and sample terms</th>
      <th scope="col">Subject matches</th><th scope="col">Of those scored</th><th scope="col">Total scored</th>
      </tr></thead><tbody>{"".join(rows)}</tbody></table>
    </details>"""


def render_cohort_quality(claims):
    """Compare reviewed headline contributors in the two prospectively defined sets."""
    if not any(c.get("study_cohort") == "expansion" for c in claims):
        return ""
    rows = []
    for key, label in (("reference", "Original questions"), ("expansion", "New questions")):
        group = [c for c in claims if c.get("study_cohort") == key]
        if not group:
            continue
        labels = []
        count = 0
        for claim in group:
            ids = set(claim["headline"]["contributing_ids"])
            count += len(ids)
            labels.extend(
                t["headline_review"]["label"]
                for t in claim["tweets"]
                if t["tweet_id"] in ids and t.get("headline_review")
            )
        confirmed = labels.count("author forecast")
        result = f"{confirmed} of {len(labels)} reviewed" if labels else "No reviews available"
        rows.append(
            f"<tr><th scope='row'>{label}</th><td>{len(group)}</td>"
            f"<td>{sum(bool(c['headline']['contributing_ids']) for c in group)}</td>"
            f"<td>{count}</td><td>{result}</td></tr>"
        )
    return f"""<details class="search-coverage" id="cohort-quality" open>
      <summary>Forecast quality in the original and new questions</summary>
      <p>The questions were chosen from venue records before their archive results were examined.
      The last column checks whether each post used at the default headline actually expressed its
      author's forecast of the contract outcome. Labels come from an independent AI review.</p>
      <table class="tufte"><thead><tr><th>Question set</th><th>Questions</th>
      <th>With a direct contributor</th><th>Contributing posts</th><th>Author forecasts</th></tr></thead>
      <tbody>{"".join(rows)}</tbody></table></details>"""
