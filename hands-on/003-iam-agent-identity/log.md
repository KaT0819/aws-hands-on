# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- 実行した日は、[README.md](README.md) の冒頭にあります。出力の中の時刻は UTC です。
- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on AWS_REGION=us-west-2` を済ませた端末で、`hands-on/003-iam-agent-identity/` の中から実行しています。
- 各項目は「ねらい → 参考にした箇所 → 実行した内容 → 結果 → 考えた原因 → 次に試すこと」の順に書いています。該当しない欄は省いています。

## 01. 公式の手順を読む（成功）

- ねらい: 何を作ればエージェントに ID が付くのかと、プレビューの制限を把握する。
- 参考にした箇所:
  - 手順の正本: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html>
  - 機能の全体: <https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html>
  - AgentCore との組み合わせ: <https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-agentcore.html>
  - CloudTrail: <https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html>
- 結果: 手順に反映した点は次のとおり。
  - 作るものは、ワークロード ID プロバイダー、ワークロード ID テンプレート、テンプレートを指定した Runtime の 3 つ。
  - エージェントのコードでは、boto3 のクライアントを作る前に SDK を import する。
    > The AgentCore SDK gets the agent’s identity credentials for you. Import `bedrock_agentcore` before you create any boto3 client.
  - プレビューのあいだ、エージェントは ID なしの認証情報も持つ。識別子を名指しした `Deny` だけでは、ID なしの呼び出しを止められない。
    > During the preview, your agent also has the execution role’s credentials without its identity. Calls made with them, or made when the AgentCore SDK can’t get the identity credentials, go out without the identity, and a `Deny` that names the agent’s identity doesn’t stop them. To limit a resource to the agent’s identity, deny the role when the identity doesn’t match
  - テンプレートを作った直後は、呼び出しが 403 になることがある。
    > After you create a template or change its attestation policy, invocations can fail with an `AccessDeniedException` (HTTP 403) for a few minutes while the change propagates.
  - 識別子は発行元の中でだけ一意なので、ポリシーでは識別子と発行元の両方を条件にする。
    > An identifier is unique only within its provider, so always match both.
- 次に試すこと: プレビューの制限を、実際の出力で確かめる。Runtime A の中に、ID 付きと ID なしの 2 つのクライアントを置く。403 に備えて、呼び出しのスクリプトに再試行を入れる。

## 02. Terraform で作れる範囲を調べる（一部は作れない）

- ねらい: リソースをすべて Terraform で作る。
- 参考にした箇所: Terraform Registry の AWS プロバイダー 6.75.0 と AWS Cloud Control プロバイダー 1.112.0 のリソースの一覧、`aws_bedrockagentcore_agent_runtime` と `awscc_bedrockagentcore_runtime` の引数。
- 結果:
  - IAM のワークロード ID プロバイダーとテンプレートに対応するリソースは、どちらのプロバイダーにもなかった。
  - Runtime のリソースには、どちらにも、テンプレートを指定する引数（`workload_identity_template_arn`）がなかった。
- 考えた原因: 機能がプレビューで、プロバイダーの対応がまだ行われていない。
- 次に試すこと: S3、ECR、IAM ロール、バケットポリシーは Terraform で作る。プロバイダー、テンプレート、Runtime は、boto3 のスクリプト（`identity.py`、`runtimes.py`）で作る。スクリプトは、名前と ARN を `terraform output -json` から読む。

## 03. AgentCore SDK の実装を読む（成功）

- ねらい: 「import の前に作ったクライアント」が、どの認証情報を使うのかを、実行の前に把握する。
- 参考にした箇所: `bedrock-agentcore` 1.30.0 の `runtime/workload_identity_credentials.py`。
- 実行した内容: 作業用の環境に SDK を入れて、ソースを読んだ。
- 結果:
  - SDK は、import された時点で、botocore の認証情報の解決の順に、ID 付きの認証情報を返す処理を加える。
  - その処理は、呼び出しのリクエストヘッダー `X-Amzn-Bedrock-AgentCore-Runtime-Encrypted-Workload-Identity-Context` の値を、AgentCore の `GetIAMWorkloadIdentityCredentials` に渡して、ID 付きの認証情報を受け取る。
  - import の前に作ったクライアントは、作った時点の認証情報（実行ロールのセッション）を持ったままになる。
- 次に試すこと: `agent/main.py` で、import の前に S3 と STS のクライアントを作り、「ID なし」の経路として使う。

## 04. 料金の単位を確かめる（成功）

- ねらい: 費用の上限の目安（0.5 USD）に収まるかを判断する。
- 参考にした箇所: <https://aws.amazon.com/bedrock/agentcore/pricing/>、<https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html#awi-pricing>、<https://aws.amazon.com/ecr/pricing/>
- 結果:

  | 対象 | 課金の単位 |
  | --- | --- |
  | Runtime（microVM、V2、ARM） | CPU $0.1276/vCPU 時、メモリ $0.0169/GB 時。秒単位、最小 1 秒 |
  | エージェント ID | プレビューのあいだは追加の料金なし |
  | ECR | 保存 $0.10/GB・月 |

  - Runtime は、セッションが動いている時間にだけ課金される。エージェントはモデルを呼ばず、S3 を 2 回読むだけなので、1 回の呼び出しは 1 秒未満で終わる。
  - セッションが残る時間を短くするため、Runtime の設定で、待機の上限を 60 秒、セッションの上限を 600 秒にした。呼び出しのスクリプトは、応答のあとにセッションを止める。
- 残り: スナップショットの作成に対する課金は、料金のページに記載がなかった。

## 05. 着手の前の状態を記録する（成功）

- ねらい: 片付けのあとに、何が残ったかを比べられるようにする。
- 実行した内容: 読み取りの API で、プロバイダー、Runtime、AgentCore Identity のワークロード ID、ロググループ、`hands-on-003` で始まる S3 バケット・ECR リポジトリ・IAM ロールの一覧を取った。
- 結果: すべて 0 件。サービスにリンクされたロール `AWSServiceRoleForBedrockAgentCoreRuntimeIdentity` は、すでにあった。

## 06. コンテナを PC で起動して確かめる（失敗 → 修正）

- ねらい: Runtime に載せる前に、コンテナが 8080 番で応答することを確かめる。
- 参考にした箇所: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html>（`/ping` と `/invocations`）
- 実行した内容: イメージをビルドし、認証情報を渡さずにコンテナを起動して、`/ping` と `/invocations` を呼んだ。
- 結果: `/ping` は成功。`/invocations` は、表の形の応答ではなく、エラーだけを返した。
  ```text
  {"status":"Healthy","time_of_last_update":1798267251}
  {"error":"Unable to locate credentials"}
  ```
- 考えた原因: 呼び出し元の ARN を調べる `caller_arn`（`agent/s3_check.py`）が、`ClientError` だけを捕まえていた。認証情報がないときの例外（`NoCredentialsError`）は `ClientError` ではないため、ハンドラの外まで例外が出た。Runtime の上でも、SDK が ID 付きの認証情報を取れなかったときに、同じ経路で応答の全体が失われる。
- 直した内容: 認証情報がない場合の試験を先に書き、失敗することを確かめた（1 failed）。`caller_arn` が、例外の種類にかかわらずエラーの文字列を返すように直した。再実行で、試験はすべて成功した。
- 再実行の結果: `/invocations` が、`with_identity` と `without_identity` のそれぞれに `allowed: false` とエラーの文面を入れた応答を返した。

## 07. S3、ECR、実行ロールを作る（成功）

- ねらい: バケットポリシーがない状態を先に作り、ロールの権限だけでは A と B を見分けられないことを確かめられるようにする。
- 実行した内容:
  ```bash
  terraform -chdir=infra init
  terraform -chdir=infra apply -var restrict_to_agent_a=false
  ```
- 結果（06:44:40）:
  ```text
  Apply complete! Resources: 6 added, 0 changed, 0 destroyed.

  agent_a_subject_pattern = "spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-*"
  bucket_name = "hands-on-003-agent-identity-310e19a89997d23a155725ed7b"
  execution_role_arn = "arn:aws:iam::123456789012:role/hands-on-003-agent-execution"
  restrict_to_agent_a = false
  ```
- 補足: 実行ロールの権限は、ECR からの取得、ログの出力、`s3:GetObject` だけにした。公式の実行ロールの例（<https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html>）にある X-Ray、CloudWatch のメトリクス、Bedrock のモデルの呼び出し、`logs:PutResourcePolicy` は入れていない。この影響は 14 に書いた。

## 08. コンテナイメージを push する（成功）

- 実行した内容: README の手順 2 のコマンド。
- 結果（06:44:58）: ARM64 のイメージ（94 MB）が、タグ `v1` で ECR に入った。

## 09. プロバイダーとテンプレートを作る（作成は成功、表示で失敗 → 修正）

- ねらい: アカウント単位のプロバイダーと、Runtime 用のテンプレート定義から作るテンプレートを用意する。
- 参考にした箇所: 公式の手順の「Create a workload identity provider」「Create a workload identity template」。
- 実行した内容:
  ```bash
  .venv/bin/python identity.py create
  .venv/bin/python identity.py show
  ```
- 結果（作成、06:45:15）: 成功。テンプレートには、識別子の形式と証明ポリシーが書き込まれていた。プロバイダーには、JWT の署名の鍵が 2 つ（RS256、ES384）作られていた。
  ```text
  "Scheme": "SPIFFE",
  "WorkloadIdentityDomain": "123456789012.aws.internal",
  ...
  "PathPattern": "{aws:RequestedRegion}/bedrock-agentcore/runtime/{aws:WorkloadAttestation/aws/bedrock-agentcore/RuntimeName}/{aws:WorkloadAttestation/aws/bedrock-agentcore/RuntimeId}",
  "AttestationPolicy": {
    "Version": "2012-10-17",
    "Statement": [
      {
        "Sid": "OnlyAgentCoreRuntime",
        "Effect": "Allow",
        "Principal": { "Service": "bedrock-agentcore.amazonaws.com" },
        "Action": "sts:IssueWorkloadIdentityContext",
        "Condition": { "StringEquals": { "aws:SourceAccount": "123456789012" } }
      }
    ]
  }
  ```
- 結果（表示）: `identity.py show` が、証明ポリシーの表示で止まった。
  ```text
    File ".../identity.py", line 86, in describe
      show("証明ポリシー", json.loads(policy["AttestationPolicy"]))
  TypeError: the JSON object must be str, bytes or bytearray, not dict
  ```
- 考えた原因: IAM のロールの信頼ポリシーと同じく、文字列で返ると想定して `json.loads` を書いていた。boto3 1.45.8 は、`AttestationPolicy` を辞書に変換して返す。
- 直した内容: `json.loads` を外した。作成の表示から、応答のメタデータ（`ResponseMetadata`）も除いた。
- 再実行の結果: プロバイダー、テンプレート、証明ポリシーが表示された。

## 10. Runtime A と B を作る（成功）

- ねらい: 名前だけが違う Runtime を 2 つ作る。
- 参考にした箇所: 公式の手順の「Create an agent runtime that uses the template」。`CreateAgentRuntime` に `workloadIdentityTemplateArn` を渡し、`platformVersion` を `V2` にする。
- 実行した内容:
  ```bash
  .venv/bin/python runtimes.py create
  .venv/bin/python runtimes.py show
  ```
- 結果: 06:45:35 に作成を始め、06:48:58 に 2 つとも `READY` になった（約 3 分半）。テンプレートを渡すための権限（`iam:PassWorkloadIdentityTemplate`）の不足は起きなかった。
  ```text
  --- Runtime handson003_agent_a
  {
    "agentRuntimeId": "handson003_agent_a-X7gbCmDysw",
    "status": "READY",
    "platformVersion": "V2",
    "roleArn": "arn:aws:iam::123456789012:role/hands-on-003-agent-execution",
    "workloadIdentityTemplateArn": "arn:aws:iam::123456789012:workload-identity-template/hands-on-003-agentcore-runtime",
    "workloadIdentityDetails": null,
    "識別子（形式から組み立てた値）": "spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-X7gbCmDysw"
  }
  ```
- 予想と違った点: `GetAgentRuntime` の応答に、識別子が入っていると予想していた。実際は `workloadIdentityDetails` が `null` で、識別子を返す項目はなかった。AgentCore Identity のワークロード ID の一覧にも、この Runtime の分は増えていなかった。
- 次に試すこと: 識別子は、テンプレートの形式から組み立てて表示する。実際に付いた値は、CloudTrail のイベントで確かめる（15）。

## 11. バケットポリシーがない状態で呼び出す（成功）

- ねらい: ロールの権限だけでは、A と B を見分けられないことを確かめる。
- 実行した内容: `.venv/bin/python invoke.py --json`
- 結果（06:49:06）: 403 にはならず、A も B も 1 回目の呼び出しで応答した。テンプレートの作成から約 4 分後。4 行すべて許可。
  ```text
  バケットポリシー: なし（ロールの権限だけで判定）
  Runtime             認証情報  結果  詳細
  ------------------  --------  ----  ------------------------------------------------
  handson003_agent_a  ID 付き   許可  agent identity hands-on: report for agent A only
  handson003_agent_a  ID なし   許可  agent identity hands-on: report for agent A only
  handson003_agent_b  ID 付き   許可  agent identity hands-on: report for agent A only
  handson003_agent_b  ID なし   許可  agent identity hands-on: report for agent A only
  ```
- 予想と違った点: 「ID なし」の呼び出し元は、呼び出しごとのセッションと同じ名前になると予想していた。実際は、A も B も `snapstart-build-DEFAULT` だった。
  ```text
  "with_identity":    { "caller": "arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-e9b547d4-DEFAULT", ... }
  "without_identity": { "caller": "arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/snapstart-build-DEFAULT", ... }
  ```
- 考えた原因: V2 の Runtime は、あらかじめ作ったスナップショットからエージェントを起動する。モジュールの読み込み時に作ったクライアントは、スナップショットを作ったときのセッションの認証情報を持ったまま復元された、と考えた。CloudTrail に、このセッション名の AssumeRole が 20 件あった（15）。スナップショットの仕組みについての公式の説明は確かめていない。

## 12. バケットポリシーを付ける（成功）

- ねらい: Runtime A の識別子と、このプロバイダーだけを許可する。
- 参考にした箇所: 公式の手順の「Control access to a resource with the agent’s identity」の例（`Allow` 1 つと `Deny` 2 つ）。
- 実行した内容: `terraform -chdir=infra apply`
- 結果（06:49:27）: `Apply complete! Resources: 1 added, 0 changed, 0 destroyed.` 付いたポリシーの条件は次のとおり。
  ```text
  AllowAgentA                Allow  StringLike      aws:OriginIdentity/Subject = spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-*
                                    StringEquals    aws:OriginIdentity/Issuer  = arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity
  DenyRoleWithoutAgentA      Deny   StringNotLike   aws:OriginIdentity/Subject = （同じパターン）
  DenyRoleWithOtherProvider  Deny   StringNotEquals aws:OriginIdentity/Issuer  = （同じ ARN）
  ```

## 13. バケットポリシーを付けた状態で呼び出す（成功）

- ねらい: A の ID 付きだけが読めることを確かめる。
- 実行した内容: `.venv/bin/python invoke.py --json`
- 結果（06:49:39。ポリシーを付けてから約 10 秒後）: 期待どおり。再試行は起きなかった。
  ```text
  バケットポリシー: Runtime A の ID だけを許可
  Runtime             認証情報  結果  詳細
  ------------------  --------  ----  ------------------------------------------------
  handson003_agent_a  ID 付き   許可  agent identity hands-on: report for agent A only
  handson003_agent_a  ID なし   拒否  AccessDenied
  handson003_agent_b  ID 付き   拒否  AccessDenied
  handson003_agent_b  ID なし   拒否  AccessDenied

  すべて期待どおり。
  ```
- エラーの文面（B の ID 付き）:
  ```text
  User: arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-4343462b-DEFAULT is not authorized to perform: s3:GetObject on resource: "arn:aws:s3:::hands-on-003-agent-identity-310e19a89997d23a155725ed7b/report.txt" with an explicit deny in a resource-based policy
  ```
- 分かったこと: エラーの文面には、ロールのセッションの ARN だけが出る。エージェントの識別子は出ない。A の ID 付き（許可）と B の ID 付き（拒否）は、ARN の形が同じで、文面からは見分けられない。

## 14. Runtime のログを確かめる（成功。権限の不足を 1 件確認）

- ねらい: SDK が、ID なしのクライアントについて何かを出力しているかを確かめる。
- 実行した内容: ロググループ `/aws/bedrock-agentcore/runtimes/<Runtime ID>-DEFAULT` のログを読んだ。
- 結果: 呼び出しのたびに、SDK の警告が出ていた。
  ```text
  boto3 clients created before bedrock_agentcore was imported keep using the execution role credentials (services: s3, sts). Import bedrock_agentcore before creating boto3 clients.
  ```
- 権限の不足: CloudTrail のイベント履歴で、Runtime の作成時に、実行ロールのセッションが行った `PutResourcePolicy`（CloudWatch Logs）が `AccessDenied` になっていた。A と B で 1 件ずつ。
  ```text
  2026-12-26T06:45:35Z logs.amazonaws.com PutResourcePolicy  BedrockAgentCore-bd341d1d-…  AccessDenied
  2026-12-26T06:45:36Z logs.amazonaws.com PutResourcePolicy  BedrockAgentCore-df22a714-…  AccessDenied
  ```
- 考えた原因: 07 で、実行ロールに `logs:PutResourcePolicy` を入れなかった。公式の実行ロールの例には、このアクションがある。
- 影響: ロググループとログストリームは作られ、エージェントのログは出力された。このハンズオンで確かめる内容には影響しなかった。`logs:PutResourcePolicy` を付けた場合の違いは確かめていない。

## 15. CloudTrail で AssumeRole のイベントを調べる（成功）

- ねらい: エージェントの識別子が、どのイベントに残るかを確かめる。
- 参考にした箇所: 公式の手順の「Find the agent’s identity in CloudTrail」。イベント名 `AssumeRole` で検索し、`userIdentity.onBehalfOf` を見る。
- 実行した内容: 呼び出しの約 5 分後に `.venv/bin/python cloudtrail.py` を実行した。
- 結果: 実行ロールの AssumeRole が 38 件あった。
  ```text
  セッション名                              ID 付き  ID なし
  BedrockAgentCore-<UUID>（6 種類）               0        1（それぞれ）
  snapstart-build-DEFAULT                         0       20
  AgentCore-MicroVM-e9b547d4-DEFAULT              1        2
  AgentCore-MicroVM-cad5611a-DEFAULT              1        2
  AgentCore-MicroVM-e23c2e13-DEFAULT              1        2
  AgentCore-MicroVM-4343462b-DEFAULT              1        2

  ID ごとの件数:
     34 件  （ID なし）
      2 件  spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-X7gbCmDysw
      2 件  spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-SY9woP4vYY
  ```
- ID の付いた AssumeRole のイベント（抜粋）:
  ```json
  {
    "userIdentity": {
      "type": "AssumedRole",
      "invokedBy": "bedrock-agentcore.amazonaws.com",
      "onBehalfOf": {
        "workloadIdentityTemplateArn": "arn:aws:iam::123456789012:workload-identity-template/hands-on-003-agentcore-runtime",
        "subject": "spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-SY9woP4vYY",
        "subjectType": "workload",
        "issuer": "arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity"
      }
    },
    "eventTime": "2026-12-26T06:49:47Z",
    "eventSource": "sts.amazonaws.com",
    "eventName": "AssumeRole",
    "requestParameters": {
      "roleArn": "arn:aws:iam::123456789012:role/hands-on-003-agent-execution",
      "roleSessionName": "AgentCore-MicroVM-4343462b-DEFAULT",
      "durationSeconds": 3600,
      "providedContexts": [
        { "providerArn": "arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity" }
      ]
    },
    "responseElements": {
      "credentials": { "accessKeyId": "ASIAXXXXXXXXXXXXXXXX", "sessionToken": "<省略>", "expiration": "2026-12-26T07:49:47Z" },
      "assumedRoleUser": { "assumedRoleId": "<ID>:AgentCore-MicroVM-4343462b-DEFAULT", "arn": "arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-4343462b-DEFAULT" }
    },
    "additionalEventData": {
      "sourceAccount": "123456789012",
      "sourceArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:runtime/handson003_agent_b-SY9woP4vYY/runtime-endpoint/DEFAULT"
    }
  }
  ```
- 予想と違った点:
  - 1 回の呼び出しに、ID 付きの AssumeRole が 1 件あると予想していた。実際は、同じセッション名で 3 件（ID なし 2 件、ID 付き 1 件）あった。
  - 同じ実行ロールの AssumeRole の大半（38 件のうち 34 件）は、ID なしだった。内訳は、セッション名が `BedrockAgentCore-<UUID>` のものが 6 件、`snapstart-build-DEFAULT` が 20 件、呼び出しごとのセッション（`AgentCore-MicroVM-…`）が 8 件である。
  - `sts.amazonaws.com` の `IssueWorkloadIdentityContext` のイベントも 4 件あった。`attestedFacts` に Runtime の名前、Runtime ID、バージョン、セッション ID が入り、`responseElements.subject` に識別子が入っていた。
- 失敗（表示の内容）: `cloudtrail.py --raw` の最初の版は、イベントの本体をそのまま表示した。AssumeRole のイベントの `responseElements.credentials.sessionToken` には、セッショントークンの値が入っている。公式の例では `"sessionToken": "<session-token>"` と書かれている箇所である。
  - 直した内容: 出力を保存したファイルを削除した。`sessionToken` を `<省略>` に置き換える処理（`trail.without_secrets`）を、試験から先に書いて加えた。
  - 再実行の結果: `--raw` の出力に、トークンの値は含まれない。

## 16. ID の付いたセッションの呼び出しをたどる（公式の方法で 0 件 → 別の方法で成功）

- ねらい: AssumeRole のイベントから、そのセッションが行った呼び出しをたどる。S3 の `GetObject` はデータイベントで、イベント履歴には出ない。管理イベントに出る呼び出しとして、エージェントのコードが行う STS の `GetCallerIdentity` を使う。
- 参考にした箇所: IAM ユーザーガイドの「Logging and monitoring agent and workload identity」。
  > Copy the access key ID from `responseElements.credentials.accessKeyId`.
  >
  > For **Lookup attributes**, choose **Access key ID**, and then paste the access key ID.
- 試行 1: ID の付いた AssumeRole のイベント 4 件のアクセスキー ID（末尾 `KEDU`、`K2JN`、`XMNS`、`HTG7`）で、それぞれ `lookup-events` を実行した。
  - 結果: 4 件とも 0 件。
  - 考えた原因: イベントが届くまでの遅れを考えた。15 の検索では、同じ時刻の AssumeRole がすでに出ているため、遅れではない。
- 試行 2: 実行ロールのセッションが行った呼び出しを、時間の範囲だけで一覧にした。
  - 結果: 24 件。`AgentCore-MicroVM-…` のセッションの呼び出しは、セッションごとに 3 件あった。アクセスキー ID の末尾は、AssumeRole のイベントの値と 1 つも一致しなかった。
    ```text
    AssumeRole のイベント                  ASIA…KEDU
    GetIAMWorkloadIdentityCredentials      ASIA…HAEK
    GetCallerIdentity                      ASIA…SXRI
    CreateLogStream                        ASIA…UQC2
    ```
  - 考えた原因: この時点では分からなかった。1 つのセッション名に AssumeRole が 3 件あるが、その 3 件のキーとも一致しない。あとで調べた結果は、試行 4 に書いた。
- 試行 3: 検索の属性を、セッション名（`Username`）に変えた。`cloudtrail.py --calls` に入れた。
  - 結果: セッションごとに 3 件が出た。
    ```text
    セッション AgentCore-MicroVM-e9b547d4-DEFAULT の呼び出し: 3 件
      2026-12-26T06:49:11Z  bedrock-agentcore.amazonaws.com   GetIAMWorkloadIdentityCredentials   ASIA…HAEK  onBehalfOf なし
      2026-12-26T06:49:11Z  sts.amazonaws.com                 GetCallerIdentity                   ASIA…SXRI  onBehalfOf あり
      2026-12-26T06:49:12Z  logs.amazonaws.com                CreateLogStream                     ASIA…UQC2  onBehalfOf なし
    ```
- 試行 4: アクセスキー ID が一致しない範囲を調べた。
  - ねらい: 不一致が、エージェント ID を使うセッションだけで起きるのかを切り分ける。
  - 実行した内容: イベント履歴の読み取りだけで、実行ロールの AssumeRole のイベント（発行の側）と、そのセッションが行った呼び出しのイベント（使用の側）を、セッション名ごとに照合した。比べた項目は、アクセスキー ID と、発行の側の `eventTime`、使用の側の `userIdentity.sessionContext.attributes.creationDate` である。エージェント ID を使わない Runtime（002 のハンズオン）と、Lambda 関数（別のハンズオン）のセッションも、同じ方法で照合した。
  - 結果:

    | セッション | 発行したキー | 使用されたキー | キーの一致 |
    | --- | --- | --- | --- |
    | `AgentCore-MicroVM-…`（5 セッション。17 の呼び出しの分を含む） | 14 | 14 | 0 |
    | `snapstart-build-DEFAULT` | 20 | 8 | 0 |
    | `BedrockAgentCore-<UUID>`（6 セッション） | 6 | 4 | 4 |
    | 002 の Runtime の `AgentCore-MicroVM-…`（エージェント ID なし） | 2 | 1 | 0 |
    | Lambda 関数のセッション | 2 | 2 | 2 |

    `AgentCore-MicroVM-…` のセッションでは、キーは一致しないが、時刻は対応していた。使用の側の `creationDate` は、すべて、同じセッション名の AssumeRole の `eventTime` のどれかと同じ値だった。
    ```text
    セッション AgentCore-MicroVM-e9b547d4-DEFAULT（識別子は Runtime A）
      発行  06:49:09  ASIA…KBJ3  ID なし
      発行  06:49:09  ASIA…O3GR  ID なし
      発行  06:49:11  ASIA…KEDU  ID 付き
      使用  06:49:11  GetIAMWorkloadIdentityCredentials  ASIA…HAEK  creationDate=06:49:09
      使用  06:49:11  GetCallerIdentity                  ASIA…SXRI  creationDate=06:49:11
      使用  06:49:12  CreateLogStream                    ASIA…UQC2  creationDate=06:49:09
    ```
    ID 付きの認証情報で呼んだ `GetCallerIdentity` の `creationDate`（06:49:11）は、ID 付きの AssumeRole の `eventTime` と同じだった。ほかの 3 つの呼び出しごとのセッションでも同じだった。テンプレートを削除したあとのセッション（17）は、ID 付きの AssumeRole が失敗してキーが発行されておらず、発行 2、使用 2 で、キーの一致は 0 だった。
  - わかったこと: エージェント ID の有無に関係なく、Runtime の中で使われる認証情報は、AssumeRole のイベントに残る認証情報とアクセスキー ID が違う。AgentCore 自身のセッション（`BedrockAgentCore-<UUID>`。ロググループの作成など）と、Lambda 関数のセッションでは一致する。IAM ユーザーガイドの手順は、両者が同じであることを前提にしているため、Runtime のセッションでは 0 件になる。Runtime のセッションは、セッション名で検索し、`creationDate` を AssumeRole の `eventTime` と照らすと、どの AssumeRole に対応するかを秒の単位で判断できる。ID なしの 2 件は同じ秒に発行されているため、この 2 件のあいだの区別はできない。
  - 残り: Runtime の中で別のアクセスキー ID になる理由は、公式ドキュメント（IAM ユーザーガイドの「Logging and monitoring agent and workload identity」、AgentCore の開発者ガイドの該当のページ、CloudTrail の `userIdentity` の説明）からは確認できなかった。
- 予想と違った点: AgentCore の開発者ガイドは、後続の呼び出しのイベントに ID は出ないと説明している。
  > Events for the agent’s later calls to other AWS services show the execution role’s session, not the identity.

  実際は、ID 付きの認証情報で呼んだ `GetCallerIdentity` のイベントに、`userIdentity.onBehalfOf`（識別子、発行元、テンプレート）が付いていた。A のセッションには A の識別子、B のセッションには B の識別子が入っていた。IAM ユーザーガイドの表の説明とは一致する。
  > The workload's identifier, provider, and template, in `userIdentity.onBehalfOf`. If an event doesn't have that field, match the session's access key ID to the AssumeRole event that created the session.

  ID なしのセッション（`snapstart-build-DEFAULT`）の `GetCallerIdentity` には、`onBehalfOf` は付いていなかった。
- 残り: STS 以外のサービスの管理イベントに `onBehalfOf` が付くかは、確かめていない。

## 17. テンプレートを削除して呼び出す（1 回目は 500、2 回目は公式どおり 403）

- ねらい: エージェントの ID を止める操作を確かめる。Runtime を残したまま、テンプレートを先に削除する。
- 参考にした箇所: 公式の手順の「Stop an agent’s identity」。
  > To stop an agent’s identity, delete its template. This affects every agent runtime that uses the template: every invocation fails with an `AccessDeniedException` (HTTP 403), including invocations of existing sessions.
- 実行した内容:
  ```bash
  # 対象の表示だけ。
  .venv/bin/python identity.py delete
  # テンプレート、プロバイダーの順に削除する。
  .venv/bin/python identity.py delete --yes
  # Runtime A を 1 回ずつ呼び出す（再試行なし）。
  .venv/bin/python invoke.py --attempts 1
  ```
- 結果（削除、06:57:18）:
  ```text
  テンプレートを削除した: arn:aws:iam::123456789012:workload-identity-template/hands-on-003-agentcore-runtime
  プロバイダーの削除を開始した: arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity
  削除の状態: SUCCEEDED
  プロバイダーは残っていない。
  ```
- 結果（呼び出し 1 回目、削除の約 3 秒後）: 403 ではなく、500 のエラーになった。
  ```text
  An error occurred (RuntimeClientError) when calling the InvokeAgentRuntime operation: Received error (500) from runtime. Please check your CloudWatch logs for more information.
  ```
  Runtime のログ:
  ```text
  Could not obtain workload identity credentials: CredentialRetrievalError
  ```
- 結果（呼び出し 2 回目、削除の約 1 分後）: 公式の説明どおりのエラーになった。
  ```text
  An error occurred (AccessDeniedException) when calling the InvokeAgentRuntime operation: Bedrock AgentCore is not authorized to issue an IAM workload identity context using workload identity template arn:aws:iam::123456789012:workload-identity-template/hands-on-003-agentcore-runtime.
  ```
- 考えた原因: 1 回目は、AgentCore が呼び出しを受け付けてエージェントを起動し、エージェントの中で SDK が ID 付きの認証情報を取れなかった、と考えた。ログの文面が SDK のものであることが根拠である。2 回目は、AgentCore が呼び出しの時点で拒否している。削除が反映されるまでの時間の差と考えたが、公式の説明は確かめていない。

## 18. 片付けと、残りの確認（成功）

- 実行した内容:
  ```bash
  .venv/bin/python runtimes.py delete --yes
  terraform -chdir=infra destroy
  ```
- 結果（Runtime、06:58:37〜07:01:59）:
  ```text
  Runtime handson003_agent_a は残っていない。
  Runtime handson003_agent_b は残っていない。
  ロググループを削除した: /aws/bedrock-agentcore/runtimes/handson003_agent_a-X7gbCmDysw-DEFAULT
  ロググループを削除した: /aws/bedrock-agentcore/runtimes/handson003_agent_b-SY9woP4vYY-DEFAULT
  ```
- 結果（Terraform、07:02:13）: `Destroy complete! Resources: 7 destroyed.`
- 削除のあとに、一覧を取り直した結果:
  ```text
  ワークロード ID プロバイダー（アカウント単位）: []
  Runtime（名前が handson003 で始まるもの）: []
  AgentCore Identity のワークロード ID（handson003）: []
  ロググループ（/aws/bedrock-agentcore/runtimes/handson003）: []
  ECR リポジトリ（hands-on-003）: []
  S3 バケット（hands-on-003）: []
  IAM ロール（hands-on-003）: []
  ```
- PC の Docker のイメージと、ECR のログインの情報も削除した。
- 補足: 今回は 17 を確かめるために、テンプレートとプロバイダーを Runtime より先に削除した。README の片付けは、Runtime を先に削除する順にしている。

## 19. 費用を見積もる（請求の画面では確かめていない）

- 計算:
  - Runtime: 呼び出しは A と B で合計 6 回。1 回のセッションを 60 秒、1 vCPU、1 GB と多めに置くと、360 秒 ×（$0.1276 + $0.0169）÷ 3,600 = 約 $0.015。
  - ECR: 94 MB を約 20 分。$0.10/GB・月から、約 $0.000004。
  - S3、CloudWatch Logs、CloudTrail のイベント履歴: オブジェクト 1 つと数 KB のログ。$0.001 未満。
- 見積もりの合計: $0.02 未満。
- 残り: 実際のセッションの時間と、スナップショットの作成の課金は確かめていない。請求の画面は確かめていない。

## 20. 自動レビューの指摘を 2 件直す（試験で再現 → 修正）

- 指摘 1: `common.py` の `aws_session()` は、環境変数 `AWS_REGION` だけを設定した場合に、その値を使わない。
  - 確かめたこと: boto3 1.45.8 は、リージョンを `AWS_DEFAULT_REGION` とプロファイルの設定ファイルから読み、`AWS_REGION` を読まない。一時的な設定ファイルを使い、AWS を呼ばずに `boto3.Session().region_name` を確かめた。
    ```text
    AWS_REGION=us-west-2 だけを設定した場合
      プロファイルにリージョンがない          None
      プロファイルのリージョンが ap-northeast-1   ap-northeast-1
    ```
    README の手順は `export AWS_REGION=us-west-2` だけを行う。プロファイルに別のリージョンがあると、Terraform は `us-west-2` に、スクリプトは別のリージョンにリソースを作ることになる。今回の実行では、Runtime の ARN のリージョンは `us-west-2` で（10）、Terraform と同じリージョンに作られていた。
  - 直した内容: リージョンを環境変数から決める処理（`agent_identity/region.py` の `resolve_region`）を足し、`aws_session()` が `boto3.Session(region_name=...)` で明示して渡すようにした。読む順は `AWS_REGION`、`AWS_DEFAULT_REGION` で、Terraform の AWS プロバイダーと同じにした。どちらもなければ、これまでどおり、セッションを作らずに止める。`identity.py`、`runtimes.py`、`invoke.py`、`cloudtrail.py` は、すべて `aws_session()` を通してクライアントを作っていることを確かめた。
  - 直したあと: 上の 2 つの場合のどちらでも、`us-west-2` になった。
- 指摘 2: `agent_identity/report.py` の `mismatches()` は、期待が拒否の行で、読めなかった理由を見ていない。
  - 確かめたこと: 期待が拒否の行に、エラーコードが `ExpiredToken`、`EndpointConnectionError`、`NoCredentialsError` の結果を入れると、不一致は 0 件で、`invoke.py` は「すべて期待どおり。」と表示して終了コード 0 で終わった。バケットポリシーが拒否したことを確かめられていない場合も、成功になる。
  - 直した内容: 期待が拒否の行は、エラーコードが `AccessDenied` の場合だけを期待どおりとした。ほかのエラーは、表の結果の列に「エラー」と表示し、エラーの名前を入れた不一致として返す。
    ```text
    agent_b / ID 付き: 期待は 拒否（AccessDenied）、結果は エラー（ExpiredToken）
    ```
  - 13 の結果への影響: 13 で拒否になった 3 行は、エラーコードがすべて `AccessDenied` だった。結果は変わらない。
- 試験: 失敗する試験を先に書き、失敗することを確かめてから直した。直す前は 11 件が失敗し、`region` の試験は import の時点でエラーになった。直したあとは 83 件が成功した（カバレッジ 99%）。`invoke.py` は、AWS を呼ぶ部分を差し替えて `main()` を実行し、表示と終了コードを確かめている。AWS は呼んでいない。

## 21. 自動レビューの指摘をさらに 2 件直す（試験で再現 → 修正）

- 指摘 1: `terraform output` が失敗すると、Terraform のエラー文が表示されない。
  - 確かめたこと: `agent_identity/settings.py` の `load()` は、標準エラーを取り込んだうえで、失敗を例外（`CalledProcessError`）にしていた。取り込んだ標準エラーは表示されず、Python の traceback だけが出る。`terraform init` をしていない状態で起きる。
  - 直した内容: 失敗したときは、終了コードと Terraform の標準エラーを入れた `ValueError` にした。呼び出し元の `load_settings()` が、その文面を表示して終了する。出力が空のとき（apply の前）の案内は変えていない。
  - 直したあと: 初期化していないディレクトリを指して実行すると、traceback は出ず、次の表示のあと終了コード 1 で終わった。
    ```text
    terraform output が失敗しました（終了コード 1）。
    Error: Required plugins are not installed
    ...
      terraform init
    ```
- 指摘 2: `runtime_a_name` と `runtime_b_name` に、同じ名前を渡せる。
  - 確かめたこと: 同じ名前にすると、`runtimes.py` は 2 つ目の作成を省き、`invoke.py` は応答と期待を名前で上書きする。2 つの Runtime を比べる確認にならない。既定値では起きない。
  - 直した内容: `infra/variables.tf` の `runtime_b_name` に validation を 1 つ足し、`runtime_a_name` と同じ名前のときはエラーにした。形式の validation は残している。
  - 直したあと: AWS に接続しない方法（`terraform test` と `mock_provider`。確認のための一時的なファイルで、リポジトリには入れていない）で、既定値が通り、同じ名前がエラーになることを確かめた。`terraform validate` は成功した。
    ```text
    Error: Invalid value for variable

    runtime_b_name は、runtime_a_name と違う名前にしてください。
    ```
- 試験: 失敗する試験を先に書き、失敗することを確かめてから直した。直す前は Python の試験 2 件と、`terraform test` の 1 件が失敗した。直したあとは、Python の試験 85 件が成功し（カバレッジ 99%）、`terraform test` は 2 件とも成功した。AWS は呼んでいない。

## 22. README の「必要な権限」を、コードと突き合わせて直す

- 突き合わせたもの: README の手順で実行するコマンドと、4 つのスクリプト（`identity.py`、`runtimes.py`、`invoke.py`、`cloudtrail.py`）が呼ぶ操作、`infra/main.tf` のリソース。AWS には接続していない。
- 一覧になかったもの:
  - `iam:GetWorkloadIdentityProviderDeletionStatus`。`identity.py delete` が、プロバイダーの削除の完了を待つときに呼ぶ。
  - コンテナイメージを ECR に push する 7 つのアクション。`docker login` と `docker buildx build --push` が使う。
  - `iam:CreateServiceLinkedRole`。サービスにリンクされたロール `AWSServiceRoleForBedrockAgentCoreRuntimeIdentity` がアカウントにないときに、Runtime の作成で AgentCore が作る。今回の実行では、ロールはすでにあった。
  - Terraform の行は「作成と削除」だけだった。apply のたびの読み取りと、作成の途中で失敗したリソースの作り直しがあるため、「作成・読み取り・更新・削除」に直し、対象（バケットの設定、オブジェクト、イメージ、ロールのインラインポリシー）を書いた。
- アクション名は、公式のドキュメント（IAM の API リファレンス、ECR のユーザーガイド、AgentCore の開発者ガイド）で確かめた。コードは変えていない。

## 23. 証跡を足して作り直す途中で、Runtime の作成が失敗する（1 回目は CREATE_FAILED → Dockerfile を直して成功）

- ねらい: S3 の読み取り（`GetObject`）を証跡で記録するために、リソースを作り直す。手順は README の 1〜4 のまま。
- 実行した内容: `terraform apply`、イメージの push、`identity.py create`、`runtimes.py create`。
- 結果（1 回目、03:26:24〜03:28:18）: A も B も、作成の途中で失敗した。
  ```text
  Runtime handson003_agent_a: CREATING
  Runtime handson003_agent_a: CREATE_FAILED
  Runtime handson003_agent_a の作成に失敗した: The runtime process exited unexpectedly.
  ```
- 調べたこと: Runtime のロググループに、次の 1 行が出ていた。
  ```text
  python: can't open file '/app/main.py': [Errno 13] Permission denied
  ```
  PC の上の `agent/main.py` と `agent/s3_check.py` の権限は `-rw-------`（600）だった。Git が記録している権限は 644 で、作業ツリーのファイルだけが 600 になっていた。
- 再現（AWS を使わない）: push したイメージを PC で起動し、コンテナの中の利用者（`agent`）でファイルを読んだ。
  ```text
  -rw------- 1 root root 2338 ... /app/s3_check.py
  PermissionError: [Errno 13] Permission denied: '/app/main.py'
  ```
- わかったこと: Dockerfile の `COPY` は、PC の上のファイルの権限をそのまま写し、所有者を root にする。そのあと `USER agent` に切り替えるため、600 のファイルは読めない。前回の実行（08）では起きなかった。そのときの PC の上の権限は、確かめていない。
- 直した内容: `agent/Dockerfile` の `COPY main.py s3_check.py ./` を `COPY --chmod=644 main.py s3_check.py ./` にした。PC の上の権限に関係なく、同じイメージになる。
- 直したあと: 同じ確認で、ファイルは `-rw-r--r--` になり、`agent` の利用者で読めた。
- やり直し: 失敗した Runtime 2 つとロググループを `runtimes.py delete --yes` で削除した（03:29:03〜03:32:25）。リポジトリはタグの上書きを禁止しているため、ECR のイメージ `v1` を削除してから、同じタグで push し直した。2 回目の `runtimes.py create`（03:32:33〜03:35:59）で、A も B も READY になった。
- かかった時間: 失敗から作り直しの完了まで、約 8 分。

## 24. 証跡、証跡用のバケット、ロググループ、CloudTrail 用のロールを Terraform に足す（試験 → 作成、1 回で成功）

- ねらい: エージェントが読むバケットの、オブジェクトの読み取りだけを記録する証跡を作り、CloudWatch Logs に送る。
- 決めたこと（`infra/trail.tf`）:
  - 証跡は単一リージョン。advanced event selectors を 1 つだけ書き、`eventCategory = Data`、`resources.type = AWS::S3::Object`、`readOnly = true`、`resources.ARN` がこのバケットで始まるもの、に絞った。管理イベントのセレクターは書かない。
  - ロググループの保持は 1 日。
  - 証跡用のバケットは、公開アクセスをすべて止め、`force_destroy = true` にした。バケットポリシーの 2 つの文と、CloudTrail 用のロールの信頼ポリシーは、`aws:SourceArn` をこの証跡の ARN に絞った。証跡を作る前にポリシーを書く必要があるため、ARN は名前から組み立てた。
  - ロールの権限は、このロググループのログストリーム（`<アカウント ID>_CloudTrail_<リージョン>*`）への `logs:CreateLogStream` と `logs:PutLogEvents` だけ。
  - ポリシーの形は、CloudTrail ユーザーガイドの [Amazon S3 bucket policy for CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/create-s3-bucket-policy-for-cloudtrail.html) と [Role policy document for CloudTrail to use CloudWatch Logs for monitoring](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-required-policy-for-cloudwatch-logs.html) に合わせた。
- 試験: `infra/tests/trail.tftest.hcl` を先に書いた。プロバイダーを差し替える（`mock_provider`）ため、AWS には接続しない。リソースを書く前は、参照先がないエラーで失敗した（1 件失敗、4 件は実行されず）。書いたあとは 5 件とも成功した。途中で、試験の側の誤りを 2 回直した（差し替えの値にロールの ARN の形が要ること、セレクターの照合の型）。
- 実行した内容: `terraform -chdir=infra apply -var restrict_to_agent_a=false`（03:25:36〜03:25:52）。
- 結果: `Apply complete! Resources: 13 added, 0 changed, 0 destroyed.` 証跡の作成は 8 秒で終わった。`get-trail-status` は `IsLogging: true` で、配信のエラーはなかった。
- 予想と違った点: ロールとポリシーを作った直後に証跡を作るため、ロールが使えるようになる前に証跡の作成が失敗することを想定していた。失敗しなかった。

## 25. CloudWatch Logs Insights で、S3 の読み取りを調べる（イベントの中身を確認 → セッション名で見分ける）

呼び出しは 2 回行った。バケットポリシーなし（03:36:09〜03:36:18）と、バケットポリシーあり（03:36:29〜03:36:38）。どちらも `invoke.py` の表は期待どおりだった。

### 試行 1: 届いたイベントの中身を読む（`onBehalfOf` がない）

- ねらい: 証跡が送った `GetObject` のイベントの `userIdentity` に、識別子が入っているかを確かめる。
- 実行した内容: `aws logs filter-log-events` で、ロググループの 13 件をすべて読んだ。
- 結果: `GetObject` は 8 件あった。呼び出し 1 回につき 2 件（ID 付きと ID なし）で、2 回 × Runtime 2 つ分になる。8 件とも、`userIdentity` に `onBehalfOf` がなかった。残りの 5 件は、Terraform の apply などが行ったバケットとオブジェクトの読み取り（`HeadBucket`、`HeadObject`、`GetObjectTagging`）だった。
- A の成功（ID 付き）の `userIdentity`:
  ```json
  {
    "type": "AssumedRole",
    "principalId": "AROAEXAMPLEROLEID:AgentCore-MicroVM-e2bcfca3-DEFAULT",
    "arn": "arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-e2bcfca3-DEFAULT",
    "accountId": "123456789012",
    "accessKeyId": "ASIA…N3SA",
    "sessionContext": {
      "sessionIssuer": {
        "type": "Role",
        "principalId": "AROAEXAMPLEROLEID",
        "arn": "arn:aws:iam::123456789012:role/hands-on-003-agent-execution",
        "accountId": "123456789012",
        "userName": "hands-on-003-agent-execution"
      },
      "attributes": {
        "creationDate": "2026-12-28T03:36:34Z",
        "mfaAuthenticated": "false"
      }
    }
  }
  ```
- B の拒否（ID 付き）のイベント（抜粋）:
  ```json
  {
    "eventTime": "2026-12-28T03:36:38Z",
    "eventName": "GetObject",
    "errorCode": "AccessDenied",
    "errorMessage": "User: arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-1eb7c3ad-DEFAULT is not authorized to perform: s3:GetObject on resource: \"arn:aws:s3:::hands-on-003-agent-identity-<乱数>/report.txt\" with an explicit deny in a resource-based policy",
    "userIdentity": {
      "type": "AssumedRole",
      "principalId": "AROAEXAMPLEROLEID:AgentCore-MicroVM-1eb7c3ad-DEFAULT",
      "arn": "arn:aws:sts::123456789012:assumed-role/hands-on-003-agent-execution/AgentCore-MicroVM-1eb7c3ad-DEFAULT",
      "accountId": "123456789012",
      "accessKeyId": "ASIA…LDYT",
      "sessionContext": {
        "sessionIssuer": {
          "type": "Role",
          "principalId": "AROAEXAMPLEROLEID",
          "arn": "arn:aws:iam::123456789012:role/hands-on-003-agent-execution",
          "accountId": "123456789012",
          "userName": "hands-on-003-agent-execution"
        },
        "attributes": {
          "creationDate": "2026-12-28T03:36:38Z",
          "mfaAuthenticated": "false"
        }
      }
    }
  }
  ```
- わかったこと:
  - 拒否された読み取りも記録される。`errorCode` は `AccessDenied` で、`errorMessage` は `invoke.py --json` に出た文面と同じだった。
  - バケットポリシーは識別子で許可と拒否を分けているが、そのイベントには識別子が入っていない。
  - `ispresent(userIdentity.onBehalfOf.subject)` で絞る検索も、0 件だった（走査 13 件）。この検索は、識別子の値を使わない。

### 試行 2: A と B のイベントで、値が違う項目を一覧にする

- ねらい: `onBehalfOf` のほかに、エージェントを見分けられる項目があるかを調べる。
- 実行した内容: A の成功と B の拒否のイベントを、項目ごとに比べた。バケットポリシーなしのときの A と B（どちらも成功）も比べた。
- 結果:
  - `userIdentity` の項目は、`type`、`principalId`、`arn`、`accountId`、`accessKeyId`、`sessionContext.sessionIssuer`（`type`、`principalId`、`arn`、`accountId`、`userName`）、`sessionContext.attributes`（`creationDate`、`mfaAuthenticated`）だけだった。
  - `userIdentity` の中で値が違ったのは、`arn` と `principalId`（どちらもセッション名を含む）、`accessKeyId`、`sessionContext.attributes.creationDate`。
  - `sessionContext.sessionIssuer` は、A も B も同じ実行ロールだった。ロールでは見分けられない。
  - `userIdentity` の外で値が違ったのは、`eventTime`、`eventID`、`requestID`、`sharedEventID`、`sourceIPAddress`、`additionalEventData` の時刻や転送量など、要求ごとに変わる項目だった。`userAgent` は、`m/` のあとの 3 つの記号の順だけが違った。成功と拒否の比較では、`errorCode`、`errorMessage`、`additionalEventData.httpStatusCode` なども違った。
  - Runtime の名前、Runtime ID、識別子が入っている項目はなかった。
- わかったこと: `GetObject` のイベントだけでは、A と B を見分けられない。手がかりになるのは、セッション名、アクセスキー ID、`creationDate` で、どれも別のイベントと照らす必要がある。

### 試行 3: セッション名ごとに一覧にして、AssumeRole のイベントと照らす（成功）

- ねらい: 1 回の検索で A と B の `GetObject` を並べ、セッション名から識別子を引く。
- 実行した内容:
  ```text
  fields eventTime, coalesce(errorCode, "-") as error
  | filter eventName = "GetObject"
  | parse userIdentity.arn "assumed-role/*/*" as roleName, sessionName
  | display eventTime, sessionName, eventName, error
  | sort eventTime asc
  ```
- 結果（走査 13 件、一致 8 件）:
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
- イベント履歴の側（`cloudtrail.py --calls` の出力の一部）:
  ```text
  ID の付いた AssumeRole（userIdentity.onBehalfOf.subject）:
    2026-12-28T03:36:14Z  AgentCore-MicroVM-3eef136b-DEFAULT  ASIA…5KQB
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-tNn0LkBMQG
    2026-12-28T03:36:17Z  AgentCore-MicroVM-ac25a959-DEFAULT  ASIA…DIP5
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-8IKgu9BIqa
    2026-12-28T03:36:34Z  AgentCore-MicroVM-e2bcfca3-DEFAULT  ASIA…MH64
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-tNn0LkBMQG
    2026-12-28T03:36:38Z  AgentCore-MicroVM-1eb7c3ad-DEFAULT  ASIA…ZPYU
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-8IKgu9BIqa
  ```
- わかったこと:
  - セッション名を照らすと、5 行目（成功）は A、8 行目（拒否）は B とわかる。
  - Logs Insights の検索と、イベント履歴の検索の 2 段になる。証跡は管理イベントを記録していないため、AssumeRole のイベントはロググループにない。
  - ID なしの認証情報の `GetObject` は、A も B もセッション名が `snapstart-build-DEFAULT` だった。ID 付きの呼び出しとは区別できるが、どちらの Runtime かは、この項目では区別できない。

### 試行 4: アクセスキー ID でも識別子を引けるかを確かめる

- ねらい: 公式は、`onBehalfOf` のないイベントについて、アクセスキー ID を AssumeRole のイベントと照らす方法を示している。今回の `GetObject` で確かめる。
- 実行した内容: `GetObject` の 8 件のアクセスキー ID を、イベント履歴の AssumeRole（`responseElements.credentials.accessKeyId`）と、STS の `GetCallerIdentity`（`userIdentity.accessKeyId`）のイベントと照らした。
- 結果:
  - AssumeRole のイベントと一致したものは、8 件とも 0 件だった。16 の試行 4 と同じ結果になる。
  - `GetCallerIdentity` のイベントとは、8 件とも一致した。ID 付きの 4 件は、一致した `GetCallerIdentity` のイベントに `onBehalfOf` があり、識別子は A と B で正しく分かれていた（例: A の成功は末尾 `N3SA` で、`…/handson003_agent_a-tNn0LkBMQG`）。
- わかったこと: エージェントが、同じ認証情報で `onBehalfOf` の付く呼び出し（今回は STS の `GetCallerIdentity`）もしている場合は、アクセスキー ID でも識別子を引ける。このハンズオンのエージェントは、呼び出し元の ARN を表示するために `GetCallerIdentity` を呼んでいる。呼んでいないエージェントでは、この方法は使えない。

### 公式ドキュメントで調べたこと

- IAM ユーザーガイドの [Logging and monitoring agent and workload identity](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html): 「Calls to other AWS services」の行に、識別子が `userIdentity.onBehalfOf` に入ること、入っていない場合はアクセスキー ID を AssumeRole のイベントと照らすことが書かれている。データイベントについては、証跡を CloudWatch Logs に送って Logs Insights で検索する、という注記がある。どのサービスのイベントに `onBehalfOf` が入らないかは、書かれていない。
- CloudTrail ユーザーガイドの [CloudTrail userIdentity element](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-event-reference-user-identity.html): 同じく、`onBehalfOf` がないイベントはアクセスキー ID で照らす、と書かれている。「対応するサービスへの要求にだけ付く」という文は、別の機能（trusted identity propagation）のセッションについての説明だった。
- AgentCore の開発者ガイドの [Find the agent's identity in CloudTrail](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-agent-workload-identity.html): 後続の呼び出しのイベントは「show the execution role's session, not the identity」と書かれている。S3 の `GetObject` は、この説明のとおりだった。
- S3 ユーザーガイドの CloudTrail のページ（[Logging Amazon S3 API calls using AWS CloudTrail](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cloudtrail-logging.html) と、その下の 2 ページ）: `onBehalfOf` についての記述は見つからなかった。
- まとめ: S3 のデータイベントに `onBehalfOf` が付かない、という記述は確認できなかった。付かない理由も確認できていない。確かめたのは、今回の `GetObject` の 8 件に付いていなかったことだけである。

### 呼び出しから検索に出るまでの時間

- `GetObject` の 8 件について、イベントの時刻（`eventTime`）と、ロググループに入った時刻（`ingestionTime`）の差を計算した。292〜317 秒だった。
- ロググループに入った時刻は、8 件とも 03:41:26〜03:41:31 だった。

### 記録に残したもの

- セッション名ごとの検索文と結果、A の成功と B の拒否のイベントの JSON。アクセスキー ID は末尾 4 文字だけにし、ロールの ID は置き換えた。`GetObject` のイベントには `sessionToken` は含まれていなかった。

## 26. 片付けと、残りの確認（成功）

- 実行した内容: README の片付けの手順どおり。削除の前に、`runtimes.py delete` と `identity.py delete`（`--yes` なし）、`terraform state list` で対象を確かめた。
  ```bash
  .venv/bin/python runtimes.py delete --yes
  .venv/bin/python identity.py delete --yes
  terraform -chdir=infra destroy
  ```
- 結果（Runtime、03:51:23〜03:54:45）:
  ```text
  ロググループを削除した: /aws/bedrock-agentcore/runtimes/handson003_agent_a-tNn0LkBMQG-DEFAULT
  ロググループを削除した: /aws/bedrock-agentcore/runtimes/handson003_agent_b-8IKgu9BIqa-DEFAULT
  ```
- 結果（プロバイダー）: `削除の状態: SUCCEEDED`
- 結果（Terraform、03:55:04）: `Destroy complete! Resources: 14 destroyed.` 証跡用のバケットは、配信されたログファイルごと削除された。
- 削除のあとに、一覧を取り直した結果:
  ```text
  Runtime: []
  プロバイダー: []
  証跡: []
  S3 バケット: []
  ロググループ（証跡）: []
  ロググループ（Runtime）: []
  IAM ロール: []
  ECR: []
  Terraform の state: 0 件
  ```
- PC の Docker のイメージと、ECR のログインの情報も削除した。

## 27. 証跡を足した分の費用を見積もる（請求の画面では確かめていない）

- 計算:
  - Runtime: 呼び出しは A と B で合計 4 回。19 と同じ置き方（1 回 60 秒、1 vCPU、1 GB）で、約 $0.01。作成に失敗した Runtime の分は、確かめていない。
  - CloudTrail の証跡: 記録したデータイベントは 13 件。料金はイベントの件数で決まる（[AWS CloudTrail の料金](https://aws.amazon.com/cloudtrail/pricing/)）。
  - CloudWatch Logs: 取り込んだ量は約 33 KB。Logs Insights の検索は、1 回につき約 33 KB を走査した。
  - S3（証跡用のバケット）: 一覧を見た時点で、ログファイル 3 つ、合計約 7 KB。
- 見積もりの合計: $0.05 未満。
- 残り: 請求の画面は確かめていない。

## 28. 同じ構成をもう一度作り、公式の検索文を A と B の識別子で実行する（1 回目は走査 0 件 → 証跡を作り直して成功、一致は 0 件）

- ねらい: IAM ユーザーガイドの [Logging and monitoring agent and workload identity](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html) の検索文を、README の手順 8 に書いたとおりに実行し、A と B の `GetObject` が出るかを確かめる。
- 作り直し: README の手順 1〜4 のまま。`terraform apply`（04:11:32、13 added）、イメージの push、`identity.py create`、`runtimes.py create`（04:12:05〜04:15:31）。A も B も 1 回で READY になった。Runtime ID は、A が `handson003_agent_a-hZXBka6qIF`、B が `handson003_agent_b-FnMNBD7Atj`。
- 呼び出し: バケットポリシーなし（04:15:38）と、バケットポリシーあり（04:15:59）。`invoke.py` の表は、どちらも期待どおりだった。

### 試行 1: 検索文に入れる識別子を、環境変数で組み立てて確かめる（成功）

- ねらい: 検索文に入れる識別子が、AssumeRole のイベントに記録された値と同じであることを、検索の前に確かめる。
- 実行した内容: 手順 8 のとおり、アカウント ID は `aws sts get-caller-identity`、Runtime の名前は Terraform の出力、Runtime ID は `list-agent-runtimes` から読み、`SUBJECT` を組み立てた。発行元（`ISSUER`）は Terraform の出力から読んだ。この 2 つを、イベント履歴の AssumeRole のイベントの `userIdentity.onBehalfOf` と、文字列で比べた。
- 結果: A も B も、`subject` と `issuer` の両方が完全に一致するイベントがあった（検索の時点で、A が 6 件、B が 6 件。ID の付いた AssumeRole は全部で 12 件）。
- わかったこと: スクリプトの出力（`runtimes.py show`、`cloudtrail.py`）は、表示するときにアカウント ID を置き換えている。写して検索に使うと、識別子が実際の値と一致しない。README の手順 8 は、値を写さずに組み立てる形にした。

### 試行 2: 公式の検索文を実行する（走査 0 件。イベントがロググループに届いていなかった）

- 実行した内容: 手順 8 の公式の検索文を、A と B の識別子で実行した（04:23:16。呼び出しの約 7 分後）。
- 結果: どちらも、走査した件数が 0 件だった。条件に一致しないのではなく、ロググループにイベントがない。
  ```text
  {"status": "Complete", "matched": 0.0, "scanned": 0.0, "results": []}
  ```
- 調べたこと:
  - `aws cloudtrail get-trail-status` の `LatestCloudWatchLogsDeliveryError` が、`CannotAssumeRole` だった。S3 のバケットへの配信は成功していた。
  - 証跡のロールの ARN、ロググループの ARN、CloudTrail 用のロールの信頼ポリシーと権限は、24 で作ったときと同じ定義（`infra/trail.tf`）で、作られた値にも違いはなかった。
  - イベント履歴には、証跡の作成のときに CloudTrail がこのロールを引き受けたイベント（セッション名 `CloudTrail`、04:11:44 と 04:11:47）があり、成功していた。24 のときにあった、配信のためのイベント（セッション名 `CLOUDWATCH_LOGS_DELIVERY_SESSION`）は、今回はなかった。
  - もう一度呼び出して（04:30:26）、次の配信を待った。同じエラーのままで、ロググループは 0 件だった。
- 考えた原因: 確認できなかった。24 では、同じ定義で 1 回で配信された。AWS の公式ドキュメントを検索したが、証跡を作った直後に `CannotAssumeRole` になる場合の説明は、見つけられなかった。
- 次に試すこと: ロールとポリシーはそのままにして、証跡だけを作り直す。

### 試行 3: 証跡だけを作り直す（成功。配信された）

- 実行した内容: `terraform -chdir=infra apply -replace=aws_cloudtrail.data_read`（04:36:42、1 added、1 destroyed）。そのあと、バケットポリシーありの状態で呼び出した（04:37:14）。
- 結果: 04:42:34〜04:42:39 に、ロググループにイベントが届いた。`LatestCloudWatchLogsDeliveryError` は空になった。
- 配信が失敗していたあいだの呼び出し（04:15:38、04:15:59、04:30:26）の `GetObject` は、あとからもロググループに届かなかった。
- 続けて、手順 5 と 6 をもう一度行った。バケットポリシーなし（04:47:22）、バケットポリシーあり（04:47:46）。どちらも表は期待どおりで、04:52:27〜04:52:48 にロググループに届いた。
- わかったこと: 検索の結果が 0 件のときは、走査した件数（`recordsScanned`）も見る。走査が 0 件なら、条件ではなく配信を調べる。`get-trail-status` の `LatestCloudWatchLogsDeliveryError` と `LatestCloudWatchLogsDeliveryTime` で、配信の状態がわかる。

### 試行 4: 公式の検索文を、A と B の識別子で実行する（どちらも一致 0 件）

- 実行した内容（04:55:24 と 04:55:32。値は A のもの。B は識別子だけを差し替えた）:
  ```text
  fields eventTime, awsRegion, eventSource, eventName, errorCode
  | filter userIdentity.onBehalfOf.subject = "spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-hZXBka6qIF"
      and userIdentity.onBehalfOf.issuer = "arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity"
  | sort eventTime asc
  ```
- 結果: A の識別子でも B の識別子でも、走査 25 件、一致 0 件だった。
  ```text
  {"status": "Complete", "matched": 0.0, "scanned": 25.0, "results": []}
  ```
- ロググループの 25 件の内訳は、`GetObject` が 12 件、`HeadBucket` が 7 件、`HeadObject` が 3 件、`GetObjectTagging` が 3 件。`GetObject` は、呼び出し 3 回 × Runtime 2 つ × 2 件（ID 付きと ID なし）になる。
- `GetObject` の 12 件すべてに、`userIdentity.onBehalfOf` がなかった。`ispresent(userIdentity.onBehalfOf.subject)` で絞る検索も、走査 25 件、一致 0 件だった。25 の試行 1 と同じ結果になる。
- 届いた直後の検索は、走査した件数が、ロググループの件数より少なかった。04:44:01 は 8 件のうち 4 件、04:54:21 は 25 件のうち 8 件、04:54:32 は 11 件だった。約 1 分後の検索で、25 件になった。どの回も、`status` は `Complete`、一致は 0 件だった。
- わかったこと: 正しい識別子で実行しても、公式の検索文は、S3 の `GetObject` のイベントに一致しない。検索文は `onBehalfOf` の項目で絞るが、今回の `GetObject` のイベントには、その項目がない。

### 試行 5: セッション名ごとの一覧と、AssumeRole のイベントを取り直す（成功）

- 実行した内容: 25 の試行 3 と同じ検索文と、`cloudtrail.py --calls`。
- 結果（一致 12 件）:
  ```text
  2026-12-28T04:37:21Z  snapstart-build-DEFAULT               GetObject  AccessDenied
  2026-12-28T04:37:21Z  AgentCore-MicroVM-b870baf6-DEFAULT    GetObject  -
  2026-12-28T04:37:27Z  snapstart-build-DEFAULT               GetObject  AccessDenied
  2026-12-28T04:37:27Z  AgentCore-MicroVM-34f64feb-DEFAULT    GetObject  AccessDenied
  2026-12-28T04:47:29Z  snapstart-build-DEFAULT               GetObject  -
  2026-12-28T04:47:29Z  AgentCore-MicroVM-d142a747-DEFAULT    GetObject  -
  2026-12-28T04:47:34Z  AgentCore-MicroVM-2a17a83a-DEFAULT    GetObject  -
  2026-12-28T04:47:34Z  snapstart-build-DEFAULT               GetObject  -
  2026-12-28T04:47:51Z  AgentCore-MicroVM-7e631ab6-DEFAULT    GetObject  -
  2026-12-28T04:47:51Z  snapstart-build-DEFAULT               GetObject  AccessDenied
  2026-12-28T04:47:56Z  snapstart-build-DEFAULT               GetObject  AccessDenied
  2026-12-28T04:47:56Z  AgentCore-MicroVM-0078601a-DEFAULT    GetObject  AccessDenied
  ```
  1〜4 行目は試行 3 の呼び出し（バケットポリシーあり）、5〜8 行目はバケットポリシーなし、9〜12 行目はバケットポリシーありの呼び出し。
- イベント履歴の側（`cloudtrail.py --calls` の出力の一部）:
  ```text
  ID の付いた AssumeRole（userIdentity.onBehalfOf.subject）:
    2026-12-28T04:37:21Z  AgentCore-MicroVM-b870baf6-DEFAULT  ASIA…T22D
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-hZXBka6qIF
    2026-12-28T04:37:27Z  AgentCore-MicroVM-34f64feb-DEFAULT  ASIA…VIQM
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-FnMNBD7Atj
    2026-12-28T04:47:29Z  AgentCore-MicroVM-d142a747-DEFAULT  ASIA…BPDD
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-hZXBka6qIF
    2026-12-28T04:47:34Z  AgentCore-MicroVM-2a17a83a-DEFAULT  ASIA…5ZHK
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-FnMNBD7Atj
    2026-12-28T04:47:51Z  AgentCore-MicroVM-7e631ab6-DEFAULT  ASIA…IIKG
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_a/handson003_agent_a-hZXBka6qIF
    2026-12-28T04:47:56Z  AgentCore-MicroVM-0078601a-DEFAULT  ASIA…MR4K
      spiffe://123456789012.aws.internal/us-west-2/bedrock-agentcore/runtime/handson003_agent_b/handson003_agent_b-FnMNBD7Atj
  ```
- 25 と同じ確認を、今回のイベントでも行った。結果は同じだった。
  - A の成功（`7e631ab6`）と B の拒否（`0078601a`）で、`userIdentity` の中で値が違ったのは、`arn`、`principalId`、`accessKeyId`、`sessionContext.attributes.creationDate`。`sessionContext.sessionIssuer.arn` は、12 件とも同じ実行ロールだった。
  - `GetObject` の 12 件のアクセスキー ID は、AssumeRole のイベントの値とは 1 件も一致せず、同じセッションの STS の `GetCallerIdentity` のイベントとは 12 件とも一致した。ID 付きの 6 件は、一致した `GetCallerIdentity` のイベントの `onBehalfOf` が、A と B で正しく分かれていた。
  - イベントの時刻からロググループに入るまでは、277〜316 秒だった。

### 片付け

- 実行した内容: README の片付けの手順どおり。削除の前に、`runtimes.py delete` と `identity.py delete`（`--yes` なし）、`terraform state list` で対象を確かめた。
- 結果: Runtime の削除は 04:57:16〜05:00:38。プロバイダーは `削除の状態: SUCCEEDED`。Terraform は 05:00:57 に `Destroy complete! Resources: 14 destroyed.` 証跡用のバケットは、配信されたログファイル 20 個ごと削除された。
- 削除のあとに、一覧を取り直した結果:
  ```text
  Runtime: []
  プロバイダー: []
  証跡: []
  S3 バケット: []
  ロググループ（証跡）: []
  ロググループ（Runtime）: []
  IAM ロール: []
  ECR: []
  Terraform の state: 0 件
  ```
- PC の Docker のイメージと、ECR のログインの情報も削除した。
- リソースがあった時間は、約 50 分。

## 29. 作り直した分の費用を見積もる（請求の画面では確かめていない）

- 計算:
  - Runtime: 呼び出しは A と B で合計 12 回。19 と同じ置き方（1 回 60 秒、1 vCPU、1 GB）で、約 $0.03。
  - CloudTrail の証跡: ロググループに届いたデータイベントは 25 件。配信が失敗していたあいだのイベントの件数は、確かめていない。
  - CloudWatch Logs: 取り込んだ量は約 63 KB。Logs Insights の検索は、1 回につき最大で約 63 KB を走査した。
  - S3（証跡用のバケット）: 削除の前に一覧を見た時点で、ログファイル 20 個、合計約 31 KB。
- 見積もりの合計: $0.05 未満。19 と 27 を合わせると、$0.10 未満。
- 残り: 請求の画面は確かめていない。
