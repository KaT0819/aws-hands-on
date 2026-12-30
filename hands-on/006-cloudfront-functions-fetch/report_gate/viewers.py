# 閲覧者の Cookie の値を作り、手元のファイルに置く。
import hashlib
import json
import os
import secrets
from pathlib import Path

# Cookie の値を置くファイル。.gitignore でコミットの対象から外している。
DEFAULT_PATH = Path(__file__).resolve().parents[1] / ".viewers.json"
# 契約を切ってから止まるまでの時間を測るときの、閲覧者の数。
TRIALS = 10


def roster():
    # 閲覧者の名前と、最初の契約の状態。
    people = {
        "active": {"status": "active"},  # 契約中
        "expired": {"status": "expired"},  # 契約切れ
        "fault-error": {"status": "active", "fault": "error"},  # 契約中。確認先がエラーになる
        "fault-slow": {"status": "active", "fault": "slow"},  # 契約中。確認先が 2 秒かかる
    }
    # 時間の測定用。1 回ごとに別の閲覧者を使い、前の回の影響を受けないようにする。
    for number in range(1, TRIALS + 1):
        people[f"trial-{number:02}"] = {"status": "active"}
    return people


def create(names):
    # 推測できないように、暗号用の乱数から 32 バイトの値を作る。
    return {name: secrets.token_urlsafe(32) for name in names}


def digest(token):
    # DynamoDB と KeyValueStore には、値そのものではなく、このハッシュ値を置く。
    return hashlib.sha256(token.encode()).hexdigest()


def save(tokens, path=DEFAULT_PATH):
    # 自分だけが読めるファイルにする。既にあるファイルの権限も直す。
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as file:
        json.dump(tokens, file)


def load(path=DEFAULT_PATH):
    if not Path(path).exists():
        raise SystemExit("閲覧者のファイルがありません。先に seed.py を実行してください。")
    return json.loads(Path(path).read_text())
