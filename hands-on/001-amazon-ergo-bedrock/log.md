# 作業の記録

このハンズオンの準備で行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。記事（[article.md](article.md)）は、この記録を基に書きます。

- 実行結果に含まれるアカウント ID は `123456789012` に置き換えています。
- 2026-12-16 の時点で、Amazon Bedrock のモデルを呼び出して応答を得た試行はありません。07 のとおり、認証が通っていないためです。

## 01. 公式ドキュメントで仕様を確かめる（成功）

- 操作: モデルカード、発表、「Use Amazon Ergo-1.0 with coding tools」を読んだ。
- 結果: コードに反映した点は次の 3 つ。
  - 基のモデル ID は呼べない。
    > Use an inference profile ID, not the base model ID, in all API calls. The base model ID `amazon.ergo-1.0` cannot be called directly.
  - 出力の上限は 8,192 以上にする。
    > Set an output limit of at least 8,192 tokens. Amazon Ergo-1.0 uses some of that limit for reasoning before it answers.
  - Converse の応答は、推論のブロックのあとに回答が続く（公式のサンプルコードのコメント）。
    > The assistant message holds a reasoning block followed by the answer text.
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0-coding-tools.html>
- 反映: 既定のモデル ID を `global.amazon.ergo-1.0`、`maxTokens` の既定を 8192 にした。出力は `text` を持つブロックだけを取り出す。

## 02. 東京リージョンからグローバルのプロファイルを呼べるかを調べる（未解決）

- 操作: モデルカードの「Regional Availability」の表を読んだ。
- 結果: `ap-northeast-1` (Tokyo) の行は、Global の列に印がある。「Regional availability by models」のページは、取得した本文では表のセルが空で、読み取れなかった。
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html>
- 残り: 東京からの呼び出しを実行して確かめる。

## 03. 比較対象のモデルを選ぶ（1 回やり直し）

- 操作: Amazon Bedrock のモデルカードと料金のページで、コーディングとエージェントの用途のモデルの ID、料金、提供の形を調べた。
- 結果（料金は Standard、100 万トークンあたり）:

  | モデル | モデル ID | 入力 | 出力 | 判断 |
  | --- | --- | ---: | ---: | --- |
  | Qwen3 Coder Next | `qwen.qwen3-coder-next` | $0.50 | $1.20 | 採用。コーディング向け、Active |
  | DeepSeek V3.2 | `deepseek.v3.2` | $0.62 | $1.85 | 採用（やり直しのあと）。Active |
  | GLM 5 | `zai.glm-5` | $1.00 | $3.20 | 最初に採用し、あとで外した（11） |
  | GLM 5.4 | `global.zai.glm-5.4` | $1.40 | $4.40 | 見送り。利用できる顧客が限られる |
  | GLM 5.3 | `global.zai.glm-5.3` | $1.68 | $5.28 | 見送り。同上 |
  | Kimi K3 | `global.moonshotai.kimi-k3` | $3.00 | $15.00 | 見送り。出力の単価が Ergo の 5 倍 |
  | Claude Haiku 5.5 | `global.anthropic.claude-haiku-5-5` | 未確認 | 未確認 | 見送り。料金を確かめられなかった |

- GLM 5.4 と GLM 5.3 を見送った根拠（モデルカード）:
  > Access to this model is limited to eligible customers. For more information, contact your AWS account team.
- Claude Haiku 5.5 の料金は、モデルカードが料金のページを参照しており、料金のページの Anthropic の表は取得した本文に含まれなかった。ブラウザで確かめれば候補に戻せる。
- 料金は、Qwen3 Coder Next と DeepSeek V3.2 と GLM 5 が米国のリージョンで呼ぶ場合の値。
- 出典: <https://aws.amazon.com/bedrock/pricing/>、各モデルカード

## 04. テストを先に書き、失敗を確かめる（想定した失敗）

- 操作: 費用の計算、集計、表の生成、課題、実行の処理のテストを書き、実装の前に実行した。
- 結果:
  ```text
  E   ModuleNotFoundError: No module named 'ergo_bench.tasks'
  6 errors in 0.16s
  ```
- 直した内容: `ergo_bench/` を実装した。
- 再実行の結果: `66 passed in 0.14s`

## 05. テストの実行中に、意図せず Amazon Bedrock を呼んだ（失敗）

- 操作: 「料金が分からないモデルを指定した場合は実行しない」というテストを先に書き、実装の前に `pytest` を実行した。テストは `compare.main(["--models", "unknown.model"])` を `--dry-run` なしで呼ぶ内容だった。
- 結果: `5 failed, 79 passed in 1.30s`。実行を止める処理がまだなかったため、`compare.py` が boto3 のクライアントを作り、Converse を 6 回呼んだ。生成された `results/report.md` の内容は次のとおり。
  ```text
  - 呼び出し元のリージョン: ap-northeast-1
  | `global.amazon.ergo-1.0` | qa | 1 | — | — | — | — | 0 | — | — | 1 回: AccessDeniedException |
  | `unknown.model` | qa | 1 | — | — | — | — | 0 | — | — | 1 回: ValidationException |
  ```
  3 つの課題とも同じ結果で、`AccessDeniedException` が 3 回、`ValidationException` が 3 回。応答は得られず、記録されたトークン数は 0。エラーメッセージの原文は、生データを削除したため残っていない。
- 原因: 2 つある。
  - テストから AWS に到達できる構造だった。クライアントの生成が `main` の中にあり、差し替えられなかった。
  - プロファイルを指定していなかったため、boto3 が共有の設定ファイルの `default` プロファイルを使った。
    > `AWS_PROFILE`: The default profile to use, if any. If no value is specified, Boto3 attempts to search the shared credentials file and the config file for the `default` profile.
- 出典: <https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html>
- 直した内容:
  - `tests/conftest.py` で、すべてのテストに対して `boto3.Session` と `boto3.client` を、呼ぶと失敗する関数に差し替えた。
  - クライアントの生成を `create_client` に分け、`main` の引数で差し替えられるようにした。
  - 生成された `results/report.md` と `results/raw/records.json` を削除した。
- 再実行の結果: `86 passed`。`results/` に新しいファイルは作られなかった。
- こうした方がよい: AWS を呼ぶコードのテストは、最初のテストを書く前に、認証情報を読む経路を止める。

## 06. 費用の上限を実行の前に確かめる（成功）

- 操作: すべての呼び出しが `maxTokens` に達した場合の出力の費用を求め、`--max-cost-usd`（既定は 1.00）を超える場合は実行しないようにした。
- 結果:
  ```text
  $ python compare.py --dry-run --models qwen.qwen3-coder-next,deepseek.v3.2 --runs 2
  モデル: global.amazon.ergo-1.0, qwen.qwen3-coder-next, deepseek.v3.2
  課題: qa, codegen, tool / 実行回数: 2 / 最大出力トークン: 8192
  実行の数（モデル × 課題 × 回数）: 18
  出力の費用の上限（すべての呼び出しが最大出力トークンに達した場合。入力の分を含まない）: 0.7930 USD
  --dry-run のため、AWS を呼ばずに終了します。
  ```

## 07. `hands-on` プロファイルの認証を確かめる（失敗、未解決）

- 操作:
  ```bash
  aws configure list-profiles | grep -cx 'hands-on'
  aws sts get-caller-identity --profile hands-on --query Arn --output text
  ```
- 結果: プロファイルは存在する（1 件）。認証は失敗した。
  ```text
  aws: [ERROR]: Error when retrieving token from sso: Token has expired and refresh failed
  ```
- 原因: IAM Identity Center（SSO）のトークンの期限が切れている。
- 直す操作: `aws sso login --profile hands-on` を実行し、ブラウザで認証する。この操作は利用者本人が行う。
- 再実行の結果: 時間を置いて再度実行し、同じエラーだった。このため、最小の呼び出しと比較は実行していない。
- 補足: このプロファイルの既定のリージョンは `us-west-2`。Qwen3 Coder Next の `bedrock-runtime` でのリージョン内推論は、モデルカードの表では `us-west-2` が対象外のため、手順では `AWS_REGION=us-east-1` を指定する。

## 08. boto3 が `AWS_REGION` を読み取らない（レビューの指摘、再現した）

- 操作: `invoke_minimal.py` は `boto3.client("bedrock-runtime")` と書き、手順では `export AWS_REGION=us-east-1` としていた。指摘を受けて、設定ファイルを読まない状態で確かめた。
  ```bash
  env -u AWS_DEFAULT_REGION AWS_REGION=eu-west-1 AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \
    python -c "import boto3, botocore; print(botocore.__version__, boto3.Session().region_name)"
  ```
- 結果: `1.45.0 None`。`AWS_REGION` は使われなかった。
- 原因: boto3 がリージョンとして読み取る環境変数は `AWS_DEFAULT_REGION`。
  > Only the configuration settings listed below can be set using environment variables.
  >
  > `AWS_DEFAULT_REGION`: The default AWS Region to use, for example, `us-west-1` or `us-west-2`.
- 出典: <https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html>
- 影響: 手順どおりに実行すると、プロファイルの既定のリージョン（07 のとおり `us-west-2`）から呼ぶことになっていた。
- 直した内容: `region_name=os.environ.get("AWS_REGION") or None` を渡す。`compare.py` は、最初から `AWS_REGION` を読んで `region_name` に渡していた。
- 再実行の結果: 同じ条件で `boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION") or None).meta.region_name` が `eu-west-1` を返した。

## 09. ツールの引数が文字列でない場合に例外になる（レビューの指摘、再現した）

- 操作: モデルが `{"item": ["apple", "orange"]}` のような引数を返した場合を、テストで再現した。
- 結果:
  ```text
  TypeError: unhashable type: 'list'
  ```
- 原因: 引数の型を確かめずに、辞書のキーとして使っていた。ツールのスキーマは `item` を文字列と定義しているが、モデルが作る引数がスキーマに沿う保証はない。
- 直した内容: 引数がオブジェクトでない場合と、`item` が文字列でない場合に、例外ではなく `{"error": ...}` をモデルに返す。
- 再実行の結果: 追加した 5 件を含め、テストが成功した。

## 10. 値の置き換えが、計測した数値を書き換える（レビューの指摘、再現した）

- 操作: 生データは、JSON にした文字列の全体を置き換えの関数に通してから保存していた。小数部が 12 桁の値で確かめた。
  ```bash
  python -c "import json; from ergo_bench.redact import redact; print(redact(json.dumps({'elapsed_seconds': 0.000244140625})))"
  ```
- 結果: `{"elapsed_seconds": 0.123456789012}`。応答時間がダミーのアカウント ID に置き換わった。
- 原因: 12 桁の数字を探す正規表現が、小数点の直後の 12 桁にも一致する。
- 直した内容: JSON にする前に、文字列の値だけを置き換える `redact_value` を追加した。
- 再実行の結果: 同じ値が `0.000244140625` のまま保存されることを、テストで確かめた。
- あわせて直した点:
  - 料金に `NaN` を書くと、大小の比較で `decimal.InvalidOperation` になり、設定の誤りとして表示されなかった。有限の数でない値を、読み込みの時点で誤りとして扱う。
  - 失敗した呼び出しの待ち時間が、応答時間に含まれていなかった。含めるようにした。
  - 表の統計値が成功した実行だけを対象とすることを、表の下に書くようにした。

## 11. 比較対象の GLM 5 を外す（レビューの指摘、公式ドキュメントで確かめた）

- 操作: GLM 5 は、モデルカードでライフサイクルが Legacy（2026-10-25 から、EOL は 2027-04-25）だった。03 では、料金が Ergo に最も近いことを理由に採用していた。
- 結果: Legacy のモデルは、新規の利用者が使い始められない。
  > New customers can't use Legacy models and existing customers may lose access to Legacy models after 15 days of inactivity.
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-lifecycle-legacy.html>
- 直した内容: 比較対象を `qwen.qwen3-coder-next` と `deepseek.v3.2` にした。`pricing.json` の GLM 5 の項目には、Legacy であることを書いた。
- こうした方がよい: 比較対象を選ぶときは、料金と ID に加えて、モデルカードの「Model lifecycle」を確かめる。
- 補足: 同じページの「Models with a scheduled EOL date」の一覧に GLM 5 は載っておらず、モデルカードの記載と一致しない。リージョンごとの状態は `GetFoundationModel` の `modelLifecycle` で確かめられる。

## 実行のあとに確かめること

- `global.amazon.ergo-1.0` を `us-east-1` と `ap-northeast-1` から呼べるか。
- DeepSeek V3.2 は、モデルカードで出力の上限が「8K」と書かれている。`maxTokens` が 8192 で受け付けられるか。
- Qwen3 Coder Next のモデルカードは、`bedrock-runtime` の対応機能にツール呼び出しを挙げていない（`bedrock-mantle` の側に「Client-side tool calling」がある）。Converse の `toolConfig` が使えるか。
- 比較対象のモデルを初めて使うアカウントで、追加の手続きが必要か。
