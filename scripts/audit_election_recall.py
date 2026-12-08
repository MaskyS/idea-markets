"""Count independent election spelling probes over archived originals, including two outside windows.

These broad, retrospective diagnostic expressions are independent of candidate selection.
The "after" window can include publicly known outcomes. No post text is exported.
"""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse

PROBES = {
    "polymarket:253697": (
        "biden",
        "nomina(t|n)|nominee|democratic primary|ticket|drop(ping|s|ped)? out|step(ping|ped|s)? (down|aside)|replac(e|ing)|withdraw|bow out|stay(s|ing)? in (the )?race",
    ),
    "polymarket:253591": ("trump", "(re-?)?elect|win|lose|beat|defeat|presiden|white house"),
    "polymarket:562793": (
        "senate",
        "majority|control|democrats|republicans|gop|dems|red wave|flip|retake",
    ),
    "polymarket:562802": (
        "house",
        "majority|control|democrats|republicans|gop|dems|red wave|flip|retake",
    ),
    "manifold:sVkaxYqTmQOG70ZewGW4": ("lai|ching.te", "presiden|elect|taiwan|dpp|win|lose|nominee"),
    "polymarket:516767": ("poilievre", "presiden|elect|canada|prime minister|win|los(e|ing)"),
    "polymarket:253727": ("harris|kamala", "popular vote|national vote"),
}


def count(store, name, event, start, end):
    sql = f"""SELECT count() AS original_posts, countIf(named) AS subject_total,
                   countIf(named AND evt) AS topic_total,
                   uniqExactIf(account_id,named AND evt) AS topic_authors
            FROM (SELECT account_id, match(full_text,unhex({{name:String}})) AS named,
                         match(full_text,unhex({{event:String}})) AS evt
                  FROM tweets_serving PREWHERE is_retweet=0 AND {WINDOW})"""
    result = store._rows(
        sql,
        name=rf"(?i)\b(?:{name})\b".encode().hex(),
        event=rf"(?i)(?:{event})".encode().hex(),
        start=start.isoformat(),
        end=end.isoformat(),
    )[0]
    return {k: int(v) for k, v in result.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("outputs/popular-all"))
    args = p.parse_args()
    store = ClickHouse()
    try:
        snapshot = store.assert_snapshot()
        for key, (name, event) in PROBES.items():
            item = json.loads((args.input / (key + ".json")).read_text())
            assert item["retrieval"]["archive_snapshot"] == snapshot
            bins = item["retrieval"]["bins"]
            start, end = (
                datetime.fromisoformat(bins[0]["start"]),
                datetime.fromisoformat(bins[-1]["end"]),
            )
            epsilon = timedelta(microseconds=1)
            windows = {
                "registered": (start, end),
                "30d_before": (start - timedelta(days=30), start - epsilon),
                "30d_after": (end + epsilon, end + timedelta(days=30)),
            }
            print(
                json.dumps(
                    {
                        "claim": key,
                        "subject_pattern": name,
                        "event_pattern": event,
                        "windows": {
                            k: {
                                "start": a.isoformat(),
                                "end": b.isoformat(),
                                **count(store, name, event, a, b),
                            }
                            for k, (a, b) in windows.items()
                        },
                    }
                )
            )
    finally:
        store.close()


if __name__ == "__main__":
    main()
