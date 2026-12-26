# 003 IAM のエージェント ID で、同じ IAM ロールのエージェントを見分ける

IAM のエージェントとワークロードの ID（Agent and workload identity。プレビュー。以下、エージェント ID）を Amazon Bedrock AgentCore Runtime で使い、同じ実行ロールを共有する 2 つのエージェントを、S3 のバケットポリシーと AWS CloudTrail で見分けられることを確かめるハンズオンです。公式の手順「[Agent and workload identity for AgentCore Runtime (preview)](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html)」に沿っています。

- 対象: AWS IAM（Agent and workload identity）、Amazon Bedrock AgentCore Runtime、Amazon S3、AWS CloudTrail、Amazon CloudWatch Logs
- 確かめた日: 2026-12-28（boto3 1.45.8、bedrock-agentcore 1.30.0、Terraform 1.17.3、AWS プロバイダー 6.75.0）
- 作業の記録: [log.md](log.md)

エージェント ID はプレビューです。機能と API は、一般提供までに変わることがあります。

## 構成

![実行する PC から Terraform と Python のスクリプトでリソースを作る構成。Runtime A と B は同じ実行ロールを使い、S3 のバケットポリシーは Runtime A の ID が付いた読み取りだけを許可する。CloudTrail の証跡が読み取りのイベントを CloudWatch Logs に送り、実行する PC から検索する](docs/architecture.svg)

- Runtime A と B は、同じ実行ロール、同じコンテナイメージ、同じテンプレートで作ります。違いは名前だけです。
- エージェント ID を使う Runtime では、呼び出しのたびに、AWS STS が実行ロールのセッションにエージェントの識別子を付けます。識別子は `spiffe://<アカウント ID>.aws.internal/<リージョン>/bedrock-agentcore/runtime/<Runtime の名前>/<Runtime ID>` の形式です。
- バケットポリシーは、識別子（`aws:OriginIdentity/Subject`）と発行元（`aws:OriginIdentity/Issuer`）を条件にして、Runtime A の読み取りだけを許可します。
- エージェントは、モデルを呼びません。S3 のオブジェクトを 1 つ読み、結果を返すだけのコードです。
- CloudTrail の証跡が、このバケットのオブジェクトの読み取りのイベントを、CloudWatch Logs のロググループに送ります。実行する PC から、CloudWatch Logs Insights（ロググループを検索する機能）で検索します。

## 目的

- 同じ実行ロールを使う Runtime A と B のうち、A だけが S3 のオブジェクトを読めることを確かめる。
- Runtime A の中でも、ID の付かない認証情報では読めないことを確かめる。
- CloudTrail のイベント履歴で、エージェントの識別子がどのイベントに残るかを確かめる。
- S3 の読み取り（`GetObject`）のイベントを証跡で記録し、どちらのエージェントの読み取りかをログで見分けられるかを確かめる。
- バケットポリシーで許可・拒否する単位を、エージェントごとに IAM ロールを分ける方法と比べる。

## 用語

| 用語 | 指すもの |
| --- | --- |
| ワークロード ID プロバイダー | 識別子の発行元。識別子の先頭の部分（信頼ドメイン）を決める。アカウント単位と組織単位がある |
| ワークロード ID テンプレート | 識別子の形式（パスのパターン）と、証明ポリシーをまとめたもの。Runtime の作成時に指定する |
| テンプレート定義 | AWS が公開している、テンプレートの元になる定義。形式と証明ポリシーが書き込まれた状態でテンプレートを作れる |
| 証明ポリシー | どのサービスが、このテンプレートで ID を要求できるかを決めるポリシー |
| 識別子 | エージェント 1 つを表す文字列。このハンズオンでは SPIFFE（ワークロードの ID の標準）の形式を使う |
| ID 付きの認証情報 | 実行ロールのセッションに、エージェントの識別子が付いた認証情報。AgentCore SDK が取得する |
| ID なしの認証情報 | 実行ロールのセッションだけの認証情報。プレビューのあいだは、エージェントはこれも持っている |

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: エージェント ID を使う Runtime は、プラットフォームのバージョン V2 か、コンピュートの種類 Instances で作ります。V2 に対応しているリージョンは、[対応リージョンの一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)にあります。このハンズオンでは、この中からオレゴン（`us-west-2`）を選びました。
- 実行環境: Python 3.15、uv、Terraform 1.17、Docker（ARM64 のイメージをビルドできること）、AWS CLI
- boto3: エージェント ID の API を持つ版が必要です。このディレクトリの環境に、1.45.8 を入れて使います。
- 必要な権限（IAM のアクション）:
  - `iam:CreateWorkloadIdentityProvider`、`iam:DeleteWorkloadIdentityProvider`、`iam:GetWorkloadIdentityProviderDeletionStatus`（削除の完了を待つときに使う）、`iam:GetWorkloadIdentityProvider`、`iam:ListWorkloadIdentityProviders`
  - `iam:CreateWorkloadIdentityTemplate`、`iam:PutWorkloadIdentityTemplateAttestationPolicy`、`iam:DeleteWorkloadIdentityTemplate`、`iam:GetWorkloadIdentityTemplate`、`iam:GetWorkloadIdentityTemplateAttestationPolicy`
  - `iam:PassWorkloadIdentityTemplate`（テンプレートが対象。`iam:PassedToService` は `bedrock-agentcore.amazonaws.com`）、`iam:PassRole`（実行ロールが対象）
  - `bedrock-agentcore:CreateAgentRuntime`、`GetAgentRuntime`、`ListAgentRuntimes`、`DeleteAgentRuntime`、`InvokeAgentRuntime`、`StopRuntimeSession`
  - `iam:CreateServiceLinkedRole`（サービスにリンクされたロール `AWSServiceRoleForBedrockAgentCoreRuntimeIdentity` が対象。`iam:AWSServiceName` は `runtime-identity.bedrock-agentcore.amazonaws.com`）。このロールがアカウントにまだないときに、Runtime の作成で AgentCore が作る（[公式](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/service-linked-roles.html)）
  - `cloudtrail:LookupEvents`、`logs:DeleteLogGroup`
  - `logs:StartQuery`、`logs:GetQueryResults`（手順 8 の検索）
  - `iam:PassRole`（CloudTrail 用のロールが対象。`iam:PassedToService` は `cloudtrail.amazonaws.com`）。証跡に、CloudWatch Logs へ書くためのロールを渡すときに要る（[公式](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/security_iam_troubleshoot.html)）
  - コンテナイメージの push（[公式](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html)）: `ecr:GetAuthorizationToken`、`ecr:BatchCheckLayerAvailability`、`ecr:InitiateLayerUpload`、`ecr:UploadLayerPart`、`ecr:CompleteLayerUpload`、`ecr:PutImage`、`ecr:BatchGetImage`
  - Terraform が扱うリソースの作成・読み取り・更新・削除。対象は次のとおり。
    - S3 バケットと、その設定（公開アクセスのブロック、バケットポリシー、タグ）、バケットの中のオブジェクト
    - ECR リポジトリと、その中のイメージ（`terraform destroy` がイメージごと削除する）
    - IAM ロール（実行ロール、CloudTrail 用のロール）と、そのインラインポリシー
    - CloudTrail の証跡と、そのイベントセレクター、タグ
    - CloudWatch Logs のロググループと、その保持の設定、タグ
    - 作成と削除だけでは足りない。Terraform は apply のたびに、リソースの現在の状態を読み取る。作成の途中で失敗したリソースは、次の apply で削除して作り直す（[公式](https://developer.hashicorp.com/terraform/cli/state/taint)）。

### 作られるリソース

| 作る手段 | リソース |
| --- | --- |
| Terraform（`infra/main.tf`） | S3 バケット 1 とオブジェクト 1、バケットポリシー、ECR リポジトリ 1、IAM ロール 1（実行ロール） |
| Terraform（`infra/trail.tf`） | CloudTrail の証跡 1、証跡用の S3 バケット 1 とバケットポリシー、CloudWatch Logs のロググループ 1（保持 1 日）、IAM ロール 1（CloudTrail 用） |
| `identity.py` | ワークロード ID プロバイダー 1（アカウント単位）、ワークロード ID テンプレート 1 |
| `runtimes.py` | AgentCore Runtime 2（V2、ARM64、PUBLIC） |
| 自動で作られるもの | Runtime ごとのエンドポイント `DEFAULT`、Runtime ごとのロググループ `/aws/bedrock-agentcore/runtimes/<Runtime ID>-DEFAULT`、プロバイダーの JWT の署名の鍵 2 つ（IAM が管理する） |

- ワークロード ID プロバイダー、テンプレート、Runtime のテンプレートの指定（`workloadIdentityTemplateArn`）は、Terraform の AWS プロバイダー 6.75.0 と AWS Cloud Control プロバイダー 1.112.0 に対応するリソースと引数がありません。この 3 つは、Python（boto3）のスクリプトで作成と削除を行います。
- テンプレートを使う Runtime には、AgentCore Identity のワークロード ID は作られません。
- ロググループは、Runtime を削除しても残ります。`runtimes.py delete` が、Runtime と一緒に削除します。
- 証跡は単一リージョンです。記録するのは、エージェントが読むバケットのオブジェクトの読み取り（データイベント）だけです。管理イベントと、ほかのバケットのイベントは記録しません。
- 証跡には、ログファイルの配信先の S3 バケットが必ず要ります。証跡用のバケットは、そのためのものです。このハンズオンでは、中のログファイルは使いません。
- VPC、NAT ゲートウェイ、KMS のカスタマー管理の鍵は作りません。

## 手順

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/003-iam-agent-identity/ で実行する。
# スクリプトの依存（boto3）を、このディレクトリの環境に入れる。
uv venv --python 3.15
uv pip install -r requirements.txt
```

スクリプトは、リージョンを環境変数 `AWS_REGION`、`AWS_DEFAULT_REGION` の順に読みます。Terraform の AWS プロバイダーと同じ順です。プロファイルの設定ファイルにあるリージョンは使いません。

### 1. S3、ECR、実行ロール、証跡を作る

最初は、バケットポリシーを付けずに作ります。実行ロールのポリシーは、バケットのオブジェクトの読み取り（`s3:GetObject`）を許可しています。

```bash
terraform -chdir=infra init
# restrict_to_agent_a=false は、エージェント ID で絞るバケットポリシーを付けない指定。
terraform -chdir=infra apply -var restrict_to_agent_a=false
```

リソースの名前（プロバイダー、テンプレート、Runtime A と B）は、`infra/variables.tf` の変数で決めています。Python のスクリプトは、`terraform output -json` で名前と ARN を読みます。

### 2. コンテナイメージを push する

エージェントのコードは `agent/` にあります。Python 3.15 のコンテナを、ARM64 でビルドします。

```bash
# push 先とタグを、Terraform の出力から読む。
REPO=$(terraform -chdir=infra output -raw ecr_repository_url)
TAG=$(terraform -chdir=infra output -raw image_tag)

# ECR にログインする。レジストリのホスト名は、リポジトリの URL の先頭の部分。
aws ecr get-login-password | docker login --username AWS --password-stdin "${REPO%%/*}"

# ARM64 のイメージをビルドして push する。
docker buildx build --platform linux/arm64 -t "$REPO:$TAG" --push agent
```

エージェントのコード（`agent/main.py`）は、S3 のクライアントを 2 つ作ります。

```python
import boto3

# bedrock_agentcore を import する前に作ったクライアント。ID なしの認証情報で署名する。
PLAIN_S3 = boto3.client("s3")

from bedrock_agentcore import BedrockAgentCoreApp  # noqa: E402

app = BedrockAgentCoreApp()

@app.entrypoint
def handler(payload, context):
    # import のあとに作ったクライアント。ID 付きの認証情報で署名する。
    identity_s3 = boto3.client("s3")
    ...
```

boto3 は、クライアントを作る時点で認証情報を決めます。AgentCore SDK は、import された時点で、boto3 の認証情報の解決の順に ID 付きの認証情報を加えます。このため、import の前に作ったクライアントは、ID なしの認証情報を持ったままになります。

### 3. プロバイダーとテンプレートを作る

```bash
# プロバイダー（アカウント単位、SPIFFE）と、Runtime 用のテンプレートを作る。
.venv/bin/python identity.py create
# プロバイダー、テンプレート、証明ポリシーの内容を表示する。
.venv/bin/python identity.py show
```

テンプレートは、テンプレート定義 `runtime/account-provider-default:1` から作ります。Runtime ごとに 1 つの識別子が付く定義です。

### 4. Runtime A と B を作る

```bash
# 同じ実行ロール、同じイメージ、同じテンプレートで、Runtime を 2 つ作る。READY になるまで待つ。今回は約 5 分かかった。
.venv/bin/python runtimes.py create
# Runtime の設定と、テンプレートから決まる識別子を表示する。
.venv/bin/python runtimes.py show
```

### 5. バケットポリシーがない状態で呼び出す

```bash
.venv/bin/python invoke.py
```

`invoke.py` は、Runtime A と B を 1 回ずつ呼び出し、ID 付きと ID なしの読み取りの結果を表にします。期待と違う行があると、終了コード 1 で終わります。期待が拒否の行は、権限による拒否（`AccessDenied`）で読めなかった場合だけを期待どおりとします。認証情報の期限切れや接続の失敗など、ほかのエラーで読めなかった行は、表に「エラー」と表示し、期待と違う行として数えます。テンプレートを作った直後は、呼び出しが数分のあいだ 403 になることがあるため、403 のときは 30 秒おきに 10 回まで再試行します。

### 6. バケットポリシーを付けて呼び出す

```bash
# restrict_to_agent_a の既定値（true）で apply する。バケットポリシーが 1 つ加わる。
terraform -chdir=infra apply
# 表のあとに、呼び出し元の ARN とエラーの文面も表示する。
.venv/bin/python invoke.py --json
```

バケットポリシーの文は 3 つです（`infra/main.tf`）。公式の手順の例と同じ構成です。

| Sid | 効果 | 条件 |
| --- | --- | --- |
| `AllowAgentA` | 実行ロールの `s3:GetObject` を許可 | `aws:OriginIdentity/Subject` が Runtime A の識別子のパターンに一致し、`aws:OriginIdentity/Issuer` がこのプロバイダーの ARN と等しい |
| `DenyRoleWithoutAgentA` | 実行ロールの `s3:GetObject` を拒否 | `aws:OriginIdentity/Subject` が Runtime A の識別子のパターンに一致しない（ID なしを含む） |
| `DenyRoleWithOtherProvider` | 実行ロールの `s3:GetObject` を拒否 | `aws:OriginIdentity/Issuer` がこのプロバイダーの ARN と等しくない |

実行ロール自身のポリシーが読み取りを許可しているため、`Allow` の文だけでは B を止められません。`Deny` の 2 つの文が必要です。

### 7. CloudTrail のイベント履歴を調べる

呼び出しの約 5 分後に実行します。

```bash
# 実行ロールの AssumeRole を、ID の有無と識別子ごとに数える。ID の付いたセッションが行った呼び出しも一覧にする。
.venv/bin/python cloudtrail.py --calls
# ID の付いた AssumeRole のイベントを 1 件、JSON で表示する。
.venv/bin/python cloudtrail.py --raw
```

イベント履歴（`lookup-events`）は、管理イベントだけを 90 日分、検索できます。S3 の `GetObject` はデータイベントのため、イベント履歴には出ません。`GetObject` は、手順 8 で調べます。

`--calls` の出力の「ID の付いた AssumeRole」に、セッション名（`AgentCore-MicroVM-<ID>-DEFAULT`）と識別子の対応が出ます。手順 8 で使います。

### 8. CloudWatch Logs Insights で、S3 の読み取りを調べる

手順 1 で作った証跡が、バケットの `GetObject` のイベントをロググループに送っています。呼び出しの約 5 分後に実行します。

まず、IAM ユーザーガイドの「[Logging and monitoring agent and workload identity](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html)」の検索文を、値だけ差し替えて実行します。

```bash
# 検索するロググループと、プロバイダーの ARN を、Terraform の出力から読む。
LOG_GROUP=$(terraform -chdir=infra output -raw trail_log_group_name)
ISSUER=$(terraform -chdir=infra output -raw issuer_arn)

# Runtime A の識別子を組み立てる。スクリプトの出力は、アカウント ID を表示用の値に置き換えているため、写して使わない。
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
# Runtime の名前は Terraform の出力の 1 つ目、Runtime ID は一覧から名前で引く。B を調べるときは [0] を [1] にする。
RUNTIME_NAME=$(terraform -chdir=infra output -json runtime_names | .venv/bin/python -c 'import json, sys; print(json.load(sys.stdin)[0])')
RUNTIME_ID=$(aws bedrock-agentcore-control list-agent-runtimes \
  --query "agentRuntimes[?agentRuntimeName=='$RUNTIME_NAME'].agentRuntimeId" --output text)
SUBJECT="spiffe://$ACCOUNT_ID.aws.internal/$AWS_REGION/bedrock-agentcore/runtime/$RUNTIME_NAME/$RUNTIME_ID"

# 公式の手順の検索文。過去 1 時間を検索する。
QUERY_ID=$(aws logs start-query --log-group-name "$LOG_GROUP" \
  --start-time $(($(date +%s) - 3600)) --end-time $(date +%s) \
  --query-string "fields eventTime, awsRegion, eventSource, eventName, errorCode
| filter userIdentity.onBehalfOf.subject = \"$SUBJECT\"
    and userIdentity.onBehalfOf.issuer = \"$ISSUER\"
| sort eventTime asc" \
  --query queryId --output text)

# 検索は数秒で終わる。状態（status）、一致した件数、走査した件数、結果を表示する。
sleep 5
aws logs get-query-results --query-id "$QUERY_ID" \
  --query '{status: status, matched: statistics.recordsMatched, scanned: statistics.recordsScanned, results: results}'
```

`status` が `Complete` でないときは、検索が終わっていません。表示されるのは途中の結果のため、`aws logs get-query-results` をもう一度実行します。下の検索も同じです。

今回は、A の識別子でも B の識別子でも、一致は 0 件でした。S3 の `GetObject` のイベントの `userIdentity` に、`onBehalfOf` が入っていなかったためです。この検索文は `onBehalfOf` の項目で絞るため、`GetObject` のイベントには一致しません（「結果」を参照）。一致した件数（`matched`）だけでなく、走査した件数（`scanned`）も見ます。走査が 0 件のときは、イベントがロググループに届いていません。

次に、`GetObject` のイベントを、セッション名ごとに一覧にします。

```bash
# userIdentity.arn（arn:aws:sts::<アカウント ID>:assumed-role/<ロール名>/<セッション名>）から、セッション名を取り出して並べる。
QUERY_ID=$(aws logs start-query --log-group-name "$LOG_GROUP" \
  --start-time $(($(date +%s) - 3600)) --end-time $(date +%s) \
  --query-string 'fields eventTime, coalesce(errorCode, "-") as error
| filter eventName = "GetObject"
| parse userIdentity.arn "assumed-role/*/*" as roleName, sessionName
| display eventTime, sessionName, eventName, error
| sort eventTime asc' \
  --query queryId --output text)

sleep 5
# 状態を表示する。Complete になっていることを確かめる。
aws logs get-query-results --query-id "$QUERY_ID" --query status --output text
# 1 行に、時刻、セッション名、イベント名、エラーコード（成功は -）を表示する。
aws logs get-query-results --query-id "$QUERY_ID" \
  --query 'results[*][?field!=`@ptr`].value' --output text
```

この結果のセッション名を、手順 7 の `cloudtrail.py --calls` の出力と照らすと、どちらのエージェントの読み取りかがわかります。Logs Insights の検索だけでは、識別子はわかりません。

### テスト

AWS を呼ばない処理（リージョンの決定、識別子の組み立て、表の作成と期待との照合、再試行、CloudTrail のイベントの読み取り、Terraform の出力の読み取り、コンテナの中の読み取りの結果の整形）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
uv pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

証跡まわりの Terraform（`infra/trail.tf`）には、`terraform test` の試験（`infra/tests/trail.tftest.hcl`）があります。プロバイダーを差し替えて実行するため、AWS には接続しません。記録する対象、ロググループの保持、ポリシーの絞り込みを確かめます。

```bash
terraform -chdir=infra test
```

## 結果

`us-west-2` で実行した結果です。出力の全体は [log.md](log.md) にあります。

| 確かめたこと | 結果 |
| --- | --- |
| バケットポリシーなし（手順 5） | A も B も、ID 付きでも ID なしでも読めた。ロールの権限だけでは、2 つを見分けられない |
| A の ID 付きの読み取り（手順 6） | 許可。オブジェクトの中身が返った |
| B の ID 付きの読み取り（手順 6） | 拒否。`AccessDenied`（`with an explicit deny in a resource-based policy`） |
| A の ID なしの読み取り（手順 6） | 拒否。`AccessDenied`（同じ文面） |
| AssumeRole のイベント（手順 7） | `userIdentity.onBehalfOf` に、識別子（`subject`）、発行元（`issuer`）、テンプレートの ARN が記録されていた |
| ID 付きの認証情報での後続の呼び出し（手順 7） | STS の `GetCallerIdentity` のイベントにも `onBehalfOf` が付いていた。ほかのサービスの管理イベントでは確かめていない |
| 公式の検索文での `GetObject` の検索（手順 8） | 0 件。A の識別子でも B の識別子でも、ロググループの 25 件を走査し、一致は 0 件だった。検索文に入れた識別子は、AssumeRole のイベントの `onBehalfOf.subject` と同じ文字列であることを確かめた。`userIdentity.onBehalfOf.subject` がある行を探す検索も、0 件だった（log.md の 28） |
| `GetObject` のイベントの `userIdentity`（手順 8） | `onBehalfOf` がなかった。ID 付きの認証情報で呼んだ A の成功と B の拒否も同じ |
| B の拒否された `GetObject`（手順 8） | 記録されていた。`errorCode` は `AccessDenied` |
| ロールの ARN での見分け（手順 8） | 見分けられない。`userIdentity.sessionContext.sessionIssuer.arn` は、8 件とも同じ実行ロールだった |
| セッション名での見分け（手順 7 と 8） | 見分けられた。`userIdentity.arn` のセッション名を、イベント履歴の AssumeRole のイベントと照らすと、識別子がわかる |
| ID なしの認証情報の `GetObject`（手順 8） | セッション名は、A も B も `snapstart-build-DEFAULT`。ID 付きとは区別できるが、A と B は区別できない |
| 呼び出しから検索に出るまでの時間（手順 8） | 約 5 分（イベントの時刻からロググループに入るまで、280〜320 秒） |
| テンプレートを作った直後の 403 | 発生しなかった。最初の呼び出しは、テンプレートの作成の約 5 分後 |
| 片付け | 作ったリソースをすべて削除し、一覧を取り直して残りがないことを確かめた |

バケットポリシーがない状態（手順 5）。

![バケットポリシーがない状態で、Runtime A と B の読み取りがすべて許可された端末の出力](images/01-no-bucket-policy-both-allowed.png)

バケットポリシーを付けた状態（手順 6）。

![バケットポリシーを付けた状態で、Runtime A の ID 付きの読み取りだけが許可された端末の出力](images/02-bucket-policy-agent-a-only.png)

呼び出し元の ARN と、アクセス拒否のエラーの文面（手順 6）。

![Runtime A の ID 付き、Runtime A の ID なし、Runtime B の ID 付きの、呼び出し元の ARN とエラーの文面](images/03-access-denied-messages.png)

CloudTrail のイベント履歴（手順 7）。一部を抜き出しています。

![AssumeRole のイベントの onBehalfOf に記録された Runtime A と B の識別子と、セッションが行った呼び出しの一覧](images/04-cloudtrail-on-behalf-of.png)

CloudWatch Logs Insights の `GetObject` の一覧（手順 8）。1〜4 行目はバケットポリシーなし、5〜8 行目はバケットポリシーありの呼び出しです。

```text
2026-12-28T03:36:14Z  AgentCore-MicroVM-3eef136b-DEFAULT  GetObject  -
2026-12-28T03:36:14Z  snapstart-build-DEFAULT             GetObject  -
2026-12-28T03:36:18Z  snapstart-build-DEFAULT             GetObject  -
2026-12-28T03:36:18Z  AgentCore-MicroVM-ac25a959-DEFAULT  GetObject  -
2026-12-28T03:36:35Z  AgentCore-MicroVM-e2bcfca3-DEFAULT  GetObject  -
2026-12-28T03:36:35Z  snapstart-build-DEFAULT             GetObject  AccessDenied
2026-12-28T03:36:38Z  snapstart-build-DEFAULT             GetObject  AccessDenied
2026-12-28T03:36:38Z  AgentCore-MicroVM-1eb7c3ad-DEFAULT  GetObject  AccessDenied
```

同じときの `cloudtrail.py --calls` の出力（手順 7。一部）。セッション `e2bcfca3` は Runtime A、`1eb7c3ad` は Runtime B です。

```text
2026-12-28T03:36:34Z  AgentCore-MicroVM-e2bcfca3-DEFAULT  ASIA…MH64
  spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-tNn0LkBMQG
2026-12-28T03:36:38Z  AgentCore-MicroVM-1eb7c3ad-DEFAULT  ASIA…ZPYU
  spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-8IKgu9BIqa
```

実行して分かったことは次のとおりです。

- `runtimes.py show` の `workloadIdentityDetails` は、A も B も `null` だった。識別子は API の応答に含まれない。実際の値は、CloudTrail の AssumeRole のイベントで確かめた。
- import の前に作ったクライアントの呼び出し元は、`assumed-role/<実行ロール>/snapstart-build-DEFAULT` だった。V2 の Runtime は、用意したスナップショットからエージェントを起動する。モジュールの読み込み時に作ったクライアントは、スナップショットを作ったときのセッションの認証情報を持っていた。
- Runtime のログに、AgentCore SDK の次の警告が出ていた: `boto3 clients created before bedrock_agentcore was imported keep using the execution role credentials (services: s3, sts). Import bedrock_agentcore before creating boto3 clients.`
- 呼び出し 1 回（セッション 1 つ）につき、実行ロールの AssumeRole のイベントが 3 件あった。2 件は ID なし、1 件は ID 付きで、セッション名は同じ `AgentCore-MicroVM-<ID>-DEFAULT` だった。
- 同じ実行ロールの AssumeRole を `onBehalfOf.subject` ごとに数えると、ID なしが 34 件、A が 2 件、B が 2 件だった。ID なしには、Runtime の作成時（`BedrockAgentCore-<UUID>`）と、スナップショットの作成時（`snapstart-build-DEFAULT`）のセッションが含まれる。
- AssumeRole のイベントの `responseElements.credentials.accessKeyId` で、後続の呼び出しを検索したが、0 件だった。セッションの呼び出しのイベントのアクセスキー ID は、AssumeRole のイベントの値と一致しなかった。セッション名（検索の属性 `Username`）で検索すると、そのセッションの呼び出しを一覧にできた。エージェント ID を使わない Runtime のセッションでも、キーは一致しなかった。Runtime の作成時の AgentCore 自身のセッション（`BedrockAgentCore-<UUID>`）では一致した。使用の側の `sessionContext.attributes.creationDate` は、AssumeRole の `eventTime` と同じ値だった。一致しない理由は、公式ドキュメントからは確認できなかった（log.md の 16 の試行 4）。
- `GetObject` のイベントのアクセスキー ID は、同じセッションの STS の `GetCallerIdentity` のイベント（`onBehalfOf` あり）のアクセスキー ID と同じだった。エージェントが、ID 付きの認証情報で `onBehalfOf` の付く呼び出しもしている場合は、アクセスキー ID でも識別子を引ける。AssumeRole のイベントのアクセスキー ID とは、今回も一致しなかった（log.md の 25）。
- A の成功と B の拒否の `GetObject` のイベントを比べると、`userIdentity` の中で値が違うのは、`arn` と `principalId`（どちらもセッション名を含む）、`accessKeyId`、`sessionContext.attributes.creationDate` だった。Runtime の名前や識別子が入る項目はなかった。`creationDate` は、AssumeRole のイベントの時刻と同じ値だった。
- 証跡には、`GetObject` のほかに、Terraform が apply のときに行うバケットとオブジェクトの読み取り（`HeadBucket`、`HeadObject`、`GetObjectTagging`）も記録された。
- 同じ構成を作り直したとき、証跡から CloudWatch Logs への配信が失敗し、イベントがロググループに届かないことがあった。検索は、走査 0 件、一致 0 件で終わった。`aws cloudtrail get-trail-status` の `LatestCloudWatchLogsDeliveryError` は `CannotAssumeRole` だった。`terraform -chdir=infra apply -replace=aws_cloudtrail.data_read` で証跡だけを作り直すと、そのあとのイベントは届いた。原因は確認できていない（log.md の 28）。
- ロググループに届いた直後の検索は、走査した件数が、届いた件数より少ないことがあった。約 1 分後の検索では、すべてを走査した。
- PC の上でエージェントのコードが所有者しか読めない権限（600）になっていると、Runtime の作成が `CREATE_FAILED`（`The runtime process exited unexpectedly.`）になった。`COPY` が権限をそのまま写し、コンテナの中の利用者が `main.py` を読めなかった。`agent/Dockerfile` の `COPY` に `--chmod=644` を付けた（log.md の 23）。
- AssumeRole のイベントの本体には、`sessionToken` が含まれる。`cloudtrail.py --raw` は、この値を除いて表示する。
- テンプレートを削除した直後（約 3 秒後）の呼び出しは、`RuntimeClientError`（`Received error (500) from runtime`）になり、Runtime のログに `Could not obtain workload identity credentials: CredentialRetrievalError` が出た。約 1 分後の呼び出しは、`AccessDeniedException` になった（log.md の 17）。

### 公式の説明と違った点

- AgentCore の開発者ガイドは、後続の呼び出しのイベントについて「show the execution role's session, not the identity」と説明している。今回は、ID 付きの認証情報で呼んだ STS の `GetCallerIdentity` のイベントに `onBehalfOf` が付いていた。IAM ユーザーガイドの「Calls to other AWS services」の説明（`onBehalfOf` に識別子が入る。入っていない場合はアクセスキー ID でたどる）とは一致する。
- IAM ユーザーガイドは、AssumeRole のイベントのアクセスキー ID で後続の呼び出しをたどる手順を示している。今回は、この方法では 0 件だった。Runtime の中で使われる認証情報のアクセスキー ID が、AssumeRole のイベントの値と違うためである。
- IAM ユーザーガイドは、データイベントをたどる方法として、証跡を CloudWatch Logs に送り、`userIdentity.onBehalfOf.subject` と `issuer` で絞る検索文を示している。今回は、S3 の `GetObject` のイベントに `onBehalfOf` がなく、A の識別子でも B の識別子でも、この検索文には 1 件も一致しなかった。S3 のデータイベントに `onBehalfOf` が付かないという記述は、IAM ユーザーガイド、CloudTrail ユーザーガイドの `userIdentity` の説明、S3 ユーザーガイドの CloudTrail のページでは確認できなかった（log.md の 25 と 28）。
- 公式の「Stop an agent's identity」は、テンプレートの削除後の呼び出しが `AccessDeniedException`（HTTP 403）になると説明している。今回は、削除の直後の 1 回だけ、500 のエラーになった。

## エージェントごとに IAM ロールを分ける方法との比較

バケットポリシーで許可・拒否する単位を比べます。左の列は IAM の仕様から整理したもので、このハンズオンでは実行していません。

| 観点 | エージェントごとに IAM ロールを分ける | 同じロールを使い、エージェント ID で絞る |
| --- | --- | --- |
| バケットポリシーが見分ける単位 | IAM ロール | Runtime（名前、または Runtime ID）。テンプレートによっては、Runtime のセッション |
| バケットポリシーの条件 | `Principal` にロールの ARN を書く | `Principal` にロールの ARN を書き、`aws:OriginIdentity/Subject` と `aws:OriginIdentity/Issuer` を条件にする |
| 許可しないエージェントの止め方 | そのロールに権限を与えない | ロール自身が権限を持つため、識別子が一致しない呼び出しを `Deny` する文が要る |
| エージェントを増やすとき | ロールとポリシーを 1 組ずつ増やし、バケットポリシーの `Principal` に足す | ロールは増えない。識別子のパターン（`.../runtime/<名前>/<名前>-*`）で、名前ごとに書ける |
| Runtime を作る前に書けるか | ロールを先に作れば書ける | 書ける。識別子の形式はテンプレートで決まる |
| Runtime を作り直したとき | 同じロールを使うかぎり、アクセスを引き継ぐ | Runtime ID まで `StringEquals` で指定すると、引き継がない。`<名前>-*` で指定すると、引き継ぐ |
| CloudTrail での見分け方 | ロールの ARN | AssumeRole のイベントの `userIdentity.onBehalfOf.subject`。S3 の `GetObject` のイベントは、セッション名で AssumeRole のイベントと照らす |
| 前提 | なし | Runtime が V2 か Instances であること、最新の AgentCore SDK、最新の AWS SDK。プレビューの制限（ID なしの認証情報も残る） |

エージェント ID は、ロールを置き換えるものではありません。ロールが「何ができるか」を決め、識別子が「どのエージェントか」を表します。

## 費用

料金は [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)、[AWS CloudTrail の料金](https://aws.amazon.com/cloudtrail/pricing/)、[IAM ユーザーガイドの Pricing](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html#awi-pricing)、[Amazon ECR の料金](https://aws.amazon.com/ecr/pricing/)で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| Runtime（microVM、V2、ARM） | CPU $0.1276/vCPU 時、メモリ $0.0169/GB 時（秒単位） |
| エージェント ID | プレビューのあいだは追加の料金なし |
| ECR | 保存 $0.10/GB・月。イメージは 94 MB |
| S3、CloudWatch Logs | 保存と要求の料金。オブジェクト 1 つ（49 バイト）と、数 KB のログ |
| CloudTrail の証跡 | 記録したデータイベントの件数。今回は 13 件と 25 件。CloudWatch Logs に取り込んだ量は約 33 KB と約 63 KB |

- 料金の単位は log.md の 04、計算は 19、27、29 にあります。見積もりは、3 回の実行の合計で $0.10 未満です。呼び出しの回数と時間から計算した値で、請求の画面では確かめていません。
- リソースがあった時間は、約 20 分です。証跡を足して実行し直したときは約 30 分、検索を確かめ直したときは約 50 分でした。

## 片付け

**次の操作は、このハンズオンのリソースを削除します。取り消せません。** `--yes` を付けずに実行すると、削除の対象を表示するだけで終わります。

```bash
# 1. Runtime A と B を削除し、Runtime が作ったロググループも削除する。今回は約 5 分かかった。
.venv/bin/python runtimes.py delete --yes

# 2. テンプレート、プロバイダーの順に削除する。
.venv/bin/python identity.py delete --yes

# 3. S3 バケット、ECR リポジトリ、実行ロール、バケットポリシーを削除する。
#    証跡、証跡用のバケット（中のログファイルごと）、ロググループ、CloudTrail 用のロールも削除する。
terraform -chdir=infra destroy

# 4. PC に残ったイメージと、ECR のログインの情報を消す。
docker image rm "$REPO:$TAG"
docker logout "${REPO%%/*}"
```

- `runtimes.py delete` は、Runtime の名前の完全一致で対象を選び、ロググループを正確な名前で 1 つずつ削除します。
- 手順 4 の `REPO` と `TAG` は、手順 3 の `terraform destroy` の前に設定した値を使います。
- 今回の削除の結果と、削除のあとに取り直した一覧は、log.md の 18 と 26 にあります。

## 参考資料

- [Agent and workload identity for AgentCore Runtime (preview)](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html)（Amazon Bedrock AgentCore 開発者ガイド）
- [Agent and workload identity (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html)、[Amazon Bedrock AgentCore](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-agentcore.html)、[Logging and monitoring agent and workload identity](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html)、[Create a workload identity provider](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-create-provider.html)（IAM ユーザーガイド）
- [Get started without the AgentCore CLI](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html)、[IAM Permissions for AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html)（Amazon Bedrock AgentCore 開発者ガイド）
- [Amazon S3 bucket policy for CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/create-s3-bucket-policy-for-cloudtrail.html)、[Role policy document for CloudTrail to use CloudWatch Logs for monitoring](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-required-policy-for-cloudwatch-logs.html)、[CloudTrail userIdentity element](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-event-reference-user-identity.html)（AWS CloudTrail ユーザーガイド）
- [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)
