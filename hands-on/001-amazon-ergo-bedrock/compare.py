"""Amazon Ergo と比較対象のモデルに同じ課題を解かせ、結果を Markdown にまとめる。

使い方:
    AWS_PROFILE=hands-on AWS_REGION=us-west-2 \
        python compare.py --models deepseek.v3.2,minimax.minimax-m2.5 --runs 2

    python compare.py --dry-run    # AWS を呼ばずに、実行の計画だけを表示する

処理の流れ:
    1. 引数と環境変数から設定を決める（ergo_bench/config.py）
    2. 出力の費用の上限を求め、上限を超える場合は実行しない（ergo_bench/pricing.py）
    3. モデルと課題の組ごとに Converse API を呼ぶ（ergo_bench/runner.py）
    4. 記録を集計して Markdown にする（ergo_bench/metrics.py、ergo_bench/report.py）
    5. アカウント ID などを置き換えて保存する（ergo_bench/redact.py）
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# コマンドラインの引数を解釈する。
import argparse
# 実行ごとの記録を JSON で保存する。
import json
# 環境変数を読む。
import os
# 終了コードを返し、標準エラー出力に書く。
import sys
# dataclass の記録を dict に変える。
from dataclasses import asdict
# 実行日を結果に書く。
from datetime import date
# 費用の上限は Decimal で比べる。
from decimal import Decimal
# ファイルのパスを扱う。
from pathlib import Path
# 型の注釈に使う。
from typing import Any, Callable

# 設定の決定（引数と環境変数）。
from ergo_bench.config import Config, resolve_config
# 実行の記録と集計。
from ergo_bench.metrics import RunRecord, summarize
# 料金表の読み込みと、費用の上限の計算。
from ergo_bench.pricing import load_price_table, output_cost_upper_bound
# アカウント ID などの置き換え。
from ergo_bench.redact import redact_value
# Markdown の生成。
from ergo_bench.report import render_report
# Converse の呼び出しと、ツール呼び出しの往復。
from ergo_bench.runner import DEFAULT_MAX_TURNS, run_task
# 課題の定義。
from ergo_bench.tasks import select_tasks

# このファイルがあるディレクトリ。pricing.json と results/ の既定の場所に使う。
HERE = Path(__file__).resolve().parent


def parse_args(argv: list[str]) -> argparse.Namespace:
    # モデル ID、リージョン、プロファイルは、既定値をここに書かない（default を指定しない）。
    # 引数がない場合に環境変数を見る処理は、resolve_config にまとめている。
    # 説明には、このファイルの先頭の docstring の 1 行目を使う。
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Ergo の推論プロファイルの ID。
    parser.add_argument("--ergo-model-id", help="既定: 環境変数 ERGO_MODEL_ID、なければ global.amazon.ergo-1.0")
    # 比較対象のモデル ID。
    parser.add_argument("--models", help="比較対象のモデル ID（カンマ区切り）。既定: 環境変数 COMPARE_MODEL_IDS")
    # 呼び出し元のリージョン。
    parser.add_argument("--region", help="既定: 環境変数 AWS_REGION、AWS_DEFAULT_REGION")
    # 認証に使うプロファイル名。
    parser.add_argument("--profile", help="既定: 環境変数 AWS_PROFILE")
    # 実行回数。増やすと、費用の上限も同じ割合で増える。
    parser.add_argument("--runs", type=int, help="課題ごとの実行回数（既定: 1）")
    # 出力トークンの上限。
    parser.add_argument("--max-tokens", type=int, help="出力トークンの上限（既定: 8192）")
    # 実行する課題。
    parser.add_argument("--tasks", help="実行する課題の ID（カンマ区切り）。既定: すべて")
    # 料金表のファイル。
    parser.add_argument("--pricing", type=Path, default=HERE / "pricing.json")
    # 結果を書き出すディレクトリ。
    parser.add_argument("--out-dir", type=Path, default=HERE / "results")
    # 費用の上限。文字列から Decimal に直接変え、float の誤差を入れない。
    parser.add_argument(
        "--max-cost-usd",
        type=Decimal,
        default=Decimal("1.00"),
        help="出力の費用の上限（USD）。見込みの上限がこの値を超える場合は実行しない（既定: 1.00）",
    )
    # 計画だけを表示するフラグ。
    parser.add_argument("--dry-run", action="store_true", help="AWS を呼ばずに計画を表示する")
    # 引数を解釈した結果を返す。
    return parser.parse_args(argv)


def write_results(out_dir: Path, records: list[RunRecord], report: str) -> None:
    """結果を 2 つのファイルに保存する。

    - raw/records.json: 実行ごとの記録。エラーメッセージを含むため、コミットしない（.gitignore の対象）。
    - report.md: 集計の表と出力。内容を確かめたうえでコミットする。
    """
    # 生データの置き場所。
    raw_dir = out_dir / "raw"
    # ディレクトリがなければ作る。すでにある場合はそのまま使う。
    raw_dir.mkdir(parents=True, exist_ok=True)
    # AWS のエラーメッセージは、呼び出し元の ARN（アカウント ID を含む）を含むことがある。
    # コミットしないファイルでも、誤って共有した場合に備えて置き換えてから保存する。
    # JSON にした文字列の全体を置き換えると、小数部が 12 桁の数値（応答時間など）も書き換わるため、
    # JSON にする前に、文字列の値だけを置き換える。
    raw = json.dumps(redact_value([asdict(r) for r in records]), ensure_ascii=False, indent=2)
    # 生データを保存する。
    (raw_dir / "records.json").write_text(raw + "\n", encoding="utf-8")
    # Markdown の結果を保存する。render_report の中で置き換えを済ませている。
    (out_dir / "report.md").write_text(report, encoding="utf-8")


def create_client(config: Config) -> Any:
    """bedrock-runtime のクライアントを作る。AWS の認証情報を読むのはこの関数だけ。

    クライアントの生成を 1 つの関数に分けているのは、テストで差し替えるため。
    テストは client_factory に偽のクライアントを渡し、AWS を呼ばずに main の全体を通す。
    """
    # boto3 の読み込みを関数の中に置き、--dry-run とテストでは読み込まないようにしている。
    import boto3
    from botocore.config import Config as BotoConfig

    # プロファイルとリージョンを、設定から明示して渡す。
    # boto3 は環境変数 AWS_REGION を読み取らない（読み取るのは AWS_DEFAULT_REGION）ため、
    # resolve_config が AWS_REGION を読み、ここで region_name として渡している。
    # どちらも None の場合は、boto3 の既定の解決（default プロファイルなど）を使う。
    # https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html
    session = boto3.Session(profile_name=config.profile, region_name=config.region)
    # モデルの呼び出しに使うサービス名は "bedrock-runtime"。
    return session.client(
        "bedrock-runtime",
        config=BotoConfig(
            # 出力が長い場合、応答が返るまでの時間が boto3 の既定の読み取りタイムアウト（60 秒）を超えることがある。
            read_timeout=600,
            # 再試行の待ち時間が応答時間の測定に混ざらないよう、再試行を 1 回に抑える。
            # total_max_attempts は、最初の呼び出しを含む回数（2 = 最初の 1 回 + 再試行 1 回）。
            # Config に渡す max_attempts は最初の呼び出しを含まない回数で、意味が違う。
            # https://boto3.amazonaws.com/v1/documentation/api/latest/guide/retries.html
            retries={"total_max_attempts": 2, "mode": "standard"},
        ),
    )


def main(argv: list[str], client_factory: Callable[[Config], Any] = create_client) -> int:
    # コマンドラインの引数を解釈する。
    args = parse_args(argv)

    # --- 1. 設定を決める ---------------------------------------------------
    # 設定の誤り（存在しない課題の ID、0 以下の回数、料金表の書式の誤り）は、
    # AWS を呼ぶ前に検出して終了する。終了コード 2 は、使い方の誤りを表す。
    try:
        # 引数を優先し、なければ環境変数を使って、設定を決める。
        config: Config = resolve_config(
            env=os.environ,
            ergo_model_id=args.ergo_model_id,
            models=args.models,
            region=args.region,
            profile=args.profile,
            runs=args.runs,
            max_tokens=args.max_tokens,
            tasks=args.tasks,
        )
        # 実行する課題を選ぶ。
        tasks = select_tasks(config.task_ids)
        # 料金表を読む。
        prices = load_price_table(args.pricing)
    except ValueError as exc:
        # 誤りの内容を標準エラー出力に書いて終了する。
        print(f"設定に誤りがあります: {exc}", file=sys.stderr)
        return 2

    # --- 2. 費用の上限を求める ---------------------------------------------
    # 出力トークンは maxTokens を超えないため、
    #   出力の単価 × maxTokens × 呼び出しの回数
    # が、出力の費用の上限になる。
    # 1 回の実行あたりの呼び出しの回数は、ツールなしの課題が 1 回、
    # ツール呼び出しの課題が最大 DEFAULT_MAX_TURNS 回（モデルがツールを要求するたびに呼び直すため）。
    # 入力トークンの数は事前に決まらないため、この上限には含めていない。
    # 1 回の実行で Converse を呼ぶ回数の最大値を、課題の全体について合計する。
    calls_per_run = sum(DEFAULT_MAX_TURNS if t.tools else 1 for t in tasks)
    # 全モデルの、出力の費用の上限を求める。料金が分からないモデルがあると None になる。
    bound = output_cost_upper_bound(
        config.model_ids,
        calls_per_run=calls_per_run,
        runs=config.runs,
        max_tokens=config.max_tokens,
        prices=prices,
    )
    # 実行の計画を表示する。--dry-run でも、ここまでは同じ内容を表示する。
    print(f"モデル: {', '.join(config.model_ids)}")
    print(f"課題: {', '.join(t.id for t in tasks)} / 実行回数: {config.runs} / 最大出力トークン: {config.max_tokens}")
    print(f"実行の数（モデル × 課題 × 回数）: {len(config.model_ids) * len(tasks) * config.runs}")
    # 料金表にないモデルを調べる。
    unknown = [m for m in config.model_ids if m not in prices]
    # 料金表にないモデルごとに、注意を表示する。
    for model_id in unknown:
        print(f"注意: {model_id} の料金が {args.pricing.name} にないため、費用の見積もりは空欄になります。")
    # 上限を計算できた場合は、表示する。
    if bound is not None:
        print(f"出力の費用の上限（すべての呼び出しが最大出力トークンに達した場合。入力の分を含まない）: {bound:.4f} USD")
    # --dry-run の場合は、クライアントを作らずに終了する。
    if args.dry_run:
        print("--dry-run のため、AWS を呼ばずに終了します。")
        return 0

    # ここから先は AWS を呼ぶ。その前に、費用の上限を確かめる。
    # 料金が分からないモデルは上限を求められないため、料金を追加するまで実行しない。
    if unknown:
        print(
            f"料金が分からないモデルがあるため、費用の上限を求められません: {', '.join(unknown)}。"
            f"{args.pricing.name} に料金を追加してください。",
            file=sys.stderr,
        )
        return 2
    # 上限が --max-cost-usd を超える場合は、実行しない。
    if bound > args.max_cost_usd:
        print(
            f"出力の費用の上限 {bound:.4f} USD が --max-cost-usd {args.max_cost_usd} を超えるため、実行しません。"
            "--runs を減らすか、--max-cost-usd を上げてください。",
            file=sys.stderr,
        )
        return 2

    # --- 3. モデルを呼ぶ ---------------------------------------------------
    # クライアントを作る。認証情報を読むのは、ここが最初。
    client = client_factory(config)

    # 実行ごとの記録を入れるリスト。
    records: list[RunRecord] = []
    # ループの順序は「回 → 課題 → モデル」。
    # 同じ課題を 3 つのモデルが続けて解くため、時間帯による混み具合の差がモデルの間で偏りにくい。
    # （「モデル → 課題 → 回」の順にすると、モデルごとに実行の時間帯が分かれる）
    for run_index in range(config.runs):
        for task in tasks:
            for model_id in config.model_ids:
                # run_task は例外を投げず、失敗もエラーコードを持つ記録として返す。
                # 1 つのモデルが権限の不足などで失敗しても、ほかのモデルの測定を続けられる。
                record = run_task(client, model_id, task, max_tokens=config.max_tokens)
                # 記録を足す。
                records.append(record)
                # 進み具合を 1 行で表示する。失敗の場合はエラーコードを付ける。
                status = "成功" if record.ok else f"失敗（{record.error_code}）"
                print(f"[{run_index + 1}/{config.runs}] {task.id} / {model_id}: {status} {record.elapsed_seconds:.2f} 秒")

    # --- 4. 集計して保存する -----------------------------------------------
    # 結果を読む人が条件を再現できるよう、実行の条件を表の前に書く。
    # リージョンは、設定の値ではなく、クライアントが実際に使った値（client.meta.region_name）を書く。
    report = render_report(
        summarize(records, prices),
        records,
        conditions={
            # 料金とモデルの挙動は変わるため、いつの結果かを書く。
            "実行日": date.today().isoformat(),
            "呼び出し元のリージョン": client.meta.region_name,
            "API": "Converse（bedrock-runtime）",
            "課題ごとの実行回数": str(config.runs),
            "出力トークンの上限（maxTokens）": str(config.max_tokens),
            "応答時間": "Converse の呼び出しにかかった時間の合計（クライアント側で測定。ツールの実行時間を含まない）",
        },
    )
    # 生データと Markdown を保存する。
    write_results(args.out_dir, records, report)
    # 保存した場所を表示する。
    print(f"結果を {args.out_dir / 'report.md'} に書き出しました。")
    # 1 件でも失敗した実行がある場合は、終了コードを 1 にする。
    return 0 if all(r.ok for r in records) else 1


# このファイルを直接実行した場合だけ、main を呼ぶ。テストから import した場合は呼ばない。
if __name__ == "__main__":
    # main の戻り値を、プロセスの終了コードにする。
    sys.exit(main(sys.argv[1:]))
