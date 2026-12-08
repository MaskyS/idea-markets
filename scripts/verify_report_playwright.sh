#!/usr/bin/env bash
# Token-efficient Playwright CLI E2E verifier for self-contained Idea Markets HTML reports.
# Usage: bash scripts/verify_report_playwright.sh <report_dir> [session_name]
set -euo pipefail

REPORT_DIR="${1:?Usage: verify_report_playwright.sh <report_dir> [session_name]}"
SESSION="${2:-im-e2e}"
ABS_DIR="$(cd "$REPORT_DIR" && pwd)"

# Start ephemeral loopback HTTP server on an available port
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$ABS_DIR" >/dev/null 2>&1 &
SRV_PID=$!
cleanup() {
  playwright-cli -s="$SESSION" close >/dev/null 2>&1 || true
  kill "$SRV_PID" >/dev/null 2>&1 || true
}
trap cleanup EXIT
sleep 0.5

URL="http://127.0.0.1:${PORT}/report.html"
playwright-cli -s="$SESSION" open "$URL" >/dev/null

# Single token-efficient DOM + SVG + interactive filter + zero-external-network assertion
OUT=$(playwright-cli -s="$SESSION" eval "() => {
  const kpiEl = document.querySelector('[data-testid=\"kpi-grid\"]');
  const kpiText = kpiEl ? kpiEl.textContent.trim() : '';
  const t1 = document.querySelectorAll('[data-testid=\"table-t1-residual\"] tbody tr').length;
  const t2 = document.querySelectorAll('[data-testid=\"table-t2-standalone\"] tbody tr').length;
  const ctrl = document.querySelectorAll('[data-testid=\"table-controls\"] tbody tr').length;
  const hSvg = document.querySelector('[data-testid=\"chart-horizon-svg\"]');
  const eSvg = document.querySelector('[data-testid=\"chart-echo-svg\"]');
  const hRect = hSvg ? hSvg.getBoundingClientRect() : {width: 0, height: 0};
  const eRect = eSvg ? eSvg.getBoundingClientRect() : {width: 0, height: 0};
  const domSel = document.querySelector('[data-testid=\"filter-domain\"]');
  const varSel = document.querySelector('[data-testid=\"filter-variant\"]');
  const countVis = () => [...document.querySelectorAll('[data-testid=\"table-t2-standalone\"] tbody tr')]
    .filter(r => !r.hidden && getComputedStyle(r).display !== 'none').length;
  const visAll = countVis();
  let visFiltered = visAll;
  if (domSel && domSel.options.length > 1) {
    domSel.value = domSel.options[1].value;
    domSel.dispatchEvent(new Event('change'));
    visFiltered = countVis();
    domSel.value = domSel.options[0].value;
    domSel.dispatchEvent(new Event('change'));
  }
  const external = performance.getEntriesByType('resource')
    .map(r => r.name)
    .filter(u => !u.startsWith('http://127.0.0.1'));
  return {
    title: document.title,
    kpiText,
    t1, t2, ctrl,
    horizon_svg: [Math.round(hRect.width), Math.round(hRect.height)],
    echo_svg: [Math.round(eRect.width), Math.round(eRect.height)],
    visAll, visFiltered,
    external_requests: external.length,
    passed: kpiText.length > 0 && t2 > 0 && ctrl > 0 && hRect.width > 100 && eRect.width > 100 && external.length === 0 && visFiltered < visAll
  };
}")

echo "$OUT"
echo "$OUT" | grep -q '"passed": true'
echo "PLAYWRIGHT-CLI E2E PASSED for $ABS_DIR/report.html"
