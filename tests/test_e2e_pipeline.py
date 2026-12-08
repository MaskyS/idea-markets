"""Full-stack S1-S9 offline E2E pipeline integration test."""

from __future__ import annotations

import json
from pathlib import Path

from idea_markets.pipeline import run_offline_e2e


def test_full_s1_to_s9_offline_e2e(tmp_path: Path) -> None:
    summary = run_offline_e2e(tmp_path)
    assert summary["n_listings"] == 6
    assert summary["n_observations"] == 18  # 6 listings * 3 variants (S_noecho, S_all, S_echo)
    assert summary["controls_passed"] is True

    html_path = tmp_path / "report.html"
    md_path = tmp_path / "report.md"
    manifest_path = tmp_path / "manifest.json"
    assert html_path.is_file() and md_path.is_file() and manifest_path.is_file()

    html = html_path.read_text(encoding="utf-8")
    for testid in (
        "kpi-grid",
        "table-t1-residual",
        "table-t2-standalone",
        "table-controls",
        "filter-domain",
        "filter-variant",
        "chart-horizon-svg",
        "chart-echo-svg",
    ):
        assert f'data-testid="{testid}"' in html

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["jev_model_id"] == "jev-1.14.0"
    assert manifest["row_counts"]["observations"] == 18
