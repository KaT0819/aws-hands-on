# 契約を切ってから、表示が止まるまでの時間を測る。閲覧者 10 人の契約を、3 秒ずつずらして切る。
# 1 人が止まってから次の人を切ると、KeyValueStore の更新の周期に合ってしまい、いつも同じ長さになるため。
import argparse
import time

from report_gate import viewers
from report_gate.settings import required, stores
from report_gate.stats import pad, summarize
from report_gate.web import Session

PATHS = {"dynamodb": "/fetch/report.html", "kvs": "/kvs/report.html"}
LABELS = {"dynamodb": "cf.fetch()", "kvs": "KeyValueStore"}


def reset(session, store, name, tokens):
    # 全員を契約中に戻し、全員にキャッシュから表示されるまで待つ。
    keys = {viewers.digest(token): "active" for token in tokens.values()}
    if name == "kvs":
        store.set_many(keys)  # 1 回の呼び出しで、まとめて書く
    else:
        for key, status in keys.items():
            store.set(key, status)
    limit = time.perf_counter() + 90
    waiting = list(tokens.values())
    while waiting:
        waiting = [t for t in waiting if not ((r := session.get(PATHS[name], t)).status == 200 and r.cached)]
        if time.perf_counter() > limit:
            raise SystemExit("契約中に戻したあと、表示されるようになりません")
        if waiting:
            time.sleep(1)


def measure(session, store, name, tokens, interval):
    start = time.perf_counter()
    todo, cut, shown, results = list(tokens), {}, dict.fromkeys(tokens, 0), {}
    while len(results) < len(tokens):
        if time.perf_counter() - start > 180:
            raise SystemExit("180 秒たっても、全員は止まりませんでした")
        # 決めた間隔で、次の人の契約を切る。書き込みの応答を受け取った時点を 0 とする。
        if todo and time.perf_counter() - start >= interval * len(cut):
            viewer = todo.pop(0)
            store.set(viewers.digest(tokens[viewer]), "expired")
            cut[viewer] = time.perf_counter()
        # 契約を切った人のうち、まだ表示されている人のページを開く。
        for viewer in [v for v in cut if v not in results]:
            sent = time.perf_counter()
            status = session.get(PATHS[name], tokens[viewer]).status
            if status == 403:
                results[viewer] = (sent - cut[viewer], sent - start)
            elif status == 200:
                shown[viewer] += 1
        time.sleep(0.05)
    for viewer, (seconds, at) in results.items():
        print(f"{pad(LABELS[name], 13)} {viewer}  切ってから止まるまで {seconds:5.1f} 秒  その間に表示された回数 {shown[viewer]:3}  （測定の開始から {at:5.1f} 秒の時点）")
    s = summarize([seconds for seconds, _ in results.values()])
    print(f"{pad(LABELS[name], 13)} 中央値 {s['median']:.1f} 秒  最小 {s['min']:.1f} 秒  最大 {s['max']:.1f} 秒（{s['count']} 回）", flush=True)


def main():
    parser = argparse.ArgumentParser(description="契約を切ってから止まるまでの時間を測る")
    parser.add_argument("--store", choices=["dynamodb", "kvs"], nargs="+", default=["dynamodb", "kvs"])
    parser.add_argument("--interval", type=float, default=3, help="契約を切る間隔（秒）")
    args = parser.parse_args()
    tokens = {name: token for name, token in viewers.load().items() if name.startswith("trial-")}
    session, targets = Session(required("SITE_DOMAIN")), stores()
    for name in args.store:
        reset(session, targets[name], name, tokens)
        # cf.fetch() はすぐに止まるため、間隔を空けない。
        measure(session, targets[name], name, tokens, args.interval if name == "kvs" else 0)


if __name__ == "__main__":
    main()
