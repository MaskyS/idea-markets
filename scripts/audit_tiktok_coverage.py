"""Index public posts matching TikTok policy language in the frozen research windows."""

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse

ROOT = Path(__file__).resolve().parents[1]
CLAIM_ID = "kalshi:TIKTOKBAN-24DEC31"
SUBJECT = r"(?i)(?:\btik[ ._-]?t[o0]k(?:s|ers?|king)?\b|\bbyte[ -]?dance\b|\b(?:clock|clockwork) app\b|\btiktokban\b|\bbantiktok\b|抖音|字节跳动)"
STATUTE = r"(?i)(?:\bpafaca\b|\bdivest[- ]or[- ]ban\b|protecting americans from foreign adversary controlled applications|\bh\.?\s?r\.?\s?7521\b|\bprotecting americans from foreign adversary[- ]controlled applications\b)"
DEBATE = (
    r"(?i)\b(?:ban(?:s|ned|ning)?|unban(?:ned)?|divest(?:iture|ment|ing|ed|s)?|"
    r"shut(?:ting)?\s?down|shutter(?:ing|ed)?|outlaw(?:ed|ing)?|block(?:ed|ing)?|"
    r"prohibit(?:ion|ed|ing)?|censor(?:ship|ed|ing)?|illegal|unconstitutional|legislation|"
    r"legislative|legislat(?:e|ing|ed)|bill|law(?:s|suit)?|congress|senate|house|"
    r"first amendment|1st amendment|supreme court|federal court|appeal(?:s|ed)?|injunction|"
    r"national security|executive order|foreign adversar(?:y|ies)|forced sale|sell(?:ing)?|sold|"
    r"sale|app stores?|pull(?:ing|ed)?|remove[ds]?|restrict(?:ion|ions|ed|ing)?|deadline|"
    r"extension|remain available|go(?:ing|es)? dark)\b"
)


def build():
    claims = json.loads((ROOT / "site/snapshot.json").read_text())["claims"]
    c = next(c for c in claims if c["id"] == CLAIM_ID)
    start = c["retrieval"]["bins"][0]["start"]
    end = c["resolution_ts"]
    cutoff = datetime.fromisoformat(c["headline"]["t"]) - timedelta(hours=1)
    db = ClickHouse(snapshot_id=c["retrieval"]["archive_snapshot"])
    try:
        db.assert_snapshot()
        items = db._rows(
            """SELECT tweet_id, account_id, created_at, full_text,
                   match(full_text, unhex({law:String})) AS law_hit,
                   match(full_text, unhex({debate:String})) AS wording
               FROM tweets_serving PREWHERE is_retweet=0 AND """
            + WINDOW
            + """
               WHERE match(full_text, unhex({subject:String})) OR law_hit
               ORDER BY created_at, tweet_id""",
            start=start,
            end=end,
            law=STATUTE.encode().hex(),
            debate=DEBATE.encode().hex(),
            subject=SUBJECT.encode().hex(),
        )
        db.assert_snapshot()
    finally:
        db.close()
    periods = {"before": [], "after": []}
    records = []
    for row in items:
        t = datetime.fromisoformat(row["created_at"]).replace(tzinfo=UTC)
        period = "before" if t <= cutoff else "after"
        periods[period].append(row["account_id"])
        if row["law_hit"] or row["wording"]:
            records.append(
                {
                    "id": str(row["tweet_id"]),
                    "account": str(row["account_id"]),
                    "t": t.isoformat(),
                    "period": period,
                    "sha256": hashlib.sha256(row["full_text"].encode()).hexdigest(),
                }
            )
    return {
        "claim": CLAIM_ID,
        "search_start": start,
        "cutoff": cutoff.isoformat(),
        "close": end,
        "subject_mentions": {k: len(v) for k, v in periods.items()},
        "subject_authors": {k: len(set(v)) for k, v in periods.items()},
        "rows": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/tiktok-search-audit.json")
    args = parser.parse_args()
    result = build()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["subject_mentions"], len(result["rows"]))
