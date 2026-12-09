"""Design tokens shared by every published page. See DESIGN.md.

``TOKENS_CSS`` holds the font faces, colour and type variables, and the base element styles.
Every page includes it once, before its own CSS; page CSS reads these variables and never
declares its own ``:root``.
"""

from __future__ import annotations

__all__ = ["TOKENS_CSS"]

_LATIN = (
    "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, "
    "U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD"
)
_LATIN_EXT = (
    "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+1D00-1DBF, U+1E00-1E9F, "
    "U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF"
)


def _face(family: str, weight: str, file: str, unicode_range: str) -> str:
    return (
        f'@font-face {{ font-family: "{family}"; font-style: normal; font-weight: {weight}; '
        f'font-display: swap; src: url("fonts/{file}") format("woff2"); unicode-range: {unicode_range}; }}\n'
    )


TOKENS_CSS = (
    _face("Petrona", "600", "petrona-600-latin.woff2", _LATIN)
    + _face("Petrona", "600", "petrona-600-latin-ext.woff2", _LATIN_EXT)
    + _face("Manrope", "200 800", "manrope-latin.woff2", _LATIN)
    + _face("Manrope", "200 800", "manrope-latin-ext.woff2", _LATIN_EXT)
    + _face("IBM Plex Mono", "400", "ibm-plex-mono-400-latin.woff2", _LATIN)
    + r"""
:root {
  /* Surfaces and text (Community Archive neutrals) */
  --paper: #FFFFFF;
  --tint: #F4F7FA;
  --hover: #F4F4F5;
  --ink: #18181B;
  --ink-2: #3F3F46;
  --ink-3: #566780;
  --rule: #E4E4E7;
  --rule-strong: #A1A1AA;

  /* Colour encodes source only: markets are ink, the tweet consensus is one teal. */
  --market: var(--ink);
  --tc: #0F5C54;
  --tc-tint: #E6F0EE;
  /* Venues: brand-adjacent hues (dark enough for text on white), plus shape and label.
     Polymarket blue, Kalshi green, Manifold violet. */
  --venue-1: #1D4ED8;
  --venue-2: #15803D;
  --venue-3: #6D28D9;
  /* Status is an icon plus text; this colour only accents a flagged item. */
  --flag: #9A3412;

  /* Type */
  --serif: "Petrona", Georgia, serif;
  --sans: "Manrope", -apple-system, BlinkMacSystemFont, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, Menlo, monospace;
  --fs-xs: .75rem;
  --fs-sm: .875rem;
  --fs-md: 1rem;
  --fs-lg: 1.25rem;
  --fs-xl: 1.75rem;
  --fs-2xl: 2.25rem;
  --radius: 8px;

  /* Aliases for code not yet migrated; remove once unused. */
  --twitter: var(--tc);
  --paper-tint: var(--tint);
  --paper-hover: var(--hover);
  --paper-active: var(--tc-tint);
}

* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--paper); color: var(--ink); font-family: var(--sans);
  font-size: 15px; line-height: 1.55; font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
}
::selection { background: var(--tc-tint); color: var(--ink); }
a { color: var(--ink-2); text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 1px; }
a:hover { color: var(--ink); }
:focus-visible { outline: 2px solid var(--tc); outline-offset: 2px; }
h1, h2, h3 { text-wrap: balance; }
p { text-wrap: pretty; }
"""
)
