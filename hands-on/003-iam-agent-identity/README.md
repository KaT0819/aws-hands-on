# 003 IAM のエージェント ID で、同じ IAM ロールのエージェントを見分ける

IAM のエージェントとワークロードの ID（Agent and workload identity。プレビュー。以下、エージェント ID）を Amazon Bedrock AgentCore Runtime で使い、同じ実行ロールを共有する 2 つのエージェントを、S3 のバケットポリシーと AWS CloudTrail で見分けられることを確かめるハンズオンです。公式の手順「[Agent and workload identity for AgentCore Runtime (preview)](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html)」に沿っています。

- 対象: AWS IAM（Agent and workload identity）、Amazon Bedrock AgentCore Runtime、Amazon S3、AWS CloudTrail
- 確かめた日: 2026-12-26（boto3 1.45.8、bedrock-agentcore 1.30.0、Terraform 1.17.3、AWS プロバイダー 6.75.0）
- 作業の記録: [log.md](log.md)

エージェント ID はプレビューです。機能と API は、一般提供までに変わることがあります。

## 構成

![実行する PC から Terraform と Python のスクリプトでリソースを作る構成。Runtime A と B は同じ実行ロールを使い、S3 のバケットポリシーは Runtime A の ID が付いた読み取りだけを許可する](docs/architecture.svg)

- Runtime A と B は、同じ実行ロール、同じコンテナイメージ、同じテンプレートで作ります。違いは名前だけです。
- エージェント ID を使う Runtime では、呼び出しのたびに、AWS STS が実行ロールのセッションにエージェントの識別子を付けます。識別子は `spiffe://<アカウント ID>.aws.internal/<リージョン>/bedrock-agentcore/runtime/<Runtime の名前>/<Runtime ID>` の形式です。
- バケットポリシーは、識別子（`aws:OriginIdentity/Subject`）と発行元（`aws:OriginIdentity/Issuer`）を条件にして、Runtime A の読み取りだけを許可します。
- エージェントは、モデルを呼びません。S3 のオブジェクトを 1 つ読み、結果を返すだけのコードです。

## 目的

- 同じ実行ロールを使う Runtime A と B のうち、A だけが S3 のオブジェクトを読めることを確かめる。
- Runtime A の中でも、ID の付かない認証情報では読めないことを確かめる。
- CloudTrail のイベント履歴で、エージェントの識別子がどのイベントに残るかを確かめる。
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
  - `iam:CreateWorkloadIdentityProvider`、`iam:DeleteWorkloadIdentityProvider`、`iam:GetWorkloadIdentityProvider`、`iam:ListWorkloadIdentityProviders`
  - `iam:CreateWorkloadIdentityTemplate`、`iam:PutWorkloadIdentityTemplateAttestationPolicy`、`iam:DeleteWorkloadIdentityTemplate`、`iam:GetWorkloadIdentityTemplate`、`iam:GetWorkloadIdentityTemplateAttestationPolicy`
  - `iam:PassWorkloadIdentityTemplate`（テンプレートが対象。`iam:PassedToService` は `bedrock-agentcore.amazonaws.com`）、`iam:PassRole`（実行ロールが対象）
  - `bedrock-agentcore:CreateAgentRuntime`、`GetAgentRuntime`、`ListAgentRuntimes`、`DeleteAgentRuntime`、`InvokeAgentRuntime`、`StopRuntimeSession`
  - `cloudtrail:LookupEvents`、`logs:DeleteLogGroup`
  - Terraform が作るリソース（S3 バケット、ECR リポジトリ、IAM ロール）の作成と削除

### 作られるリソース

| 作る手段 | リソース |
| --- | --- |
| Terraform（`infra/`） | S3 バケット 1 とオブジェクト 1、バケットポリシー、ECR リポジトリ 1、IAM ロール 1（実行ロール） |
| `identity.py` | ワークロード ID プロバイダー 1（アカウント単位）、ワークロード ID テンプレート 1 |
| `runtimes.py` | AgentCore Runtime 2（V2、ARM64、PUBLIC） |
| 自動で作られるもの | Runtime ごとのエンドポイント `DEFAULT`、Runtime ごとのロググループ `/aws/bedrock-agentcore/runtimes/<Runtime ID>-DEFAULT`、プロバイダーの JWT の署名の鍵 2 つ（IAM が管理する） |

- ワークロード ID プロバイダー、テンプレート、Runtime のテンプレートの指定（`workloadIdentityTemplateArn`）は、Terraform の AWS プロバイダー 6.75.0 と AWS Cloud Control プロバイダー 1.112.0 に対応するリソースと引数がありません。この 3 つは、Python（boto3）のスクリプトで作成と削除を行います。
- テンプレートを使う Runtime には、AgentCore Identity のワークロード ID は作られません。
- ロググループは、Runtime を削除しても残ります。`runtimes.py delete` が、Runtime と一緒に削除します。
- VPC、NAT ゲートウェイ、KMS のカスタマー管理の鍵、CloudTrail の証跡は作りません。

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

### 1. S3、ECR、実行ロールを作る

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

証跡は作りません。イベント履歴（`lookup-events`）は、管理イベントだけを 90 日分、検索できます。S3 の `GetObject` はデータイベントのため、イベント履歴には出ません。

### テスト

AWS を呼ばない処理（リージョンの決定、識別子の組み立て、表の作成と期待との照合、再試行、CloudTrail のイベントの読み取り、Terraform の出力の読み取り、コンテナの中の読み取りの結果の整形）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
uv pip install -r requirements-dev.txt
.venv/bin/python -m pytest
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

実行して分かったことは次のとおりです。

- `runtimes.py show` の `workloadIdentityDetails` は、A も B も `null` だった。識別子は API の応答に含まれない。実際の値は、CloudTrail の AssumeRole のイベントで確かめた。
- import の前に作ったクライアントの呼び出し元は、`assumed-role/<実行ロール>/snapstart-build-DEFAULT` だった。V2 の Runtime は、用意したスナップショットからエージェントを起動する。モジュールの読み込み時に作ったクライアントは、スナップショットを作ったときのセッションの認証情報を持っていた。
- Runtime のログに、AgentCore SDK の次の警告が出ていた: `boto3 clients created before bedrock_agentcore was imported keep using the execution role credentials (services: s3, sts). Import bedrock_agentcore before creating boto3 clients.`
- 呼び出し 1 回（セッション 1 つ）につき、実行ロールの AssumeRole のイベントが 3 件あった。2 件は ID なし、1 件は ID 付きで、セッション名は同じ `AgentCore-MicroVM-<ID>-DEFAULT` だった。
- 同じ実行ロールの AssumeRole を `onBehalfOf.subject` ごとに数えると、ID なしが 34 件、A が 2 件、B が 2 件だった。ID なしには、Runtime の作成時（`BedrockAgentCore-<UUID>`）と、スナップショットの作成時（`snapstart-build-DEFAULT`）のセッションが含まれる。
- AssumeRole のイベントの `responseElements.credentials.accessKeyId` で、後続の呼び出しを検索したが、0 件だった。セッションの呼び出しのイベントのアクセスキー ID は、AssumeRole のイベントの値と一致しなかった。セッション名（検索の属性 `Username`）で検索すると、そのセッションの呼び出しを一覧にできた。エージェント ID を使わない Runtime のセッションでも、キーは一致しなかった。Runtime の作成時の AgentCore 自身のセッション（`BedrockAgentCore-<UUID>`）では一致した。使用の側の `sessionContext.attributes.creationDate` は、AssumeRole の `eventTime` と同じ値だった。一致しない理由は、公式ドキュメントからは確認できなかった（log.md の 16 の試行 4）。
- AssumeRole のイベントの本体には、`sessionToken` が含まれる。`cloudtrail.py --raw` は、この値を除いて表示する。
- テンプレートを削除した直後（約 3 秒後）の呼び出しは、`RuntimeClientError`（`Received error (500) from runtime`）になり、Runtime のログに `Could not obtain workload identity credentials: CredentialRetrievalError` が出た。約 1 分後の呼び出しは、`AccessDeniedException` になった（log.md の 17）。

### 公式の説明と違った点

- AgentCore の開発者ガイドは、後続の呼び出しのイベントについて「show the execution role's session, not the identity」と説明している。今回は、ID 付きの認証情報で呼んだ STS の `GetCallerIdentity` のイベントに `onBehalfOf` が付いていた。IAM ユーザーガイドの「Calls to other AWS services」の説明（`onBehalfOf` に識別子が入る。入っていない場合はアクセスキー ID でたどる）とは一致する。
- IAM ユーザーガイドは、AssumeRole のイベントのアクセスキー ID で後続の呼び出しをたどる手順を示している。今回は、この方法では 0 件だった。Runtime の中で使われる認証情報のアクセスキー ID が、AssumeRole のイベントの値と違うためである。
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
| CloudTrail での見分け方 | ロールの ARN | AssumeRole のイベントの `userIdentity.onBehalfOf.subject` |
| 前提 | なし | Runtime が V2 か Instances であること、最新の AgentCore SDK、最新の AWS SDK。プレビューの制限（ID なしの認証情報も残る） |

エージェント ID は、ロールを置き換えるものではありません。ロールが「何ができるか」を決め、識別子が「どのエージェントか」を表します。

## 費用

料金は [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)、[IAM ユーザーガイドの Pricing](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html#awi-pricing)、[Amazon ECR の料金](https://aws.amazon.com/ecr/pricing/)で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| Runtime（microVM、V2、ARM） | CPU $0.1276/vCPU 時、メモリ $0.0169/GB 時（秒単位） |
| エージェント ID | プレビューのあいだは追加の料金なし |
| ECR | 保存 $0.10/GB・月。イメージは 94 MB |
| S3、CloudWatch Logs | 保存と要求の料金。オブジェクト 1 つ（49 バイト）と、数 KB のログ |

- 料金の単位は log.md の 04、計算は 19 にあります。見積もりは $0.02 未満です。呼び出しの回数と時間から計算した値で、請求の画面では確かめていません。
- リソースがあった時間は、約 20 分です。

## 片付け

**次の操作は、このハンズオンのリソースを削除します。取り消せません。** `--yes` を付けずに実行すると、削除の対象を表示するだけで終わります。

```bash
# 1. Runtime A と B を削除し、Runtime が作ったロググループも削除する。今回は約 5 分かかった。
.venv/bin/python runtimes.py delete --yes

# 2. テンプレート、プロバイダーの順に削除する。
.venv/bin/python identity.py delete --yes

# 3. S3 バケット、ECR リポジトリ、実行ロール、バケットポリシーを削除する。
terraform -chdir=infra destroy

# 4. PC に残ったイメージと、ECR のログインの情報を消す。
docker image rm "$REPO:$TAG"
docker logout "${REPO%%/*}"
```

- `runtimes.py delete` は、Runtime の名前の完全一致で対象を選び、ロググループを正確な名前で 1 つずつ削除します。
- 手順 4 の `REPO` と `TAG` は、手順 3 の `terraform destroy` の前に設定した値を使います。
- 今回の削除の結果と、削除のあとに取り直した一覧は、log.md の 18 にあります。

## 参考資料

- [Agent and workload identity for AgentCore Runtime (preview)](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html)（Amazon Bedrock AgentCore 開発者ガイド）
- [Agent and workload identity (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html)、[Amazon Bedrock AgentCore](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-agentcore.html)、[Logging and monitoring agent and workload identity](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html)、[Create a workload identity provider](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-create-provider.html)（IAM ユーザーガイド）
- [Get started without the AgentCore CLI](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html)、[IAM Permissions for AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html)（Amazon Bedrock AgentCore 開発者ガイド）
- [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)
