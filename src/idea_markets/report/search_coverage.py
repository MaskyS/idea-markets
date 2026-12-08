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
        rows.append(
            f'<tr><th scope="row"><a href="{escape(link)}">{escape(claim["title"])}</a>'
            f'<small>{escape(alias)}</small></th><td>{matched:,}</td><td>{included:,}'
            f'<span class="subject-track" aria-hidden="true"><i style="width:{share:.3f}%"></i></span></td>'
            f'<td>{len(claim["tweets"]):,}</td></tr>'
        )
    return f"""
    <details id="search-coverage" class="search-coverage">
      <summary>Search coverage across {len(measured)} questions</summary>
      <p>Original archive posts from listing open through the last evidence cutoff. The first number counts posts matching any of the subject terms, including incidental uses such as “house.” The bar shows the fraction of those posts scored. Other search routes can add candidates to the final column.</p>
      <table class="tufte"><thead><tr><th scope="col">Question and sample terms</th>
      <th scope="col">Subject matches</th><th scope="col">Of those scored</th><th scope="col">Total scored</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table>
    </details>"""
