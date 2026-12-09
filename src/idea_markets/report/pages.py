"""Write the published site: each page renderer's fragment wrapped in the shared shell.

``write_site`` writes index.html (Study), questions.html, open.html, method.html,
explorer_data.json and, when given, previous-study.html. Search audit pages are written by the
build alongside, through ``search_matches.render_matches``. See DESIGN.md.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from idea_markets.report.method import METHOD_CSS, METHOD_JS, render_method
from idea_markets.report.open_questions import OPEN_QUESTIONS_CSS, render_open_questions
from idea_markets.report.site_shell import SHELL_CSS, SITE_URL, chrome, page
from idea_markets.report.tokens import TOKENS_CSS

__all__ = ["redirect_js", "wrap_previous_study", "write_site"]

# Anchors on the old single-page site, and where their content lives now.
OLD_ANCHORS = {
    "questions": "questions.html",
    "claim-detail": "questions.html",
    "findings": "method.html#robustness",
    "controls": "method.html#checks",
    "caveats": "method.html#data",
    "open-questions": "open.html",
}


def _count(public: Mapping[str, Any]) -> int:
    results = public.get("study_results") or {}
    n = (results.get("headline") or {}).get("n")
    return n if isinstance(n, int) else len(public.get("claims") or [])


def redirect_js(current_ids) -> str:
    """Send old links (index.html#questions, ?claim=<id>) to the page that now holds them."""
    ids = json.dumps(sorted(current_ids)).replace("</", "<\\/")
    anchors = json.dumps(OLD_ANCHORS)
    return (
        "(function(){var s=new URLSearchParams(location.search),c=s.get('claim')||s.get('q');"
        f"if(c){{var ids=new Set({ids});location.replace((ids.has(c)?'questions.html?q=':"
        "'previous-study.html?claim=')+encodeURIComponent(c));return;}"
        f"var map={anchors};function go(){{var to=map[location.hash.slice(1)];"
        "if(to)location.replace(to);}go();addEventListener('hashchange',go);})();"
    )


def _heading(body: str) -> str | None:
    """The text of a page body's h1, so the browser title says what the page says."""
    match = re.search(r"<h1\b[^>]*>(.*?)</h1>", body, flags=re.DOTALL)
    if not match:
        return None
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", match[1])).split())
    return text or None


def _study(public, results, summary, open_snapshot=None) -> str:
    from idea_markets.report.study_overview import HERO_JS, OVERVIEW_CSS, render_study_overview

    n = _count(public)
    bridge = (
        "window.DATA = window.DATA || "
        'JSON.parse(document.getElementById("study-data").textContent);\n'
    )
    body = render_study_overview(results, summary, open_snapshot=open_snapshot)
    return page(
        title=_heading(body) or f"Tweets and prediction markets on {n} resolved questions",
        description=(
            f"How close prediction-market prices and the tweet consensus from Community Archive "
            f"posts came to what actually happened on {n} resolved questions."
        ),
        body=body,
        css=OVERVIEW_CSS,
        js=bridge + HERO_JS,
        active="study",
        data_scripts={"study-data": {"study_results": results, "summary": summary}},
        charts=True,
        scorer=summary,
        path="index.html",
        head_js=redirect_js(c.get("id") for c in public.get("claims") or [] if c.get("id")),
    )


def _questions(public, summary) -> str:
    from idea_markets.report.shared_explorer import DATA_ELEMENT_ID, render_questions_parts

    parts = render_questions_parts(public)
    n = _count(public)
    return page(
        title=f"Questions: prices and posts for {n} resolved questions",
        description=(
            "Each resolved question with its market prices, the posts behind its tweet consensus "
            "and what actually happened."
        ),
        body=parts["html"],
        css=parts.get("css", ""),
        js=parts.get("js", ""),
        active="questions",
        data_scripts={DATA_ELEMENT_ID: parts["data_json"]},
        charts=True,
        scorer=summary,
        path="questions.html",
    )


def _open(open_snapshot, summary) -> str:
    return page(
        title="Open questions: market prices and the tweet consensus",
        description=(
            "Current prices on Polymarket, Kalshi and Manifold for questions that have not been "
            "settled, next to the tweet consensus where posts gave one."
        ),
        body=render_open_questions(open_snapshot),
        css=OPEN_QUESTIONS_CSS,
        active="open",
        scorer=summary,
        path="open.html",
    )


def _method(public, results, summary, open_snapshot=None) -> str:
    return page(
        title="Method: how the tweet consensus is built",
        description=(
            "How the tweet consensus is built from Community Archive posts, how much the results "
            "change under other settings, and the checks on the scoring."
        ),
        body=render_method(
            results, summary, controls=public.get("controls"), open_snapshot=open_snapshot
        ),
        css=METHOD_CSS,
        js=METHOD_JS,
        active="method",
        charts=True,
        scorer=summary,
        path="method.html",
    )


PREVIOUS_CSS = r"""
.site-chrome .site-bar { max-width: 1440px; padding: .9rem 1.75rem .8rem; }
.site-banner { background: var(--tint); border-bottom: 1px solid var(--rule); }
.site-banner p {
  max-width: 1440px; margin: 0 auto; padding: .7rem 1.75rem; font-family: var(--sans);
  font-size: var(--fs-sm); color: var(--ink-2);
}
.site-banner a { color: var(--ink); font-weight: 600; }
"""


# The earlier study's own variables, mapped to the shared tokens so its page reads as part of
# the site. Its venue and outcome colours and its serif stay as they were.
PREVIOUS_TOKENS = {
    "paper": "paper",
    "paper-tint": "tint",
    "paper-hover": "hover",
    "paper-active": "tc-tint",
    "ink": "ink",
    "ink-2": "ink-2",
    "ink-3": "ink-3",
    "rule": "rule",
    "rule-strong": "rule-strong",
    "sans": "sans",
    "twitter": "tc",
}


def _token(name: str) -> str:
    return re.search(rf"--{re.escape(name)}:\s*([^;]+);", TOKENS_CSS)[1].strip()


def wrap_previous_study(html: str, *, n_previous: int | None, n_current: int | None) -> str:
    """Give the earlier study's page the site's masthead, navigation and a banner.

    The page keeps its own layout and styles; the shell's tokens are scoped to the added parts.
    """
    count = f"{n_previous} " if n_previous else ""
    title = f"Earlier study: tweets and prediction markets on {count}resolved questions"
    description = (
        f"The earlier study: Community Archive posts and prediction-market prices on {count}"
        "resolved questions. A newer study replaces it."
    )
    url = SITE_URL + "previous-study.html"
    out = re.sub(
        r"<title>.*?</title>",
        f"<title>{title} · Community Archive</title>",
        html,
        count=1,
        flags=re.DOTALL,
    )
    out = re.sub(
        r'((?:property|name)="(?:og|twitter):title" content=")[^"]*', rf"\g<1>{title}", out
    )
    out = re.sub(
        r'((?:name="description"|property="og:description"|name="twitter:description") content=")[^"]*',
        rf"\g<1>{description}",
        out,
    )
    out = re.sub(r'(<link rel="canonical" href=")[^"]*', rf"\g<1>{url}", out, count=1)
    out = re.sub(r'(property="og:url" content=")[^"]*', rf"\g<1>{url}", out, count=1)
    out = re.sub(
        r'(<header class="masthead">.*?<h1>).*?(</h1>)',
        rf"\g<1>{title}\g<2>",
        out,
        count=1,
        flags=re.DOTALL,
    )
    scoped = TOKENS_CSS.replace(":root {", ":root, .site-chrome {", 1)
    style = f"<style>\n{scoped}\n{SHELL_CSS}\n{PREVIOUS_CSS}\n</style>\n"
    out = out.replace("<style>", style + "<style>", 1)
    current = (
        f' <a href="index.html">The current study covers {n_current} questions →</a>'
        if n_current
        else ' <a href="index.html">See the current study →</a>'
    )
    earlier = f"earlier {n_previous}-question study" if n_previous else "earlier study"
    banner = (
        f'<div class="site-chrome site-banner"><p>This is the {earlier}, kept as published, in '
        f"its original design.{current}</p></div>"
    )
    retoken = "".join(f"--{mine}: {_token(token)}; " for mine, token in PREVIOUS_TOKENS.items())
    out = out.replace("</head>", f"<style>:root {{ {retoken}}}</style>\n</head>", 1)
    return out.replace("<body>", "<body>\n" + chrome() + banner, 1)


def write_site(
    output: Path,
    public: dict,
    open_snapshot: dict | None,
    *,
    assets: Path | None = None,
    open_source: Path | None = None,
    previous_study: str | None = None,
    n_previous: int | None = None,
) -> list[str]:
    """Write every top-level page into ``output`` and return the file names written.

    ``public`` is the hydrated study payload with ``study_results``. ``assets`` is the folder
    holding fonts/ and vendor/ (and social-preview.png). ``open_source`` is the snapshot file to
    publish byte for byte; without it the parsed ``open_snapshot`` is written. ``previous_study``
    is the earlier study's page from ``report.explorer.render_explorer_html``.
    """
    output.mkdir(parents=True, exist_ok=True)
    if assets is not None:
        shutil.copytree(assets / "fonts", output / "fonts", dirs_exist_ok=True)
        shutil.copytree(assets / "vendor", output / "vendor", dirs_exist_ok=True)
        if (assets / "logos").is_dir():
            shutil.copytree(assets / "logos", output / "logos", dirs_exist_ok=True)
        if (assets / "social-preview.png").exists():
            shutil.copyfile(assets / "social-preview.png", output / "social-preview.png")
    results, summary = public["study_results"], public["summary"]
    pages = {
        "index.html": _study(public, results, summary, open_snapshot),
        "questions.html": _questions(public, summary),
        "open.html": _open(open_snapshot, summary),
        "method.html": _method(public, results, summary, open_snapshot),
    }
    if previous_study is not None:
        pages["previous-study.html"] = wrap_previous_study(
            previous_study, n_previous=n_previous, n_current=_count(public)
        )
    for name, document in pages.items():
        (output / name).write_text(document, encoding="utf-8")
    (output / "explorer_data.json").write_text(
        json.dumps(public, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )
    written = [*pages, "explorer_data.json"]
    if open_source is not None:
        shutil.copyfile(open_source, output / "open-questions.json")
        written.append("open-questions.json")
    elif open_snapshot is not None:
        (output / "open-questions.json").write_text(
            json.dumps(open_snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        written.append("open-questions.json")
    return written
