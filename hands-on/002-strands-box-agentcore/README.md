# 002 Strands Box でエージェントをサンドボックスの中で動かす

Strands Box（プレビュー）を Amazon Bedrock AgentCore Runtime で動かし、エージェントの通信が、プロファイルで許可した接続先だけに限られることを確かめるハンズオンです。公式の手順「[Get started with Strands Box on AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html)」に沿っています。プロジェクトは、AgentCore CLI の `agentcore create` にある Box 用のテンプレート（プロジェクト一式を生成する仕組み）から作ります。

- 対象: Amazon Bedrock AgentCore（Runtime、Gateway、Memory）、Strands Box、Strands Agents
- 確かめた日: 2026-12-20（AgentCore CLI 1.7.0、box 0.4.1）
- 作業の記録: [log.md](log.md)

Strands Box はプレビューです。コマンドと機能は、一般提供までに変わることがあります。

## 構成

![Strands Box を AgentCore Runtime で動かす構成。エージェントの外向きの通信は Box のゲートウェイを通り、Amazon Bedrock と api.github.com への通信は許可され、許可していない接続先への通信は拒否される](docs/architecture.svg)

- エージェントは、Box のサンドボックスの中で動きます。外向きの通信は、既定ですべて拒否されます。
- 許可した通信（モデル呼び出しと `api.github.com`）は、Box のゲートウェイ（AgentCore Gateway）を通ります。
- 実行する PC での実行（`agentcore dev`）でも、同じプロファイルで許可と拒否が判定されます。

## 目的

- 許可していない接続先への通信が、実行する PC での実行（`agentcore dev`）で拒否されることを確かめる。
- プロファイルに接続先を 1 つ足すと、その通信が通ることを確かめる。
- デプロイ先の AgentCore Runtime でも、同じ結果になることを確かめる。
- アクセス拒否のログを、Runtime のロググループで読む。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: Box のプロジェクトは、AgentCore Runtime のバージョン V2 で動きます。V2（ARM64）に対応しているリージョンは、2026-12-20 の時点で 21 あります（[対応リージョンの一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)）。このハンズオンでは、この中からオレゴン（`us-west-2`）を選びました。
- 実行環境: Apple シリコンの Mac（macOS 15 以上）か Linux の ARM64、Node.js 20.12 以上、Python 3.15、uv、Docker（または Podman、Finch）
- Python の版: コンテナのベースイメージは `python:3.15-slim-trixie`、`requires-python` は `>=3.15`、テストは Python 3.15.3 で実行しています（log.md の 17）。2026-12-20 のデプロイの結果は、ベースイメージを変える前のイメージで得たものです。Python 3.15 のイメージは、実行する PC での実行（`agentcore dev`）までを確かめています
- 必要な権限: AgentCore の API の呼び出しと、CDK のブートストラップのロールの引き受け。公式の「[Use the AgentCore CLI](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html)」を参照
- モデル: `deepseek.v3.2`（DeepSeek V3.2。`us-west-2` のリージョン内推論で呼ぶ）。テンプレートの既定から変えています（手順 2 の「既定のモデルを変えた理由」）

インフラの構築は、公式の手順どおり AgentCore CLI で行います（このリポジトリの「Terraform で構築する」という決まりの例外です）。AgentCore CLI は、内部で AWS CDK を使い、CloudFormation のスタックを 1 つ作ります。

### 作られるリソース

既定の構成（`contained`）で、スタック `AgentCore-BoxHandsOn-default` に次のリソースが作られます（約 30 個。内訳は log.md の 11）。

- AgentCore Runtime、AgentCore Memory、AgentCore Gateway（`agent-box-egress`）とターゲット 2 つ
- Amazon ECR のリポジトリと、暗号化用の AWS KMS キー
- AWS CodeBuild のプロジェクトと、ビルドを開始する AWS Lambda の関数
- IAM ロール 5 つ、CloudWatch Logs のロググループ

スタックの外では、最初のデプロイが CDK のブートストラップ（`CDKToolkit` のスタック）を行います。VPC は作りません（`--containment private-vpc` は使いません）。

## 手順

### 1. ツールを入れる

```bash
# AgentCore CLI を入れる。
npm install -g @aws/agentcore
agentcore --version

# box を入れる（Homebrew の場合）。インストール用のスクリプトを使う方法は log.md の 03 を参照。
brew install --cask strands-agents/tap/box
box --version

# box の利用状況の送信を止める（既定では送信される）。
box telemetry off

# CloudWatch Transaction Search を無効のままにする（理由は下の説明）。
agentcore config transactionSearch false
```

`transactionSearch` の行は、CloudWatch の Transaction Search を無効のままにする設定です。Transaction Search は、アプリケーションのトレース（スパン）をすべて CloudWatch Logs に取り込み、検索できるようにする機能です。AgentCore では、エージェントのトレースを CloudWatch で見るために使い、AgentCore CLI が最初のデプロイで有効にします。

この設定は、アカウント全体に適用されます。有効にすると、X-Ray に送られるすべてのスパンの取り込み先が CloudWatch Logs（`aws/spans` ロググループ）に切り替わり、料金も CloudWatch の体系に変わります（[Transaction Search を有効にする](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Enable-TransactionSearch.html)）。同じアカウントのほかのアプリケーションにも影響するため、無効にしました。今回はトレースを使わず、ログで動作を確かめます。

### 2. プロジェクトを用意する

このディレクトリの `BoxHandsOn/` は、次のコマンドでテンプレートから生成したプロジェクトに、手順 3 と 4 の変更を加えたものです。

```bash
# 参考: テンプレートから作り直す場合のコマンド。このリポジトリを使う場合は実行しない。
agentcore create --name BoxHandsOn --template agent-python-strands-box-container --skip-git
```

このリポジトリの `BoxHandsOn/` を使う場合は、依存を入れます（`node_modules/` と `.venv/` はコミットしていません）。

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

cd BoxHandsOn

# CDK のアプリの依存を入れる。
(cd agentcore/cdk && npm install)
# エージェントの依存を入れる。
(cd app/agent && uv sync)
```

テンプレートから変えた点は次のとおりです。

| ファイル | 変えた内容 |
| --- | --- |
| `app/agent/main.py` | 公式の手順の `fetch_site` ツールを足した。日本語のコメントを足した |
| `app/agent/model/load.py` | モデルを `global.anthropic.claude-sonnet-5-5` から `deepseek.v3.2` に変えた |
| `agentcore/agentcore.json` | `modelId` を `deepseek.v3.2` に変えた。`agentcore build` が Gateway のターゲットを書き足した |
| `.box/agent/local/profile.toml` | `[egress.github]` を足した（手順 4） |
| `.gitignore` | `agentcore/.cli/` をすべてコミットの対象から外した（デプロイ先の ARN が入るため） |
| `app/agent/parse.py` | 利用者の ID（`actorId`）を、英数字、ハイフン、アンダースコアの 1〜64 文字に限る検査を足した（log.md の 16）。日本語のコメントを足した |
| `app/agent/memory/session.py`、`app/agent/Dockerfile` | 日本語のコメントを足した。処理は変えていない |

テンプレートのままにした箇所についての注意:

- `actorId` の検査は、文字の種類と長さだけを確かめます。呼び出し元が本人の `actorId` を指定しているかどうかは確かめていません。利用者ごとに記憶を分ける用途では、認証の結果から `actorId` を決める必要があります。
- 同じセッションで `messages`（会話の履歴の全体）を送り直すと、過去の発言が重複するという指摘を、レビューで受けました。動作は確かめていません。このハンズオンは `prompt` だけを使います。

#### 既定のモデルを変えた理由

エージェントが使うモデルは、テンプレートが生成する `app/agent/model/load.py` で決まります。テンプレートの既定は `global.anthropic.claude-sonnet-5-5` です。このハンズオンでは、次の 2 つの理由で `deepseek.v3.2` に変えました。

- 検証の費用を抑えるため。100 万トークンあたりの単価（Standard、`us-west-2`）は、既定のモデルが入力 $2.00、出力 $10.00（グローバル）、DeepSeek V3.2 が入力 $0.62、出力 $1.85 です（2026-12-20 に AWS Price List API で確認。[Amazon Bedrock の料金](https://aws.amazon.com/bedrock/pricing/)）。
- モデルの呼び出しをオレゴンの中で完結させるため。`global.` で始まる ID は、リクエストを複数のリージョンに振り分けるプロファイルです。`deepseek.v3.2` は、`us-west-2` のリージョン内推論で呼べます。

モデルを変える場合は、`app/agent/model/load.py` と `agentcore/agentcore.json` の `modelId` を同じ値にします。AgentCore Runtime では、Box の Gateway が呼べるモデルが `modelId` の 1 つに限られます（log.md の 07、10）。

`agentcore deploy` は、`agentcore/aws-targets.json` にアカウント ID を書き込みます。**このファイルの変更をコミットしないでください。** リポジトリには、書き込まれる前の内容（`[]`）を置いています。

### 3. 実行する PC で拒否を確かめる

手順 4 の許可を足す前の状態を確かめる場合は、`.box/agent/local/profile.toml` の末尾の `[egress.github]` の 2 行を、行頭に `#` を付けて無効にしてから実行します。

1 つ目の端末で、Runtime を実行する PC で起動します。コンテナのイメージがビルドされ、Box の中でエージェントが起動します。

```bash
agentcore dev
```

`Application startup complete` が表示されたら、2 つ目の端末（`BoxHandsOn/` の中）から呼び出します。

```bash
agentcore invoke --local --runtime agent \
  --payload '{"prompt":"Use the fetch_site tool with the site github and tell me exactly what it returned."}'
```

### 4. 接続先を 1 つ許可する

`agentcore dev` を Ctrl+C で止めます。`.box/agent/local/profile.toml` の末尾を、次の内容にします（リポジトリのファイルは、この状態です）。

```toml
[egress.github]
destinations = ["api.github.com"]
```

`agentcore dev` を起動し直し、手順 3 と同じ `agentcore invoke --local` を実行します。確かめたら、`agentcore dev` を止めます。

### 5. ビルドして、デプロイする

```bash
# プロファイルから Gateway のターゲットを作り、CloudFormation のテンプレートを生成する。
agentcore build
# CDK のブートストラップ（未実施の場合）と、スタックの作成を行う。今回は約 10 分かかった。
agentcore deploy
# デプロイされた Runtime、Memory、Gateway とターゲットを表示する。
agentcore status
```

### 6. デプロイ先を呼び出す

許可した接続先（`github`）と、許可していない接続先（`example`）を、1 回の呼び出しで試します。

```bash
agentcore invoke --runtime agent \
  --payload '{"prompt":"Use fetch_site with the site github and tell me what it returned. Then use fetch_site with the site example and tell me what happened."}'
```

### 7. アクセス拒否のログを読む

呼び出しの約 1 分後に実行します。

```bash
agentcore logs runtime --since 15m --query '"deny"'
```

### テスト

AWS を呼ばない処理（`app/agent/parse.py` の、呼び出しの本文の検査）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
# hands-on/002-strands-box-agentcore/ で実行する。
python3.15 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## 結果

2026-12-20 に `us-west-2` で実行した結果です。出力の全体は [log.md](log.md) にあります。

| 段階 | 結果 |
| --- | --- |
| 実行する PC での拒否（手順 3） | 成功。`fetch_site` が `URLError: urlopen error Tunnel connection failed: 403 Forbidden` を返した |
| 許可後の成功（手順 4） | 成功。`https://api.github.com/zen` の 1 行（`Keep it logically awesome.`）が返った |
| デプロイ（手順 5） | 成功。1 回目の実行で完了した |
| デプロイ先の呼び出し（手順 6） | 成功。`github` は 1 行（`Responsive is better than fast.`）が返り、`example` は `Tunnel connection failed: 403 Forbidden` で失敗した |
| アクセス拒否のログ（手順 7） | 成功。`example.com:443` への `net:connect` が、規則 `<default-deny>`、原因 `no_match` で `deny` と記録されていた |
| 片付け | 成功。スタックと 3 つのロググループを削除した |

手順 3〜7 の結果は、`actorId` の検査（log.md の 16）を足す前のコードのものです。検査を足したあとのコードは、実行する PC（`agentcore dev`）での呼び出しだけを確かめています。

実行する PC での拒否（手順 3）。下半分は、コンテナの中で `box runs history` を実行して読んだ、Box の判定の記録です（log.md の 08）。

![実行する PC での実行で、api.github.com への接続が拒否された端末の出力](images/01-local-denied.png)

許可後の成功（手順 4）。

![プロファイルに api.github.com を足したあと、同じ呼び出しが成功した端末の出力](images/02-local-allowed.png)

デプロイ先の呼び出し（手順 6）。

![デプロイ先の Runtime で、github は成功し、example は拒否された端末の出力](images/03-deployed-invoke.png)

アクセス拒否されたログの抜粋（手順 7）。読みやすいように改行し、一部を省いています。

![Runtime のロググループに記録された、example.com への接続の拒否](images/04-deny-log.png)

実行して分かったことは次のとおりです。

- 失敗した試行はなかった。テンプレートの既定のモデルでの呼び出しは試していない。
- `agentcore build` は、`modelId` のモデルだけを許可する IAM ポリシー（`agentcore/box-bedrock-policy.json`）を生成した。
- AgentCore Memory の呼び出しも、Box が 1 件ずつ判定していた（log.md の 13）。
- DeepSeek V3.2 の応答の本文に、`<｜DSML｜function_calls` という文字列が含まれた。ツールの呼び出し自体は行われた。原因は調べていない。
- デプロイ先の応答の中で、モデルは拒否の理由を「the server denied access」と説明した。この説明は正しくない。拒否したのは Box である。拒否の理由は、モデルの説明ではなく、ログで確かめる必要がある。

## 費用

料金は 2026-12-20 に [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/) で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| Runtime（microVM、V2、ARM） | CPU $0.1276/vCPU 時、メモリ $0.0169/GB 時（秒単位） |
| Gateway | $0.005/1,000 回の呼び出し |
| Memory | 短期の取り込み $1.00/GB、長期の保存 $0.75/1,000 件・月 など |
| Observability | CloudWatch の料金に従う |

- 見込み（実行の前）: 約 $0.5 未満（log.md の 02）。
- 実績の見積もり: $0.1 未満（log.md の 15）。呼び出しの回数と時間から計算した値で、請求の画面では確かめていません。CodeBuild、ECR、KMS、Lambda の単価は確かめていません。
- 削除待ちの KMS キーと、`CDKToolkit` のスタック（S3 バケット、ECR のリポジトリ）が残ります。

## 片付け

公式の手順の「Clean up」の順に行います。**次の操作は、プロジェクトのリソースを削除します。取り消せません。**

```bash
STACK_NAME=AgentCore-BoxHandsOn-default

# 1. 削除の前に、識別子を記録する（スタックの出力は、スタックと一緒に消えるため）。
STACK_ID=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK_NAME" \
  --query 'Stacks[0].StackId' --output text)
RUNTIME_ID=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[?ExportName=='AgentCore-BoxHandsOn-default-agent-RuntimeId'].OutputValue" --output text)
CODEBUILD_PROJECT=$(aws cloudformation describe-stack-resources --region "$AWS_REGION" --stack-name "$STACK_NAME" \
  --query "StackResources[?ResourceType=='AWS::CodeBuild::Project'].PhysicalResourceId" --output text)

# 2. プロジェクトの仕様からリソースを除く（agentcore/agentcore.json が書き換わる）。
agentcore remove all --yes

# 3. デプロイで、Runtime、Gateway、Memory、スタックを削除する。今回は約 5 分かかった。
agentcore deploy --yes

# 4. スタックが残したリソースを、スタック ID で調べる（名前で調べない。同じ名前の削除済みのスタックがあり得るため）。
aws cloudformation list-stack-resources --region "$AWS_REGION" --stack-name "$STACK_ID" \
  --query "StackResourceSummaries[?ResourceStatus=='DELETE_SKIPPED'].[ResourceType,PhysicalResourceId]" --output text

# 5. 4 の出力にあるロググループ（Lambda の関数のもの）を、名前を確かめてから削除する。
LAMBDA_LOG_GROUP="<4 の出力のロググループ名>"
aws logs delete-log-group --region "$AWS_REGION" --log-group-name "$LAMBDA_LOG_GROUP"

# 6. スタックの外にある 2 つのロググループを、正確な名前で削除する。名前の接頭辞での一括削除はしない。
aws logs delete-log-group --region "$AWS_REGION" --log-group-name "/aws/bedrock-agentcore/runtimes/${RUNTIME_ID}-DEFAULT"
aws logs delete-log-group --region "$AWS_REGION" --log-group-name "/aws/codebuild/${CODEBUILD_PROJECT}"
```

- 手順 2 は `agentcore/agentcore.json` を書き換えます。リポジトリの状態に戻す場合は、`git checkout -- agentcore/` を実行します（`agentcore/aws-targets.json` も `[]` に戻ります）。
- ECR のリポジトリの KMS キーは、削除待ち（Pending deletion）の状態で残り、30 日後に AWS KMS が削除します。
- `CDKToolkit` のスタックは、ほかの CDK のデプロイでも使われるため、この手順では削除しません。
- 今回の実行での削除の結果と、残ったものの一覧は、log.md の 14 にあります。

## 参考資料

- [Amazon Bedrock AgentCore runtime now supports Strands Box](https://aws.amazon.com/about-aws/whats-new/2026/12/agentcore-runtime-strands-box/)（2026-12-01 の発表）
- [Get started with Strands Box on AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html)
- [Get started with Amazon Bedrock AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html)
- [Get started with Box](https://strandsagents.com/docs/user-guide/box/quickstart/)、[Install Box](https://strandsagents.com/docs/user-guide/box/install/)、[Profiles](https://strandsagents.com/docs/user-guide/box/profiles/)（Strands Agents）
- [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)
