# 3 つの方式の表示時間（最初の 1 バイトまで）を、同じ接続で 1 回ずつ交互に測る。
import argparse
from collections import Counter

from report_gate import viewers
from report_gate.settings import required
from report_gate.stats import pad, summarize
from report_gate.web import Session

MODES = {"確認なし": "/open/report.html", "KeyValueStore": "/kvs/report.html", "cf.fetch()": "/fetch/report.html"}


def main():
    parser = argparse.ArgumentParser(description="表示時間を測る")
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    token = viewers.load()["active"]
    session = Session(required("SITE_DOMAIN"))
    # 測る前に各方式を 5 回ずつ開き、キャッシュと Lambda の実行環境を用意する。
    for _ in range(5):
        for path in MODES.values():
            session.get(path, token)

    samples = {mode: [] for mode in MODES}
    pops, skipped = Counter(), Counter()
    order = list(MODES.items())
    for number in range(args.count):
        # 先頭の方式を毎回ずらし、順番による偏りをなくす。
        shift = number % len(order)
        for mode, path in order[shift:] + order[:shift]:
            res = session.get(path, token)
            # 接続を作り直した回と、キャッシュから返らなかった回は、集計に入れずに数える。
            if res.new_connection or res.status != 200 or not res.cached:
                skipped[f"{mode} {res.status} {res.headers.get('x-cache', '-')}"] += 1
                continue
            samples[mode].append(res.ms)
            pops[res.pop] += 1

    base = summarize(samples["確認なし"])["median"]
    widths = [15, 6, 12, 20, 12, 12, 12]
    rows = [["方式", "回数", "中央値", "95 パーセンタイル", "最小", "最大", "中央値の差"]]
    for mode, values in samples.items():
        s = summarize(values)
        times = [f"{s[name]:.1f} ms" for name in ("median", "p95", "min", "max")]
        rows.append([mode, str(s["count"]), *times, f"+{s['median'] - base:.1f} ms"])
    for row in rows:
        print("".join(pad(cell, width, right=i > 0) for i, (cell, width) in enumerate(zip(row, widths))))
    print("応答したエッジ:", dict(pops))
    print("集計から外した回:", dict(skipped) or "なし")


if __name__ == "__main__":
    main()
