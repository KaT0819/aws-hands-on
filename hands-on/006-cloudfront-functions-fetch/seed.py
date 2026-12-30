# 閲覧者の Cookie の値を作り、契約の状態を DynamoDB と KeyValueStore に入れる。
from report_gate import viewers
from report_gate.settings import stores


def main():
    roster = viewers.roster()
    # 値は手元のファイルにだけ置き、画面には出さない。
    tokens = viewers.create(roster)
    viewers.save(tokens)
    targets = stores()
    # DynamoDB には、契約の状態と、失敗を試すための印を入れる。
    for name, attributes in roster.items():
        targets["dynamodb"].put(viewers.digest(tokens[name]), attributes)
    # KeyValueStore には、契約の状態だけを 1 回の呼び出しでまとめて入れる。
    targets["kvs"].set_many({viewers.digest(tokens[name]): a["status"] for name, a in roster.items()})
    print(f"{len(roster)} 人分の契約を入れました: {', '.join(roster)}")


if __name__ == "__main__":
    main()
