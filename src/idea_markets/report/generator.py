"""Render self-contained study results from paired observations. All numerical analyses run in Python."""

import html
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from idea_markets.contracts import IN_DOMAIN_SET, Domain
from idea_markets.evaluate.inference import (
    cluster_bootstrap,
    cluster_mean,
    domain_contrast,
    e1_lead_time,
    e2_local_projections,
    e3_jump_precision,
    t1_residual,
    t2_standalone,
    t3_time_average,
)
from idea_markets.evaluate.scoring import auc, brier, log_loss, murphy

TITLE = "Forecasts from the opted-in Community Archive"
SCOPE = (
    "This study compares stance in the opted-in Community Archive corpus with matched "
    "prediction-market prices. Positive paired gains favor the archive. Each event cluster "
    "has equal weight in the primary paired scores. Intervals resample whole clusters."
)
STRATA = ["Domain", "Variant", "Venue", "Checkpoint", "Period"]


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def _md(v):
    return (
        _fmt(v)
        .replace("\\", "\\\\")
        .replace("|", r"\|")
        .replace("\n", " ")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _safe(v):
    return html.escape(_fmt(v), quote=True)


def _table(title, key, columns, rows):
    md = [
        f"## {title}",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    body = []
    for domain, variant, cells in rows:
        md.append("| " + " | ".join(map(_md, cells)) + " |")
        body.append(
            f'<tr data-domain="{_safe(domain)}" data-variant="{_safe(variant)}">'
            + "".join(f"<td>{_safe(v)}</td>" for v in cells)
            + "</tr>"
        )
    th = "".join(f'<th scope="col">{html.escape(c)}</th>' for c in columns)
    block = (
        f'<section><h2>{html.escape(title)}</h2><div class="scroll"><table data-testid="{key}">'
        f"<caption>{html.escape(title)}</caption><thead><tr>{th}</tr></thead><tbody>{''.join(body)}</tbody></table></div></section>"
    )
    if not rows:
        md.extend(["", "No eligible observations."])
    return "\n".join(md), block


def _residual_tables(observations, draws):
    """Fit one market/stance comparison per venue, horizon and period; stratify its held-out gains."""
    cohorts = defaultdict(list)
    for r in observations:
        period = "Post-cutoff" if r.clean else "Leak-exposed / exploratory"
        cohorts[str(r.variant), str(r.platform), r.clock, period].append(r)
    tables, contrasts = [], []
    outside = {Domain.US_POLITICS, Domain.GEOPOLITICS, Domain.MACRO_FINANCE, Domain.ENTERTAINMENT}
    for key, rows in sorted(cohorts.items()):
        v = key[0]
        predictions = t1_residual(rows, clean_only=False)["predictions"]
        pred = {(p["claim_id"], p["at"]): p for p in predictions}
        held = [r for r in rows if (r.claim_id, r.at.isoformat()) in pred]

        def metric(r, k, pred=pred):
            return pred[r.claim_id, r.at.isoformat()][k]

        def gain(r, metric=metric):
            return metric(r, "logloss_gain")

        for domain in ["All domains", *sorted({r.domain for r in rows})]:
            group = [r for r in held if domain == "All domains" or r.domain == domain]
            ci = cluster_bootstrap(group, gain, draws=draws) if group else {}
            scores = [
                cluster_mean(group, lambda r, k=k, metric=metric: metric(r, k))
                for k in ("c", "attention_logloss_gain", "logloss_gain", "brier_gain")
            ]
            tables.append(
                (
                    domain,
                    v,
                    [
                        domain,
                        *key,
                        len(group),
                        len({r.cluster_id for r in group}),
                        *scores,
                        ci.get("lower"),
                        ci.get("upper"),
                    ],
                )
            )
        domains = {r.domain for r in held}
        if domains & IN_DOMAIN_SET and domains & outside:
            result = domain_contrast(held, gain, draws=draws)
            interval = result["interval"] or [None, None]
            contrasts.append(
                ("All domains", v, [*key, result["estimate"], *interval, result["valid_draws"]])
            )
    return tables, contrasts


def generate_report(
    observations,
    controls,
    output_dir,
    *,
    daily_panels=None,
    study_label="Study results",
    draws=2000,
):
    """daily_panels optionally maps (domain, variant, venue) to comparable DailyPoint sequences."""
    observations = list(observations)
    strata, panels = defaultdict(list), defaultdict(list)
    for r in observations:
        prefix = (str(r.domain), str(r.variant), str(r.platform))
        period = "Post-cutoff" if r.clean else "Leak-exposed / exploratory"
        strata[(*prefix, r.clock, period)].append(r)
        panels[(*prefix, period)].append(r)
    t1, contrasts = _residual_tables(observations, draws)
    t2, chart, diagnostics, secondary = [], [], [], []
    for keys, rows in sorted(strata.items()):
        d, v, venue, clock, period = keys
        accuracy = t2_standalone(rows)
        ci = cluster_bootstrap(
            rows,
            lambda r: brier(r.market, r.label) - brier(r.twitter if r.n_eff else r.pi, r.label),
            draws=draws,
        )
        for arm in ("itt", "per_protocol"):
            a = accuracy[arm]
            t2.append(
                (
                    d,
                    v,
                    [
                        *keys,
                        arm,
                        a["n"],
                        a["clusters"],
                        accuracy["coverage"],
                        a["brier_diff"],
                        ci["lower"] if arm == "itt" else None,
                        ci["upper"] if arm == "itt" else None,
                        a["logloss_diff"],
                    ],
                )
            )
        pred = [r.twitter if r.n_eff else r.pi for r in rows]
        labels = [r.label for r in rows]
        for model, probs in (
            ("Archive", pred),
            ("Archive zero-fit", [r.q if r.n_eff else r.pi for r in rows]),
            ("Market", [r.market for r in rows]),
        ):
            m = murphy(probs, labels)
            diagnostics.append(
                (
                    d,
                    v,
                    [
                        *keys,
                        model,
                        m["brier"],
                        fmean(log_loss(p, y) for p, y in zip(probs, labels, strict=True)),
                        m["reliability"],
                        m["resolution"],
                        m["uncertainty"],
                        m["within_bin"],
                        auc(probs, labels),
                    ],
                )
            )
        chart.append(
            {
                "domain": d,
                "variant": v,
                "venue": venue,
                "clock": clock,
                "period": period,
                "gain": ci["estimate"],
                "echo": fmean(r.echo_share for r in rows),
                "n": len(rows),
            }
        )
    for (d, v, venue, period), rows in sorted(panels.items()):
        traj = t3_time_average(rows)
        for arm in ("itt", "per_protocol"):
            secondary.append(
                (
                    d,
                    v,
                    [
                        d,
                        v,
                        venue,
                        period,
                        "T3",
                        arm,
                        traj[arm]["n"] // 4,
                        traj[arm]["brier_diff"],
                        traj[arm]["logloss_diff"],
                    ],
                )
            )
        fixed = defaultdict(dict)
        for row in rows:
            if row.clock.startswith("fixed_") and row.clock[6:].removesuffix("d").isdigit():
                fixed[int(row.clock[6:].removesuffix("d"))][row.claim_id] = row
        if len(fixed) >= 2:
            common = set.intersection(*(set(group) for group in fixed.values()))
            if common:

                def curve(archive, fixed, common):
                    out = {}
                    for h, group in fixed.items():
                        selected = [group[k] for k in sorted(common)]
                        out[h] = cluster_mean(
                            selected,
                            lambda r: brier(
                                (r.twitter if r.n_eff else r.pi) if archive else r.market, r.label
                            ),
                        )
                    return out

                for h, val in e1_lead_time(
                    curve(False, fixed, common), curve(True, fixed, common)
                ).items():
                    secondary.append(
                        (
                            d,
                            v,
                            [
                                d,
                                v,
                                venue,
                                period,
                                "E1",
                                f"{h} days",
                                len(common),
                                val["lead_days"],
                                None,
                            ],
                        )
                    )
    for (d, v, venue), points in sorted((daily_panels or {}).items()):
        points = list(points)
        e2 = e2_local_projections(points)
        secondary.append(
            (
                d,
                v,
                [d, v, venue, "Daily panel", "E2", "gamma / psi", e2["n"], e2["gamma"], e2["psi"]],
            )
        )
        for name, stats in e3_jump_precision(points).items():
            secondary.append(
                (
                    d,
                    v,
                    [
                        d,
                        v,
                        venue,
                        "Daily panel",
                        "E3",
                        name,
                        stats["n"],
                        stats["precision"],
                        stats["false_alarm_rate"],
                    ],
                )
            )
    controls_table = [
        (
            "",
            "",
            [
                c.control_name,
                "Pass" if c.passed else "Fail",
                c.metric_name,
                c.observed_value,
                c.threshold_desc,
                json.dumps(c.details, sort_keys=True),
            ],
        )
        for c in controls
    ]
    sections = [
        _table(
            "T1 · Residual information",
            "table-t1-residual",
            STRATA
            + [
                "OOS pairs",
                "OOS clusters",
                "Stance coefficient",
                "Attention log gain",
                "Stance log gain",
                "Stance Brier gain",
                "95% log gain low",
                "95% log gain high",
            ],
            t1,
        ),
        _table(
            "H2 · In-domain minus out-of-domain residual log gain",
            "table-domains",
            [*STRATA[1:], "Difference", "95% low", "95% high", "Valid resamples"],
            contrasts,
        ),
        _table(
            "T2 · Standalone accuracy",
            "table-t2-standalone",
            STRATA
            + [
                "Population",
                "Pairs",
                "Clusters",
                "Coverage",
                "Brier gain",
                "95% low (ITT)",
                "95% high (ITT)",
                "Log gain",
            ],
            t2,
        ),
        _table(
            "Binary forecast diagnostics",
            "table-calibration",
            STRATA
            + [
                "Forecast",
                "Mean Brier",
                "Mean log loss",
                "Reliability",
                "Resolution",
                "Uncertainty",
                "Within-bin correction",
                "AUC",
            ],
            diagnostics,
        ),
        _table(
            "Trajectory and timing",
            "table-timing",
            [
                "Domain",
                "Variant",
                "Venue",
                "Period",
                "Estimand",
                "Population or direction",
                "Claims or windows",
                "Estimate",
                "Secondary estimate",
            ],
            secondary,
        ),
        _table(
            "Falsification controls",
            "table-controls",
            ["Control", "Result", "Metric", "Observed", "Criterion", "Details"],
            controls_table,
        ),
    ]
    note = (
        "T1 compares held-out ridge-logistic forecasts with and without stance. Attention gain "
        "compares the two market baselines. T2 retains silent claims at their prior and requires "
        "Kish effective authors ≥ 5 for per-protocol scores. Murphy and AUC are observation-level "
        "diagnostics. T3 averages all four life checkpoints. The timing table gives Brier and log "
        "gain for T3, days for E1, archive-to-market and reverse coefficients for E2, and signed "
        "precision and quiet-window false-alarm rate for E3. A dash indicates insufficient evidence."
    )
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    md, web = output / "report.md", output / "report.html"
    md.write_text(
        f"# {TITLE}\n\n{_md(study_label)}\n\n{SCOPE}\n\n{note}\n\n"
        + "\n\n".join(s[0] for s in sections)
        + "\n",
        encoding="utf-8",
    )

    def select(name, values):
        opts = "".join(
            f'<option value="{_safe(s)}">{_safe(s)}</option>' for s in sorted(set(values))
        )
        return (
            f'<label>{name.title()} <select id="{name}" data-testid="filter-{name}">'
            f'<option value="">All</option>{opts}</select></label>'
        )

    controls_html = select("domain", [k[0] for k in strata]) + select(
        "variant", [k[1] for k in strata]
    )
    payload = json.dumps(chart, allow_nan=False).replace("<", r"\u003c")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><link rel="icon" href="data:,"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{TITLE}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#fbfaf7;color:#19292c;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:1280px;margin:auto;padding:clamp(1rem,4vw,4rem)}}h1,h2{{font-family:Georgia,serif}}
h1{{font-size:clamp(2rem,4vw,4rem);line-height:1.07;margin:.2em 0}}h2{{margin:1.6em 0 .4em}}
p{{max-width:85ch}}.filters,.charts{{display:flex;gap:1rem;flex-wrap:wrap}}select{{font:inherit;padding:.35em}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;font-size:.85rem;width:100%;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid #d6d8d3;text-align:left;padding:.5em;vertical-align:top}}th{{background:#e9ede7}}
caption{{position:absolute;clip-path:inset(100%)}}figure{{flex:1 1 340px;min-width:0;margin:1rem 0}}
svg{{display:block;width:100%;background:white}}figcaption{{font-weight:600}}[hidden]{{display:none!important}}
#kpis{{background:#173f42;color:white;padding:1em;margin:1em 0}}summary{{cursor:pointer}}
</style></head><body><main><header><p>{html.escape(study_label)}</p><h1>{TITLE}</h1><p>{SCOPE}</p></header>
<div class="filters">{controls_html}</div><div data-testid="kpi-grid" id="kpis" role="status"></div>
<div class="charts"><figure><figcaption>Paired Brier gain by checkpoint</figcaption><svg data-testid="chart-horizon-svg" id="gain" role="img" aria-label="Paired Brier gains"></svg></figure>
<figure><figcaption>Mean echo share by checkpoint</figcaption><svg data-testid="chart-echo-svg" id="echo" role="img" aria-label="Fractions flagged for market echo"></svg></figure></div>
<details open><summary>How to read the estimates</summary><p>{note}</p></details>
{"".join(s[1] for s in sections)}</main><script type="application/json" id="data">{payload}</script>
<script>{SCRIPT}</script></body></html>"""
    web.write_text(page, encoding="utf-8")
    return md, web


SCRIPT = """
const rows = JSON.parse(document.getElementById('data').textContent);
const domain = document.getElementById('domain'), variant = document.getElementById('variant');
const ns='http://www.w3.org/2000/svg';
function add(parent,tag,attrs,text){
  const e=document.createElementNS(ns,tag);
  for(const [key,value] of Object.entries(attrs))e.setAttribute(key,value);
  if(text!==undefined)e.textContent=text;
  parent.appendChild(e); return e;
}
function draw(id,visible){
  const svg=document.getElementById(id), height=48+visible.length*26;
  svg.replaceChildren();svg.setAttribute('viewBox','0 0 480 '+height);
  const limit=id==='echo'?1:Math.max(.01,...visible.map(r=>Math.abs(r.gain)));
  const x=v=>id==='echo'?175+230*v:290+105*v/limit;
  add(svg,'line',{x1:x(0),x2:x(0),y1:22,y2:height-8,stroke:'#9da9a5'});
  add(svg,'text',{x:8,y:16,'font-size':12},visible.length?'Checkpoint / venue':'No eligible observations');
  visible.forEach((r,i)=>{
    const y=40+i*26,v=r[id],label=r.clock+' / '+r.venue;
    add(svg,'text',{x:8,y,'font-size':11},label);
    const dot=add(svg,'circle',{cx:x(v),cy:y-4,r:4,fill:id==='gain'?'#16665d':'#ad622e'});
    add(dot,'title',{},[r.domain,r.variant,r.period,label,v.toFixed(4)].join(' · '));
    add(svg,'text',{x:420,y,'font-size':12},v.toFixed(3));
  });
}
function update(){
  const match=(d,v)=>(!domain.value||d===domain.value)&&(!variant.value||v===variant.value);
  for(const row of document.querySelectorAll('tbody tr')){
    row.hidden=Boolean(row.dataset.domain)&&!match(row.dataset.domain,row.dataset.variant);
  }
  const filtered=rows.filter(r=>match(r.domain,r.variant));
  document.getElementById('kpis').textContent=filtered.reduce((s,r)=>s+r.n,0)+' paired observations · '+filtered.length+' reporting strata';
  draw('gain',filtered);draw('echo',filtered);
}
domain.addEventListener('change',update);variant.addEventListener('change',update);update();
"""
