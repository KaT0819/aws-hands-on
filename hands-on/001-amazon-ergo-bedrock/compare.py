"""Amazon Ergo と比較対象のモデルに同じ課題を解かせ、結果を Markdown にまとめる。

使い方:
    AWS_PROFILE=hands-on AWS_REGION=us-east-1 \
        python compare.py --models qwen.qwen3-coder-next,zai.glm-5 --runs 3

    python compare.py --dry-run    # AWS を呼ばずに、実行の計画だけを表示する
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, Callable

from ergo_bench.config import Config, resolve_config
from ergo_bench.metrics import RunRecord, summarize
from decimal import Decimal

from ergo_bench.pricing import load_price_table, output_cost_upper_bound
from ergo_bench.redact import redact_value
from ergo_bench.report import render_report
from ergo_bench.runner import DEFAULT_MAX_TURNS, run_task
from ergo_bench.tasks import select_tasks

HERE = Path(__file__).resolve().parent


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ergo-model-id", help="既定: 環境変数 ERGO_MODEL_ID、なければ global.amazon.ergo-1.0")
    parser.add_argument("--models", help="比較対象のモデル ID（カンマ区切り）。既定: 環境変数 COMPARE_MODEL_IDS")
    parser.add_argument("--region", help="既定: 環境変数 AWS_REGION、AWS_DEFAULT_REGION")
    parser.add_argument("--profile", help="既定: 環境変数 AWS_PROFILE")
    parser.add_argument("--runs", type=int, help="課題ごとの実行回数（既定: 1）")
    parser.add_argument("--max-tokens", type=int, help="出力トークンの上限（既定: 8192）")
    parser.add_argument("--tasks", help="実行する課題の ID（カンマ区切り）。既定: すべて")
    parser.add_argument("--pricing", type=Path, default=HERE / "pricing.json")
    parser.add_argument("--out-dir", type=Path, default=HERE / "results")
    parser.add_argument(
        "--max-cost-usd",
        type=Decimal,
        default=Decimal("1.00"),
        help="出力の費用の上限（USD）。見込みの上限がこの値を超える場合は実行しない（既定: 1.00）",
    )
    parser.add_argument("--dry-run", action="store_true", help="AWS を呼ばずに計画を表示する")
    return parser.parse_args(argv)


def write_results(out_dir: Path, records: list[RunRecord], report: str) -> None:
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    # 数値を書き換えないよう、JSON にする前に文字列の値だけを置き換える。
    raw = json.dumps(redact_value([asdict(r) for r in records]), ensure_ascii=False, indent=2)
    (raw_dir / "records.json").write_text(raw + "\n", encoding="utf-8")
    (out_dir / "report.md").write_text(report, encoding="utf-8")


def create_client(config: Config) -> Any:
    """bedrock-runtime のクライアントを作る。AWS の認証情報を読むのはこの関数だけ。"""
    import boto3  # --dry-run では boto3 を読み込まない
    from botocore.config import Config as BotoConfig

    session = boto3.Session(profile_name=config.profile, region_name=config.region)
    return session.client(
        "bedrock-runtime",
        # 応答時間の測定に再試行の待ち時間が混ざらないよう、再試行を 1 回に抑える。
        config=BotoConfig(read_timeout=600, retries={"max_attempts": 2, "mode": "standard"}),
    )


def main(argv: list[str], client_factory: Callable[[Config], Any] = create_client) -> int:
    args = parse_args(argv)
    try:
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
        tasks = select_tasks(config.task_ids)
        prices = load_price_table(args.pricing)
    except ValueError as exc:
        print(f"設定に誤りがあります: {exc}", file=sys.stderr)
        return 2

    calls_per_run = sum(DEFAULT_MAX_TURNS if t.tools else 1 for t in tasks)
    bound = output_cost_upper_bound(
        config.model_ids,
        calls_per_run=calls_per_run,
        runs=config.runs,
        max_tokens=config.max_tokens,
        prices=prices,
    )
    print(f"モデル: {', '.join(config.model_ids)}")
    print(f"課題: {', '.join(t.id for t in tasks)} / 実行回数: {config.runs} / 最大出力トークン: {config.max_tokens}")
    print(f"実行の数（モデル × 課題 × 回数）: {len(config.model_ids) * len(tasks) * config.runs}")
    unknown = [m for m in config.model_ids if m not in prices]
    for model_id in unknown:
        print(f"注意: {model_id} の料金が {args.pricing.name} にないため、費用の見積もりは空欄になります。")
    if bound is not None:
        print(f"出力の費用の上限（すべての呼び出しが最大出力トークンに達した場合。入力の分を含まない）: {bound:.4f} USD")
    if args.dry_run:
        print("--dry-run のため、AWS を呼ばずに終了します。")
        return 0
    if unknown:
        print(
            f"料金が分からないモデルがあるため、費用の上限を求められません: {', '.join(unknown)}。"
            f"{args.pricing.name} に料金を追加してください。",
            file=sys.stderr,
        )
        return 2
    if bound > args.max_cost_usd:
        print(
            f"出力の費用の上限 {bound:.4f} USD が --max-cost-usd {args.max_cost_usd} を超えるため、実行しません。"
            "--runs を減らすか、--max-cost-usd を上げてください。",
            file=sys.stderr,
        )
        return 2

    client = client_factory(config)

    records: list[RunRecord] = []
    for run_index in range(config.runs):
        for task in tasks:
            for model_id in config.model_ids:
                record = run_task(client, model_id, task, max_tokens=config.max_tokens)
                records.append(record)
                status = "成功" if record.ok else f"失敗（{record.error_code}）"
                print(f"[{run_index + 1}/{config.runs}] {task.id} / {model_id}: {status} {record.elapsed_seconds:.2f} 秒")

    report = render_report(
        summarize(records, prices),
        records,
        conditions={
            "実行日": date.today().isoformat(),
            "呼び出し元のリージョン": client.meta.region_name,
            "API": "Converse（bedrock-runtime）",
            "課題ごとの実行回数": str(config.runs),
            "出力トークンの上限（maxTokens）": str(config.max_tokens),
            "応答時間": "Converse の呼び出しにかかった時間の合計（クライアント側で測定。ツールの実行時間を含まない）",
        },
    )
    write_results(args.out_dir, records, report)
    print(f"結果を {args.out_dir / 'report.md'} に書き出しました。")
    return 0 if all(r.ok for r in records) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
