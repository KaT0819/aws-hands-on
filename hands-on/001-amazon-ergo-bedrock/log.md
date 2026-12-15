# 作業の記録

このハンズオンの準備で行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- 実行結果に含まれるアカウント ID は `123456789012` に置き換えています。
- 01〜11 は、リージョンを `us-east-1`、比較対象を Qwen3 Coder Next と DeepSeek V3.2 としていた時点の記録です。12 でリージョンを `us-west-2` に、13 で比較対象を変えました。01〜11 の本文は、当時の内容のまま残しています。
- 2026-12-16 の時点で、Amazon Ergo-1.0 を呼び出して応答を得た試行はありません（14、17）。比較対象の 2 つのモデルは、応答を得ました（15）。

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

## 02. 東京リージョンからグローバルのプロファイルを呼べるかを調べる（対象外にした）

- 操作: モデルカードの「Regional Availability」の表を読んだ。
- 結果: `ap-northeast-1` (Tokyo) の行は、Global の列に印がある。「Regional availability by models」のページは、取得した本文では表のセルが空で、読み取れなかった。
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html>
- 残り: 12 でリージョンを `us-west-2` に決めたため、東京からの呼び出しは、このハンズオンの対象外にした。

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

## 07. `hands-on` プロファイルの認証を確かめる（失敗、あとで解決）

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
- 再実行の結果: 時間を置いて再度実行し、同じエラーだった。利用者が `aws sso login --profile hands-on` を実行したあとは、認証が通った（14）。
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

## 12. リージョンを `us-west-2` に変える（方針の変更）

- 操作: このリポジトリのハンズオンで使うリージョンを、オレゴン（`us-west-2`）に決めた。オレゴンで使えないサービス、機能、モデルだけ、バージニア北部（`us-east-1`）を使う。コード、README、雛形のコマンドの例を `AWS_REGION=us-west-2` に書き換えた。
- 確かめたこと: Ergo のモデルカードの「Regional Availability」の表で、`us-west-2` は Geo と Global の両方の列に印がある。2 種類のプロファイルのどちらも、`us-west-2` を呼び出し元にできる。
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html>
- 影響: Qwen3 Coder Next は、`bedrock-runtime` のリージョン内推論で `us-west-2` が対象外のため、比較対象を選び直した（13）。

## 13. 比較対象を `us-west-2` から呼べるモデルに選び直す（やり直し）

- 操作: モデルカードの「Regional Availability」の表と料金のページで、`us-west-2` の `bedrock-runtime` からリージョン内推論で呼べ、Converse に対応し、ライフサイクルが Active のモデルを調べた。
- 結果（料金は Standard、100 万トークンあたり、米国のリージョン）:

  | モデル | モデル ID | 入力 | 出力 | 判断 |
  | --- | --- | ---: | ---: | --- |
  | DeepSeek V3.2 | `deepseek.v3.2` | $0.62 | $1.85 | 採用。`us-west-2` のリージョン内推論に対応、Active |
  | MiniMax M2.5 | `minimax.minimax-m2.5` | $0.30 | $1.20 | 採用。エージェントとツール呼び出しの用途、`us-west-2` のリージョン内推論に対応、Active |
  | Qwen3 Coder Next | `qwen.qwen3-coder-next` | $0.50 | $1.20 | 外した。`bedrock-runtime` のリージョン内推論は `us-east-1`、`eu-west-2`、`ap-southeast-2` だけ |
  | GLM 5 | `zai.glm-5` | $1.00 | $3.20 | 見送り。`us-west-2` で呼べるが Legacy（11） |
  | GLM 5.4、GLM 5.3 | `global.zai.glm-5.4` など | $1.40〜 | $4.40〜 | 見送り。利用できる顧客が限られる（03） |
  | Kimi K3 | `global.moonshotai.kimi-k3` | $3.00 | $15.00 | 見送り。出力の単価が Ergo の 5 倍で、費用の上限が 1 USD を超える |
  | Claude Haiku 5.5 | `global.anthropic.claude-haiku-5-5` | 未確認 | 未確認 | 見送り。料金を確かめられなかった（03） |

- 判断: 採用した 2 つは、どちらも `us-west-2` から呼べる。Qwen3 Coder Next だけを `us-east-1` から呼ぶ案は、リージョンの違いが応答時間に影響するため採らなかった。モデルごとにリージョンを変える処理は実装していない。
- 出典: <https://aws.amazon.com/bedrock/pricing/>、<https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-deepseek-deepseek-v3-2.html>、<https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-minimax-minimax-m2-5.html>
- 費用の上限（3 モデル、3 課題、2 回ずつ）:
  ```text
  $ python compare.py --dry-run --models deepseek.v3.2,minimax.minimax-m2.5 --runs 2
  モデル: global.amazon.ergo-1.0, deepseek.v3.2, minimax.minimax-m2.5
  課題: qa, codegen, tool / 実行回数: 2 / 最大出力トークン: 8192
  実行の数（モデル × 課題 × 回数）: 18
  出力の費用の上限（すべての呼び出しが最大出力トークンに達した場合。入力の分を含まない）: 0.7930 USD
  --dry-run のため、AWS を呼ばずに終了します。
  ```

## 14. Ergo の呼び出しが、サービスコントロールポリシーで拒否される（失敗、未解決）

- 操作: 認証が通ったことを確かめてから、最小の例を実行した。
  ```bash
  export AWS_PROFILE=hands-on
  export AWS_REGION=us-west-2
  aws sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/123456789012/'
  python invoke_minimal.py
  ```
- 結果（1 回目、`global.amazon.ergo-1.0`）: 失敗した。ロール名、セッション名、組織とポリシーの ID は伏せている。
  ```text
  botocore.errorfactory.AccessDeniedException: An error occurred (AccessDeniedException) when calling the Converse operation: User: arn:aws:sts::123456789012:assumed-role/<ロール名>/<セッション名> is not authorized to perform: bedrock:InvokeModel on resource: arn:aws:bedrock:::foundation-model/amazon.ergo-1.0 with an explicit deny in a service control policy: arn:aws:organizations::123456789012:policy/<組織の ID>/service_control_policy/<ポリシーの ID>
  ```
- 原因: 権限の不足ではなく、AWS Organizations の SCP による明示的な拒否。拒否されたリソースは、リージョンの指定がない ARN（`arn:aws:bedrock:::foundation-model/...`）。グローバルのプロファイルでは、この ARN に対する認可が `aws:RequestedRegion` を `unspecified` として評価される。リージョンの許可の一覧に `unspecified` がない SCP は、この評価を拒否する。
  > When a request uses a Global cross-Region inference profile, Amazon Bedrock evaluates authorization for the inference profile resource, the foundation model in the source Region, and the Region-agnostic global foundation model ARN `arn:aws:bedrock:::foundation-model/...`, for which `aws:RequestedRegion` is `unspecified`.
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html>
- 直した操作（2 回目）: 米国のリージョンの間だけで振り分ける、米国のプロファイルに変えて実行した。
  ```bash
  ERGO_MODEL_ID=us.amazon.ergo-1.0 python invoke_minimal.py
  ```
- 再実行の結果: 失敗した。拒否されたリソースが `us-west-1` の基盤モデルに変わった。
  ```text
  ... is not authorized to perform: bedrock:InvokeModel on resource: arn:aws:bedrock:us-west-1::foundation-model/amazon.ergo-1.0 with an explicit deny in a service control policy: ...
  ```
- 原因（2 回目）: 地理的なプロファイルでは、振り分け先になり得るリージョンのすべてで、基盤モデルに対する認可が評価される。振り分け先の 1 つを SCP が拒否していると、リクエストは失敗する。
  > For a geographic inference profile, Amazon Bedrock evaluates the foundation model in the source Region and in each possible destination Region. The control denies the request if you don't govern any one of those destination Regions.
- 出典: <https://repost.aws/knowledge-center/bedrock-access-denied-exception>
- 画像: 2 回の実行の出力（伏せたあと）。

  ![invoke_minimal.py が AccessDeniedException で失敗した端末の出力](images/02-terminal-invoke-minimal-denied.png)

- 判断: ここで Ergo の呼び出しを止めた。Ergo はクロスリージョン推論だけに対応しており、リージョン内推論に切り替える方法がない。SCP は組織の管理者が意図して設定した制限であり、許可されたリージョンに振り分けられるまで再試行を繰り返す方法は採らない。2 回の呼び出しは応答を得ておらず、トークンの消費はない。
- 解決に必要な変更（組織の管理者が行う）: 次のどちらか。
  - グローバルのプロファイルを使う場合: SCP のリージョンの許可の一覧に `unspecified` を足す。または、`bedrock:InferenceProfileArn` の条件で、推論プロファイル経由の `bedrock:InvokeModel` を例外にする。
  - 米国のプロファイルを使う場合: 振り分け先の米国のリージョン（モデルカードでは 4 つ）のすべてを許可する。または、同じ条件で例外にする。
- こうした方がよい: クロスリージョン推論だけに対応するモデルを試す前に、アカウントが属する組織の SCP がリージョンを制限していないかを確かめる。IAM の権限だけを確かめても、この失敗は予測できない。

## 15. 比較対象の 2 つのモデルを `us-west-2` から呼ぶ（成功）

- 操作: 14 の拒否がリージョン内推論にも及ぶかを確かめるため、比較対象の 2 つだけを 1 回ずつ実行した。`compare.py` は 1 つ目のモデルを `--ergo-model-id` で受け取るため、次のように指定した。結果は、リポジトリの外のディレクトリに書き出した。
  ```bash
  python compare.py --ergo-model-id deepseek.v3.2 --models minimax.minimax-m2.5 --runs 1 --out-dir <リポジトリの外のディレクトリ>
  ```
- 結果: 6 回とも成功した。
  ```text
  モデル: deepseek.v3.2, minimax.minimax-m2.5
  課題: qa, codegen, tool / 実行回数: 1 / 最大出力トークン: 8192
  実行の数（モデル × 課題 × 回数）: 6
  出力の費用の上限（すべての呼び出しが最大出力トークンに達した場合。入力の分を含まない）: 0.1999 USD
  [1/1] qa / deepseek.v3.2: 成功 47.70 秒
  [1/1] qa / minimax.minimax-m2.5: 成功 18.94 秒
  [1/1] codegen / deepseek.v3.2: 成功 37.82 秒
  [1/1] codegen / minimax.minimax-m2.5: 成功 6.75 秒
  [1/1] tool / deepseek.v3.2: 成功 15.36 秒
  [1/1] tool / minimax.minimax-m2.5: 成功 24.96 秒
  ```

  | モデル | 課題 | 入力トークン | 出力トークン | 費用の見積もり（USD） | 呼び出し回数 | 期待する値 | 停止理由 |
  | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
  | `deepseek.v3.2` | qa | 56 | 138 | 0.000290 | 1 | — | end_turn |
  | `minimax.minimax-m2.5` | qa | 78 | 1231 | 0.001501 | 1 | — | end_turn |
  | `deepseek.v3.2` | codegen | 103 | 475 | 0.000943 | 1 | — | end_turn |
  | `minimax.minimax-m2.5` | codegen | 115 | 906 | 0.001122 | 1 | — | end_turn |
  | `deepseek.v3.2` | tool | 1817 | 393 | 0.001854 | 3 | 含む | end_turn |
  | `minimax.minimax-m2.5` | tool | 3847 | 1633 | 0.003114 | 5 | 含む | end_turn |

- 画像: 実行の出力（伏せたあと）。

  ![比較対象の 2 つのモデルを実行した端末の出力](images/03-terminal-compare-two-models.png)

- 分かったこと:
  - SCP が拒否するのは、クロスリージョン推論の振り分け先に対する評価で、`us-west-2` のリージョン内推論は拒否されない。
  - DeepSeek V3.2 と MiniMax M2.5 は、モデルカードで出力の上限が「8K」と書かれている。どちらも `maxTokens` が 8192 のリクエストを受け付けた。
  - どちらのモデルカードも、`bedrock-runtime` の対応機能にツール呼び出しを挙げていない。Converse の `toolConfig` は、どちらでも使えた。ツール呼び出しの課題で、DeepSeek V3.2 は Converse を 3 回、MiniMax M2.5 は 5 回呼び、どちらも出力に `760` と `不足` を含んだ。
  - コンソールでの申請などの手続きを行わずに、最初の呼び出しから応答を得た。このアカウントで過去に同じモデルを使ったことがあるかは、確かめていない。
- 費用の見積もり: 6 回の合計で約 0.009 USD（`usage` のトークン数に料金を掛けた値。請求額ではない）。
- 注意: この結果は Ergo を含まず、実行回数も 1 回のため、モデルの比較には使わない。DeepSeek V3.2 の `qa` は出力が 138 トークンで 47.70 秒かかっており、1 回の値では、初回の呼び出しに固有の待ち時間かどうかを判断できない。

## 16. `boto3` の再試行の回数の指定を直す（ドキュメントで確かめた）

- 操作: `compare.py` は `Config(retries={"max_attempts": 2, "mode": "standard"})` と書き、コメントで「再試行を 1 回に抑える」と説明していた。コメントを書き足すときに、boto3 のドキュメントで意味を確かめた。
- 結果: `Config` に渡す `max_attempts` は、最初の呼び出しを含まない再試行の回数だった。コメントと動作が一致していなかった（再試行は 2 回）。
- 出典: <https://boto3.amazonaws.com/v1/documentation/api/latest/guide/retries.html>
- 直した内容: 最初の呼び出しを含む回数を指定する `total_max_attempts` を 2 にした（最初の 1 回と、再試行 1 回）。

## 17. `us-east-1` から Ergo を呼ぶ（失敗、14 と同じ原因）

- 操作: 呼び出し元のリージョンを `us-east-1` に変えれば呼べるかを確かめるため、2 種類のプロファイルを 1 回ずつ呼んだ。再試行はしていない。
  ```bash
  export AWS_PROFILE=hands-on
  AWS_REGION=us-east-1 ERGO_MODEL_ID=us.amazon.ergo-1.0 python invoke_minimal.py
  AWS_REGION=us-east-1 ERGO_MODEL_ID=global.amazon.ergo-1.0 python invoke_minimal.py
  ```
- 結果: 2 回とも `AccessDeniedException`。拒否の対象は、`us-west-2` から呼んだ場合（14）と同じだった。応答は得ておらず、トークンの消費はない。

  | モデル ID | 拒否されたリソース |
  | --- | --- |
  | `us.amazon.ergo-1.0` | `arn:aws:bedrock:us-west-1::foundation-model/amazon.ergo-1.0` |
  | `global.amazon.ergo-1.0` | `arn:aws:bedrock:::foundation-model/amazon.ergo-1.0`（リージョンの指定がない ARN） |

  ```text
  ... is not authorized to perform: bedrock:InvokeModel on resource: arn:aws:bedrock:us-west-1::foundation-model/amazon.ergo-1.0 with an explicit deny in a service control policy: ...
  ```
- 原因: 米国のプロファイルの振り分け先は、呼び出し元のリージョンによらず同じ 4 つのリージョンで、`us-west-1` を含む。モデルカードの「Geo: US」の表では、`us-east-1` の行と `us-west-2` の行の振り分け先が同じである。
  > us-east-1 (N. Virginia) | us-east-1 (N. Virginia), us-east-2 (Ohio), us-west-1 (N. California), us-west-2 (Oregon)
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html>
- SCP の要件: リージョンを制限している場合は、振り分け先のリージョンをすべて許可するか、推論プロファイルの例外を足す必要がある。
  > If your organization's security policy uses SCPs to block unused Regions, you must either allow access to all destination Regions listed in the Geographic cross-Region inference profile for your source Region or add an inference-profile exception as described in the following note.
- 出典: <https://docs.aws.amazon.com/bedrock/latest/userguide/geographic-cross-region-inference.html>
- 分かったこと: 呼び出し元を `us-east-1` に変えても、結果は変わらない。拒否の原因は呼び出し元のリージョンではなく、振り分け先の `us-west-1`（米国のプロファイル）と、`unspecified` として評価されるリージョンの指定がない ARN（グローバルのプロファイル）である。解決に必要な変更は 14 と同じ。

## 実行のあとに確かめること

- 14 の SCP の変更のあとに、`global.amazon.ergo-1.0`（または `us.amazon.ergo-1.0`）を `us-west-2` から呼べるか。
- 3 つのモデルで `compare.py` を 2 回ずつ実行し、結果を README に載せる。

確かめ終えた点（15）:

- DeepSeek V3.2 は、`maxTokens` が 8192 のリクエストを受け付ける。
- 比較対象の 2 つのモデルは、Converse の `toolConfig` を使える。
- 比較対象の 2 つのモデルは、コンソールでの申請などの手続きを行わずに呼べた（過去の利用の有無は確かめていない）。
