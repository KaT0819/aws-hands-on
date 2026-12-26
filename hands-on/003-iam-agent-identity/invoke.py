"""Runtime A と B を呼び出し、S3 の読み取りが許可されたか拒否されたかを表にする。

使い方:
    python invoke.py            表を表示する。期待と違う行があれば、終了コード 1 で終わる
    python invoke.py --json     表のあとに、エージェントの応答の全体も表示する
    python invoke.py --attempts 1   403 のときに再試行しない（テンプレートを削除したあとの確認に使う）

期待する結果は、infra/ の restrict_to_agent_a の値から決める。
期待が拒否の行は、権限による拒否（AccessDenied）のときだけ期待どおりとする。ほかのエラーは、期待と違う行として数える。
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 引数の解釈に使う。
import argparse
# エージェントの応答は JSON で返る。
import json
# 終了コードを返すために使う。
import sys

# boto3 が返すエラーの型。
from botocore.exceptions import ClientError

# 表の作成と、期待との照合。
from agent_identity import naming, report
# 403 のあいだ、待って再試行する処理。
from agent_identity.retry import call_with_retry, is_access_denied
# セッション、設定、表示の共通の処理。
from common import aws_session, load_settings, say, show
# 名前から Runtime を探す処理。
from runtimes import find_runtime

# テンプレートや証明ポリシーを変えた直後は、数分のあいだ呼び出しが 403 になることがある。
# 30 秒おきに 10 回（約 5 分）まで待ち、それでも 403 なら設定の誤りとして扱う。
RETRY_ATTEMPTS = 10
RETRY_WAIT_SECONDS = 30


def invoke(data, runtime_arn: str, name: str, attempts: int = RETRY_ATTEMPTS) -> dict:
    """Runtime を 1 回呼び出し、エージェントの応答（辞書）を返す。呼び出しのあと、セッションを止める。"""
    # 呼び出しごとに新しいセッション ID を使う。セッションごとに、新しい microVM でエージェントが起動する。
    session_id = naming.new_session_id(name)

    def call() -> dict:
        response = data.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            qualifier="DEFAULT",
            runtimeSessionId=session_id,
            contentType="application/json",
            # エージェントは payload の中身を使わない。
            payload=json.dumps({}).encode(),
        )
        return json.loads(response["response"].read())

    # 403 のあいだは、何回目かを表示して待つ。
    outcome = call_with_retry(
        call,
        is_access_denied,
        attempts=attempts,
        wait_seconds=RETRY_WAIT_SECONDS,
        on_retry=lambda attempt, error: say(f"{name}: {attempt} 回目は 403（{error}）。{RETRY_WAIT_SECONDS} 秒待って再試行する。"),
    )
    say(f"{name}: {outcome.attempts} 回目の呼び出しで応答を得た。")

    # 課金を止めるため、アイドルのタイムアウトを待たずにセッションを終える。
    data.stop_runtime_session(agentRuntimeArn=runtime_arn, qualifier="DEFAULT", runtimeSessionId=session_id)
    return outcome.value


def main() -> int:
    """Runtime を順に呼び出し、表を表示して、期待と照らす。"""
    parser = argparse.ArgumentParser(description="Runtime A と B を呼び出し、許可と拒否を表にする。")
    parser.add_argument("--json", action="store_true", help="エージェントの応答の全体も表示する")
    parser.add_argument("--attempts", type=int, default=RETRY_ATTEMPTS, help="403 のときに呼び出しを試す回数の上限")
    args = parser.parse_args()

    settings = load_settings()
    session = aws_session()
    # Runtime の検索は制御プレーン、呼び出しはデータプレーン（bedrock-agentcore）の API で行う。
    control = session.client("bedrock-agentcore-control")
    data = session.client("bedrock-agentcore")

    # Runtime ごとに呼び出して、応答を集める。
    responses: dict[str, dict] = {}
    for name in settings.runtime_names:
        runtime = find_runtime(control, name)
        if runtime is None:
            sys.exit(f"Runtime {name} がない。先に python runtimes.py create を実行する。")
        try:
            responses[name] = invoke(data, runtime["agentRuntimeArn"], name, args.attempts)
        except ClientError as error:
            # 再試行しても呼び出せなかった場合は、エラーの文面を表示して止める。
            say(f"{name}: 呼び出しに失敗した。{error}")
            return 1

    # 表を表示する。
    rows = report.build_rows(responses)
    say("")
    say(f"バケットポリシー: {'Runtime A の ID だけを許可' if settings.restricted else 'なし（ロールの権限だけで判定）'}")
    say(report.format_table(rows))

    # 応答の全体（呼び出し元の ARN、エラーの文面）を表示する。
    if args.json:
        for name, response in responses.items():
            show(f"{name} の応答", response)

    # 期待と違う行があれば、表示して終了コード 1 で終わる。
    problems = report.mismatches(rows, report.expectation(settings.runtime_names, restricted=settings.restricted))
    say("")
    if problems:
        say("期待と違う結果:")
        for problem in problems:
            say(f"  {problem}")
        return 1
    say("すべて期待どおり。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
