"""The page shell every published page shares. See DESIGN.md.

``page`` wraps a page body in the masthead, navigation, optional breadcrumb and footer, with
``TOKENS_CSS`` first. Page renderers return fragments; ``report/pages.py`` calls ``page`` and
writes the files.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from html import escape
from typing import Any

from idea_markets.report.tokens import TOKENS_CSS

__all__ = ["NAV", "SHELL_CSS", "SITE_NAME", "SITE_URL", "chrome", "long_date", "page", "safe_json"]

SITE_NAME = "Community Archive / Prediction markets"
SITE_URL = "https://maskys.github.io/idea-markets/"
SOURCE_URL = "https://github.com/MaskyS/idea-markets"
ARCHIVE_URL = "https://www.community-archive.org/"

# (key, label, href). "Download data" is a file, so it is never the current page.
NAV = (
    ("study", "Study", "index.html"),
    ("questions", "Questions", "questions.html"),
    ("open", "Open questions", "open.html"),
    ("method", "Method", "method.html"),
    ("data", "Download data", "explorer_data.json"),
)


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def long_date(value: Any) -> str:
    """'2026-10-14T00:00:00Z' -> 'October 14, 2026'; anything unparseable -> ''."""
    if not isinstance(value, str):
        return ""
    try:
        day = datetime.fromisoformat(value)
    except ValueError:
        return ""
    if day.tzinfo:
        day = day.astimezone(UTC)
    return f"{day:%B} {day.day}, {day.year}"


def safe_json(value: Any) -> str:
    """Serialise for an inline ``<script type="application/json">`` block."""
    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    )
    return text.replace("</", "<\\/")


def _nav(active: str | None) -> str:
    links = []
    for key, label, href in NAV:
        extra = ' aria-current="page"' if key == active else ""
        if key == "data":
            extra += " download"
        links.append(f'<a href="{href}"{extra}>{label}</a>')
    return f'<nav class="site-nav" aria-label="Site">{"".join(links)}</nav>'


def _crumbs(breadcrumb: Iterable[tuple[str, str | None]] | None) -> str:
    items = list(breadcrumb or ())
    if not items:
        return ""
    parts = []
    for i, (label, href) in enumerate(items):
        last = i == len(items) - 1
        if href and not last:
            parts.append(f'<li><a href="{_e(href)}">{_e(label)}</a></li>')
        else:
            current = ' aria-current="page"' if last else ""
            parts.append(f"<li{current}>{_e(label)}</li>")
    return f'<nav class="site-crumbs" aria-label="Breadcrumb"><ol>{"".join(parts)}</ol></nav>'


def _footer(scorer: Mapping[str, Any] | None) -> str:
    note = ""
    if scorer and scorer.get("jev_model"):
        released = long_date(scorer.get("jev_release_utc"))
        when = f" (released {released})" if released else ""
        note = (
            f"<p>Posts read by the AI model <code>{_e(scorer['jev_model'])}</code>{when}. "
            '<a href="method.html#scorer">About the model</a></p>'
        )
    return (
        '<footer class="site-foot"><div class="site-foot-in">'
        f"{note}"
        '<nav aria-label="More">'
        '<a href="previous-study.html">Earlier study</a>'
        f'<a href="{ARCHIVE_URL}">Community Archive</a>'
        f'<a href="{SOURCE_URL}">Source code</a>'
        "</nav></div></footer>"
    )


def chrome(*, active: str | None = None, breadcrumb=None) -> str:
    """The masthead, navigation and breadcrumb, for pages assembled elsewhere."""
    return (
        '<header class="site-head site-chrome"><div class="site-bar">'
        '<a class="site-name" href="index.html">Community Archive <span>/</span> Prediction markets</a>'
        f"{_nav(active)}</div></header>"
        + (f'<div class="site-chrome">{_crumbs(breadcrumb)}</div>' if breadcrumb else "")
    )


def page(
    *,
    title: str,
    description: str,
    body: str,
    css: str = "",
    js: str = "",
    active: str | None = None,
    breadcrumb: Iterable[tuple[str, str | None]] | None = None,
    data_scripts: Mapping[str, Any] | None = None,
    charts: bool = False,
    scorer: Mapping[str, Any] | None = None,
    path: str | None = None,
    robots: str | None = None,
    head_js: str = "",
) -> str:
    """Return a complete HTML document.

    ``data_scripts`` maps an element id to a JSON string or a JSON-serialisable value. ``scorer``
    is the study summary (``jev_model``, ``jev_release_utc``) named in the footer. ``path`` is the
    page's file name, used for the canonical URL. ``head_js`` runs before the page renders.
    """
    full_title = f"{title} · Community Archive" if title else "Community Archive"
    meta = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<link rel="icon" href="data:,">',
        f"<title>{_e(full_title)}</title>",
        f'<meta name="description" content="{_e(description)}">',
        f'<meta property="og:title" content="{_e(title or SITE_NAME)}">',
        f'<meta property="og:description" content="{_e(description)}">',
        '<meta property="og:type" content="website">',
        '<meta name="twitter:card" content="summary">',
    ]
    if path is not None:
        url = SITE_URL + ("" if path == "index.html" else path)
        meta.append(f'<link rel="canonical" href="{_e(url)}">')
        meta.append(f'<meta property="og:url" content="{_e(url)}">')
    if robots:
        meta.append(f'<meta name="robots" content="{_e(robots)}">')
    head_script = f"<script>{head_js}</script>" if head_js else ""
    data = "".join(
        f'<script type="application/json" id="{_e(key)}">{safe_json(value)}</script>'
        for key, value in (data_scripts or {}).items()
    )
    vendor = (
        '<script src="vendor/d3.min.js"></script><script src="vendor/plot.umd.min.js"></script>'
        if charts
        else ""
    )
    script = f"<script>{js}</script>" if js else ""
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n'
        + "\n".join(meta)
        + f"\n<style>\n{TOKENS_CSS}\n{SHELL_CSS}\n{css}\n</style>\n{head_script}</head>\n<body>\n"
        + '<a class="site-skip" href="#main">Skip to content</a>\n'
        + chrome(active=active, breadcrumb=breadcrumb)
        + f'\n<main id="main" class="site-main">\n{body}\n</main>\n'
        + _footer(scorer)
        + f"\n{data}{vendor}{script}\n</body>\n</html>\n"
    )


SHELL_CSS = r"""
.site-skip { position: absolute; left: -9999px; top: .5rem; }
.site-skip:focus { left: 1rem; z-index: 20; background: var(--paper); padding: .35rem .6rem; }
.site-head { border-bottom: 1px solid var(--rule); background: var(--paper); }
.site-bar {
  max-width: 1280px; margin: 0 auto; padding: .75rem 2rem .65rem;
  display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: .5rem 2rem;
}
.site-name {
  font-family: var(--sans); font-size: var(--fs-md); font-weight: 700; line-height: 1.3;
  color: var(--ink); text-decoration: none; white-space: nowrap;
}
.site-name:hover { color: var(--ink); }
.site-name span { color: var(--ink-3); font-weight: 400; margin: 0 .2em; }
.site-nav { display: flex; flex-wrap: wrap; gap: 0 1rem; margin: 0 -.25rem; font-family: var(--sans); font-size: var(--fs-sm); line-height: 1.3; }
/* Each link is at least 24 px tall and has room on both sides, so it is an easy target. */
.site-nav a {
  color: var(--ink-2); text-decoration: none; padding: .3rem .25rem;
  border-bottom: 2px solid transparent;
}
.site-nav a:hover { color: var(--ink); border-bottom-color: var(--rule-strong); }
.site-nav a[aria-current="page"] { color: var(--ink); font-weight: 600; border-bottom-color: var(--ink); }
.site-crumbs { max-width: 1280px; margin: 0 auto; padding: .9rem 2rem 0; font-family: var(--sans); font-size: var(--fs-sm); color: var(--ink-3); }
.site-crumbs ol { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: .2rem .5rem; }
.site-crumbs li { max-width: 60ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.site-crumbs li + li::before { content: "\203A"; margin-right: .5rem; color: var(--rule-strong); }
.site-crumbs a { color: var(--ink-2); }
.site-crumbs [aria-current] { color: var(--ink); }
.site-main { max-width: 1280px; margin: 0 auto; padding: 0 2rem 3rem; }
.site-foot { border-top: 1px solid var(--rule); margin-top: 2rem; font-family: var(--sans); }
.site-foot-in {
  max-width: 1280px; margin: 0 auto; padding: 1.25rem 2rem 2.5rem;
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: .5rem 2rem;
  font-size: var(--fs-sm); color: var(--ink-3);
}
.site-foot p { margin: 0; }
.site-foot code { font-family: var(--mono); font-size: var(--fs-sm); color: var(--ink-2); }
.site-foot nav { display: flex; flex-wrap: wrap; gap: .25rem 1.25rem; }
.site-foot a { color: var(--ink-2); }

/* Page heading shared by the pages built in report/ (Study keeps its own). */
.pg-head { max-width: 72ch; padding: 2.25rem 0 .5rem; }
.pg-head h1 {
  font-family: var(--serif); font-weight: 600; font-size: var(--fs-2xl); line-height: 1.15;
  letter-spacing: -.01em; margin: 0 0 .75rem;
}
.pg-lede { font-size: var(--fs-md); line-height: 1.6; color: var(--ink-2); margin: 0 0 .5rem; max-width: 68ch; }
.pg-meta { font-size: var(--fs-sm); color: var(--ink-3); margin: 0; }
@media (max-width: 640px) {
  .site-bar, .site-crumbs, .site-main, .site-foot-in { padding-left: 1rem; padding-right: 1rem; }
}
"""
