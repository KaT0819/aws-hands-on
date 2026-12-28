"""CloudTrail のイベント履歴から、エージェントの ID がどこに記録されているかを調べる。

使い方:
    python cloudtrail.py                 実行ロールの AssumeRole を、ID の有無と識別子ごとに数える
    python cloudtrail.py --calls         ID の付いたセッションごとに、そのセッションが行った呼び出しも一覧にする
    python cloudtrail.py --raw           ID の付いた AssumeRole のイベントを 1 件、JSON で表示する（トークンは除く）
    python cloudtrail.py --minutes 120   さかのぼる時間を変える（既定は 90 分）

このスクリプトは、証跡のログを読まない。イベント履歴（lookup-events）だけを使う。イベントが出るまでに、数分から 15 分ほどかかる。
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 引数の解釈に使う。
import argparse
# イベントの本体は JSON の文字列で返る。
import json
# 終了コードを返すために使う。
import sys
# 検索する時間の範囲を作るために使う。
from datetime import datetime, timedelta, timezone

# イベントから ID とセッションの対応を取り出す処理。
from agent_identity import trail
# セッション、設定、表示の共通の処理。
from common import aws_session, load_settings, say, show


def lookup(cloudtrail, attribute: str, value: str, start: datetime) -> list[dict]:
    """イベント履歴を、属性 1 つ（イベント名、アクセスキー ID など）で検索する。"""
    events: list[dict] = []
    # 結果は複数のページに分かれて返るため、すべてのページを読む。
    for page in cloudtrail.get_paginator("lookup_events").paginate(
        LookupAttributes=[{"AttributeKey": attribute, "AttributeValue": value}],
        StartTime=start,
        EndTime=datetime.now(timezone.utc),
    ):
        events.extend(page.get("Events", []))
    return events


def main() -> int:
    """AssumeRole のイベントを調べ、必要に応じてセッションごとの呼び出しも調べる。"""
    parser = argparse.ArgumentParser(description="CloudTrail のイベント履歴で、エージェントの ID を確かめる。")
    parser.add_argument("--minutes", type=int, default=90, help="さかのぼる時間（分）")
    parser.add_argument("--calls", action="store_true", help="ID の付いたセッションごとの呼び出しも一覧にする")
    parser.add_argument("--raw", action="store_true", help="ID の付いた AssumeRole のイベントを 1 件、JSON で表示する")
    args = parser.parse_args()

    settings = load_settings()
    # エージェントを動かしたリージョンのイベント履歴を調べる。AgentCore は、そのリージョンの STS を呼ぶ。
    cloudtrail = aws_session().client("cloudtrail")
    start = datetime.now(timezone.utc) - timedelta(minutes=args.minutes)

    # 1. AssumeRole のイベントを検索し、このハンズオンの実行ロールのものだけを残す。
    #    イベント履歴には onBehalfOf で絞る検索がないため、イベント名で検索してから中身を読む。
    events = lookup(cloudtrail, "EventName", "AssumeRole", start)
    sessions = trail.role_sessions(events, settings.execution_role_arn)
    say(f"実行ロールの AssumeRole: {len(sessions)} 件（過去 {args.minutes} 分）")

    # 2. セッション名ごとに、ID 付きと ID なしの件数を数える。
    say("")
    say(f"{'セッション名':<34}  ID 付き  ID なし")
    for name, count in trail.count_by_session_name(sessions).items():
        # Runtime の作成時のセッション（BedrockAgentCore-<UUID>）は数が多いため、1 行にまとめる。
        say(f"{name:<40}  {count['with_identity']:>7}  {count['without_identity']:>7}")

    # 3. ID の付いた AssumeRole を一覧にする。同じロールを使うエージェントを、識別子で見分けられる。
    say("")
    say("ID の付いた AssumeRole（userIdentity.onBehalfOf.subject）:")
    for session in trail.with_identity(sessions):
        say(f"  {session.event_time}  {session.session_name}  {trail.mask_access_key(session.access_key_id)}")
        say(f"    {session.subject}")

    # 4. 同じロールのセッションを、ID ごとに数える。
    say("")
    say("ID ごとの件数:")
    for subject, count in trail.count_by_subject(sessions).items():
        say(f"  {count:>2} 件 {subject}")

    # 5. ID の付いたイベントを 1 件、そのまま表示する。セッショントークンは除く。
    if args.raw:
        for event in events:
            record = json.loads(event["CloudTrailEvent"])
            request = record.get("requestParameters") or {}
            if request.get("roleArn") == settings.execution_role_arn and (record.get("userIdentity") or {}).get("onBehalfOf"):
                show("ID の付いた AssumeRole のイベント", trail.without_secrets(record))
                break

    # 6. ID の付いたセッションごとに、セッション名で検索して、そのセッションが行った呼び出しを一覧にする。
    #    検索の属性 Username には、ロールのセッション名を指定する。
    #    S3 の GetObject はデータイベントのため、イベント履歴には出ない。
    if args.calls:
        for name in trail.session_names(trail.with_identity(sessions)):
            calls = trail.session_calls(lookup(cloudtrail, "Username", name, start))
            say("")
            say(f"セッション {name} の呼び出し: {len(calls)} 件")
            for call in calls:
                mark = "onBehalfOf あり" if call.has_identity else "onBehalfOf なし"
                say(f"  {call.event_time}  {call.event_source:<31}  {call.event_name:<33}  {trail.mask_access_key(call.access_key_id)}  {mark}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
