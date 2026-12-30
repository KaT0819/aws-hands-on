# 閲覧者 1 人の契約の状態を書き換える。例: python contract.py expired --viewer active
import argparse

from report_gate import viewers
from report_gate.settings import stores


def main():
    parser = argparse.ArgumentParser(description="契約の状態を書き換える")
    parser.add_argument("status", choices=["active", "expired"])
    parser.add_argument("--viewer", default="active", help="seed.py が作った閲覧者の名前")
    parser.add_argument("--store", choices=["dynamodb", "kvs", "both"], default="dynamodb")
    args = parser.parse_args()
    key = viewers.digest(viewers.load()[args.viewer])
    targets = stores()
    for name in ["dynamodb", "kvs"] if args.store == "both" else [args.store]:
        targets[name].set(key, args.status)
        print(f"{name}: {args.viewer} の契約を {args.status} にしました")


if __name__ == "__main__":
    main()
