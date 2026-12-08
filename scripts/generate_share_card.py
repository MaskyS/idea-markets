"""Regenerate site/social-preview.png from the scored snapshot using headless Chrome.

Run with python3 scripts/generate_share_card.py. Set CHROME to a Chromium executable
when it is not on PATH or in the standard macOS installation.
"""

import base64
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def font_url(name):
    data = base64.b64encode((SITE / "fonts" / name).read_bytes()).decode("ascii")
    return f"url(data:font/woff2;base64,{data}) format('woff2')"


def render_card(snapshot):
    claims = snapshot["claims"]
    claim = next(c for c in claims if c["id"] == "polymarket:253727")
    h = claim["headline"]
    date = datetime.fromisoformat(h["t"]).strftime("%b %d, %Y")
    count = h["n_tweets"]
    labels = [
        ("Matched markets", h["p_market"], "#364c70"),
        (f"Archive · {count} {'post' if count == 1 else 'posts'}", h["p_tw_noecho"], "#11685b"),
    ]
    rows = "".join(
        f'<div class="label">{name}</div><div class="track"><div class="bar" '
        f'style="width:{p:.4%};background:{color}"></div></div>'
        f'<div class="value" style="color:{color}">{p:.0%}</div>'
        for name, p, color in labels
    )
    return f"""<!doctype html><meta charset="utf-8"><style>
    @font-face{{font-family:Newsreader;src:{font_url("newsreader-latin.woff2")};font-weight:400 700}}
    @font-face{{font-family:Plex;src:{font_url("ibm-plex-sans-latin.woff2")};font-weight:400 700}}
    *{{box-sizing:border-box}}body{{margin:0;width:1200px;height:630px;background:#f8f6f1;
      color:#171715;padding:42px 64px 36px;font-family:Plex,sans-serif}}
    header{{display:flex;align-items:baseline;justify-content:space-between;font-size:30px;
      line-height:1.2;color:#155c53}}h1{{font:500 74px/1.00 Newsreader,serif;letter-spacing:-2.5px;
      margin:35px 0 24px}}
    section{{border-top:2px solid #cfc9be;padding-top:24px}}
    .date{{font-size:29px;line-height:1.25;color:#5d5851}}
    h2{{font:500 43px/1.12 Newsreader,serif;letter-spacing:-.8px;margin:10px 0 22px}}
    .chart{{display:grid;grid-template-columns:306px 1fr 93px;gap:20px;align-items:center}}
    .label,.value{{white-space:nowrap;font-size:36px;line-height:1.15}}.value{{font-size:41px;text-align:right;
      font-weight:600;font-variant-numeric:tabular-nums}}
    .track{{background:#e2ded4;height:21px}}.bar{{height:100%}}
    </style><header><span>Community Archive</span><span>{len(claims)} resolved questions</span></header>
    <h1>Is Twitter Earlier or More<br>Accurate Than Prediction Markets?</h1>
    <section><div class="date">One example · {date}</div>
    <h2>Will Harris win the U.S. popular vote?</h2>
    <div class="chart">{rows}</div></section>"""


def main():
    chrome = os.getenv("CHROME") or next(
        (
            p
            for name in ("google-chrome", "chromium", "chromium-browser")
            if (p := shutil.which(name))
        ),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "card.html"
        path.write_text(render_card(json.loads((SITE / "snapshot.json").read_text())))
        subprocess.run(
            [
                chrome,
                "--headless",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                "--disable-background-networking",
                "--force-device-scale-factor=1",
                "--virtual-time-budget=3000",
                "--window-size=1200,630",
                f"--user-data-dir={tmp}/chrome",
                f"--screenshot={SITE / 'social-preview.png'}",
                path.as_uri(),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
