# 指定した閲覧者としてページを開き、結果を 1 行ずつ表示する。
# 例: python view.py /open/report.html /fetch/report.html --viewer none active expired
import argparse

from report_gate import viewers
from report_gate.settings import required
from report_gate.stats import pad
from report_gate.web import Session, classify


def main():
    parser = argparse.ArgumentParser(description="閲覧者としてページを開く")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--viewer", nargs="+", default=["active"], help="閲覧者の名前。none は Cookie なし")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--verbose", action="store_true", help="応答のヘッダーの一部と本文の先頭も表示する")
    args = parser.parse_args()
    tokens = viewers.load()
    session = Session(required("SITE_DOMAIN"))
    for path in args.paths:
        for name in args.viewer:
            for _ in range(args.repeat):
                res = session.get(path, None if name == "none" else tokens[name])
                cache = res.headers.get("x-cache", "-")
                print(f"{path:28} {name:12} {res.status}  {pad(classify(res), 24)}[x-cache: {cache}]  {res.ms:.0f} ms", flush=True)
                if args.verbose:
                    for header in ("cache-control", "content-type", "x-agent-authz-error"):
                        if header in res.headers:
                            print(f"    {header}: {res.headers[header]}")
                    print("    " + res.body.decode("utf-8", "replace")[:300].replace("\n", " "))


if __name__ == "__main__":
    main()
