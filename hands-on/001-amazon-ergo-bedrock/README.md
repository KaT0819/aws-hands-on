# 001 Amazon Ergo を Amazon Bedrock で呼び、近い価格帯のモデルと比べる

Amazon Ergo-1.0 を Amazon Bedrock の Converse API で呼び、同じ課題を比較対象のモデルにも解かせて、応答時間、トークン数、費用の見積もり、出力を並べます。

- 対象: Amazon Bedrock、Amazon Ergo-1.0
- 仕様と料金を確かめた日: 2026-12-16
- 記事の下書き: [article.md](article.md)
- 作業の記録: [log.md](log.md)（失敗した試行を含む）
- 状態: Amazon Ergo-1.0 の呼び出しは、まだ成功していません。検証に使ったアカウントでは、AWS Organizations のサービスコントロールポリシー（SCP）がクロスリージョン推論の振り分け先を拒否します（log.md の 14）。比較対象の 2 つのモデルは、`us-west-2` から呼べることを確かめました（log.md の 15）。

## 目的

- Amazon Ergo-1.0 を、クロスリージョン推論のプロファイルを使って Converse API で呼ぶ。
- ツール呼び出し（クライアント側のツール）を含む課題を解かせる。
- 近い価格帯のモデルと、応答時間、入出力トークン数、費用の見積もり、出力を比べる。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: `us-west-2`（オレゴン）。Ergo の 2 種類のプロファイルの呼び出し元にでき、比較対象の 2 つのモデルもリージョン内推論で呼べます。3 つのモデルを同じリージョンから呼ぶため、`us-east-1` は使いません。
- Python 3.10 以上
- 必要な権限（IAM のアクション）: `bedrock:InvokeModel`。Amazon Bedrock は、Converse API の呼び出しを `bedrock:InvokeModel` として認可します。

権限のポリシーの例です。アカウント ID の位置は `*` にしています。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:*:*:inference-profile/global.amazon.ergo-1.0",
        "arn:aws:bedrock:*::foundation-model/amazon.ergo-1.0",
        "arn:aws:bedrock:us-west-2::foundation-model/deepseek.v3.2",
        "arn:aws:bedrock:us-west-2::foundation-model/minimax.minimax-m2.5"
      ]
    }
  ]
}
```

Ergo の 2 行は、公式ドキュメント「Use Amazon Ergo-1.0 with coding tools」のポリシーから、このハンズオンで使うリソースだけを残したものです。グローバルのプロファイルは複数のリージョンに振り分けるため、基盤モデルのリージョンを `*` にしています。

### AWS Organizations でリージョンを制限している場合

SCP で使えるリージョンを制限しているアカウントでは、上の権限があっても、Ergo の呼び出しが `AccessDeniedException`（`with an explicit deny in a service control policy`）になります。Ergo はクロスリージョン推論だけに対応しており、リージョン内推論に切り替える方法はありません。組織の管理者が、次のどちらかを SCP に反映する必要があります。

- グローバルのプロファイル（`global.amazon.ergo-1.0`）: `aws:RequestedRegion` の許可の一覧に `unspecified` を足すか、`bedrock:InferenceProfileArn` の条件で推論プロファイルを例外にする。
- 米国のプロファイル（`us.amazon.ergo-1.0`）: 振り分け先になる米国のリージョンのすべてを許可するか、同じ条件で例外にする。

出典: [Global cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html) の「Service Control Policy requirements for Global cross-Region inference」

## ファイル

| ファイル | 内容 |
| --- | --- |
| `invoke_minimal.py` | Converse API で 1 回呼ぶ最小の例 |
| `compare.py` | 比較の実行。結果を `results/report.md` に書き出す |
| `ergo_bench/` | AWS を呼ばない処理（費用の計算、集計、表の生成、値の置き換え）と、クライアントを引数で受け取る実行の処理 |
| `pricing.json` | 100 万トークンあたりの料金と出典 |
| `tests/` | pytest のテスト。AWS を呼ばない（boto3 のセッションを作ると失敗する） |
| `log.md` | 試行の記録 |
| `images/` | 記事のスクリーンショットと、必要な画面の一覧 |

## 手順

### 1. 準備

```bash
cd hands-on/001-amazon-ergo-bedrock
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

### 2. 認証の確認

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2
aws sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/123456789012/'
```

`sed` は、表示されるアカウント ID を `123456789012` に置き換えます。「Token has expired」と表示された場合は、`aws sso login --profile hands-on` を実行します。

boto3 は `AWS_REGION` を読み取りません（読み取るのは `AWS_DEFAULT_REGION`）。このハンズオンのスクリプトは、`AWS_REGION` を読んで boto3 に引数で渡します。

### 3. 最小の呼び出し

```bash
python invoke_minimal.py "Amazon Bedrock の Converse API を 3 文で説明してください。"
```

### 4. 比較

AWS を呼ばずに、実行の計画と、出力の費用の上限を表示します。

```bash
python compare.py --dry-run --models deepseek.v3.2,minimax.minimax-m2.5 --runs 2
```

実行します。

```bash
python compare.py --models deepseek.v3.2,minimax.minimax-m2.5 --runs 2
```

- 課題は 3 種類です: `qa`（通常の質問）、`codegen`（コード生成）、`tool`（ツール呼び出し）。
- `tool` の課題は、ローカルの固定の値を返す 2 つのツールを使います。正しい答え（合計 760 円、みかんの在庫が不足）が決まっているため、出力に期待する値が含まれるかを記録します。
- `compare.py` は、すべての呼び出しが出力トークンの上限に達した場合の出力の費用を求め、`--max-cost-usd`（既定は 1.00）を超える場合は実行しません。
- 料金が `pricing.json` にないモデルを指定した場合は、費用の上限を求められないため実行しません。料金を追加してから実行します。

主な引数と環境変数です。引数を優先します。

| 引数 | 環境変数 | 既定 |
| --- | --- | --- |
| `--ergo-model-id` | `ERGO_MODEL_ID` | `global.amazon.ergo-1.0` |
| `--models` | `COMPARE_MODEL_IDS` | なし（Ergo だけを実行） |
| `--region` | `AWS_REGION`、`AWS_DEFAULT_REGION` | boto3 の既定の解決 |
| `--profile` | `AWS_PROFILE` | boto3 の既定の解決 |
| `--runs` | — | 1 |
| `--max-tokens` | — | 8192 |
| `--tasks` | — | すべて |
| `--max-cost-usd` | — | 1.00 |

## 結果

### Amazon Ergo-1.0

2026-12-16 に `us-west-2` から 2 種類のプロファイルを 1 回ずつ呼び、どちらも SCP の明示的な拒否で失敗しました。応答は得られず、トークンの消費はありません。エラー文と原因は log.md の 14 に書いています。

| モデル ID | 結果 | 拒否されたリソース |
| --- | --- | --- |
| `global.amazon.ergo-1.0` | `AccessDeniedException` | `arn:aws:bedrock:::foundation-model/amazon.ergo-1.0`（リージョンの指定がない ARN） |
| `us.amazon.ergo-1.0` | `AccessDeniedException` | `arn:aws:bedrock:us-west-1::foundation-model/amazon.ergo-1.0` |

【実行後に記入】SCP の変更のあとに、3 つのモデルで `compare.py` を実行し、`results/report.md` の集計の表をここと記事に載せます。

### 比較対象の 2 つのモデル（確認の実行）

比較対象だけを、`us-west-2` から課題ごとに 1 回ずつ呼んだ結果です（2026-12-16）。Ergo を含まず、実行回数も 1 回のため、モデルの比較には使いません。`maxTokens` の 8,192 と `toolConfig` が受け付けられること、コンソールでの申請などの手続きを行わずに呼べることを確かめる目的で実行しました。

| モデル | 課題 | 応答時間（秒） | 入力トークン | 出力トークン | 費用の見積もり（USD） | 呼び出し回数 | 期待する値 | 停止理由 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `deepseek.v3.2` | qa | 47.70 | 56 | 138 | 0.000290 | 1 | — | end_turn |
| `minimax.minimax-m2.5` | qa | 18.94 | 78 | 1231 | 0.001501 | 1 | — | end_turn |
| `deepseek.v3.2` | codegen | 37.82 | 103 | 475 | 0.000943 | 1 | — | end_turn |
| `minimax.minimax-m2.5` | codegen | 6.75 | 115 | 906 | 0.001122 | 1 | — | end_turn |
| `deepseek.v3.2` | tool | 15.36 | 1817 | 393 | 0.001854 | 3 | 含む | end_turn |
| `minimax.minimax-m2.5` | tool | 24.96 | 3847 | 1633 | 0.003114 | 5 | 含む | end_turn |

## 費用

料金（Standard、オンデマンド、100 万トークンあたり、2026-12-16 に確認）です。

| モデル ID | 入力 | 出力 | 適用の条件 | 出典 |
| --- | ---: | ---: | --- | --- |
| `global.amazon.ergo-1.0` | $1.00 | $3.00 | グローバルのクロスリージョン推論 | [モデルカード](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html) |
| `deepseek.v3.2` | $0.62 | $1.85 | 米国の 3 リージョン（`us-west-2` を含む） | [料金のページ](https://aws.amazon.com/bedrock/pricing/) |
| `minimax.minimax-m2.5` | $0.30 | $1.20 | 米国の 3 リージョン（`us-west-2` を含む） | [料金のページ](https://aws.amazon.com/bedrock/pricing/) |

- 上の手順（3 モデル、3 課題、2 回ずつ）の出力の費用の上限は 0.79 USD です。すべての呼び出しが `maxTokens` の 8,192 に達し、ツール呼び出しの課題が呼び出し回数の上限（6 回）まで続いた場合の値で、入力の分を含みません。
- Ergo を米国のプロファイル（`us.amazon.ergo-1.0`、出力 $3.30）で呼ぶ場合、同じ手順の上限は 0.83 USD です。
- 実績（2026-12-16 まで）: 費用の見積もりで約 0.009 USD です。比較対象の 2 つのモデルの確認の実行（6 回）の合計で、応答の `usage` のトークン数に料金を掛けた値です。請求額ではありません。Ergo の 2 回の呼び出しは拒否されたため、トークンの消費はありません。
- 3 つのモデルでの実行の実績: 【実行後に記入】
- リソースを作らないため、実行のあとに継続する費用はありません。

## 片付け

- AWS のリソースを作っていないため、削除するものはありません。
- ハンズオンのために権限のポリシーを足した場合は、外します。
- 手元の `.venv/` と `results/raw/` は、不要になったら削除します。

## 実行結果を公開するときの扱い

- `results/report.md` と `results/raw/records.json` は、書き出すときに文字列の中の 12 桁の数字を `123456789012` に、アクセスキー ID とメールアドレスをダミーの値に置き換えます。
- AWS のエラーメッセージは ARN を含むことがあるため、`report.md` にはエラーコードだけを書きます。
- `results/raw/` はコミットしません。`report.md` は、内容を確かめてからコミットします。

## 参考資料

- [Amazon Ergo-1.0（モデルカード）](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html)
- [Use Amazon Ergo-1.0 with coding tools](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0-coding-tools.html)
- [Amazon Ergo open weight foundation model is now available on Amazon Bedrock](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-ergo-open-weight-foundation-model-amazon-bedrock/)
- [DeepSeek V3.2（モデルカード）](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-deepseek-deepseek-v3-2.html)
- [MiniMax M2.5（モデルカード）](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-minimax-minimax-m2-5.html)
- [Global cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)
- [Amazon Bedrock の料金](https://aws.amazon.com/bedrock/pricing/)
