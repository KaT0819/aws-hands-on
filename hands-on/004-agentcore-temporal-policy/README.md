# 004 AgentCore の時系列ポリシーで、操作の履歴に基づいて許可と拒否を決める

保険会社が、保険金の請求の承認と支払いを AI エージェントに任せる場面を考えます。
任せるにあたって、次の 3 つは必ず守らせたいとします。

1. 1,000 USD を超える請求は、エージェントに処理させない（人が対応する）
2. 承認していない請求には、支払わせない
3. 1 回の承認で、二重に支払わせない

この 3 つを、Policy in Amazon Bedrock AgentCore のポリシーで書き、AgentCore Gateway のツールの呼び出しで確かめるハンズオンです。決まり 2 と 3 は、前に行った操作の履歴を見ないと判定できないため、時系列ポリシー（temporal policies）を使います。題材は、公式の「[Temporal policy examples](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html)」の保険金の例に沿っています。

- 対象: Amazon Bedrock AgentCore（Gateway、Policy、Identity）、AWS Lambda
- 確かめた日: 2026-12-28（Terraform 1.17.3、AWS プロバイダー 6.75.0、AWS Cloud Control プロバイダー 1.112.0、boto3 1.45.8）。セッションの無効化と、作成に失敗するポリシーの例は 2026-12-26
- 作業の記録: [log.md](log.md)

## 構成

![保険金の承認と支払いのツールを持つ AgentCore Gateway が、呼び出しごとにポリシーエンジンで判定する構成。3 つの決まりを 4 つのポリシーが受け持ち、許可された要求だけが Lambda を実行する。呼び出し元は、場面では AI エージェント、今回の検証では実行する PC のスクリプト](docs/architecture.svg)

- Gateway のツールは 2 つです。`approve_claim`（請求の承認）と `disburse_payment`（保険金の支払い）で、どちらも入力を確かめて返すだけの Lambda の関数が処理します。
- Gateway は、ツールの呼び出しごとに、ポリシーエンジンに許可と拒否の判定を求めます。拒否された呼び出しでは、Lambda は実行されません。
- 時系列ポリシーは、要求 1 件の内容ではなく、同じセッションで前に起きた操作の履歴から、許可と拒否を決めるポリシーです。Cedar と互換のあるポリシー言語 Dogwood で書きます。
- 履歴は、呼び出し元がヘッダー `x-amzn-bedrock-agentcore-policy-session-id` で渡すセッション ID ごとに分かれます。
- 場面での呼び出し元は AI エージェントですが、今回の検証では、モデルとエージェントを使いません。実行する PC から、SigV4 で署名した MCP の `tools/call` を直接送ります。ポリシーの判定は Gateway の側で行われるため、呼び出し元がエージェントでもスクリプトでも、同じ要求には同じ判定が返ります。

## 目的

- 3 つの決まりを 4 つのポリシーで書き、決まりごとに、守られる要求と拒否される要求を確かめる。
- 決まり 3 のポリシーがない状態では二重の支払いが許可されることを先に確かめ、ポリシーを足して拒否に変わることを確かめる。
- 要求 1 件だけを見る Cedar のポリシーで書ける決まりと、時系列ポリシーが必要な決まりの違いを確かめる。

## 3 つの決まりと、ポリシーの対応

| 決まり | ポリシー | 種類 | 内容 |
| --- | --- | --- | --- |
| 1. 1,000 USD を超える請求は、エージェントに処理させない | `permit_approve_claim` | Cedar | 承認額が 1,000 USD 以下のときだけ、承認を許可する |
| 1.（同上） | `forbid_disburse_over_limit` | Cedar | 1,000 USD を超える金額の支払いを拒否する |
| 2. 承認していない請求には、支払わせない | `permit_disburse_approved_claim` | 時系列 | その請求の最後の承認のツールの結果が承認（`approved` が `true`）で、承認額が支払い額と同じ場合だけ、支払いを許可する。承認は 1 時間で無効になる |
| 3. 1 回の承認で、二重に支払わせない | `forbid_disburse_after_payout` | 時系列 | 支払いが完了したあと、承認し直す（`approved` が `true` の応答が返る）まで、同じ請求への次の支払いを拒否する |

ポリシーエンジンは、当てはまる permit が 1 つもない要求を拒否します。forbid が 1 つでも当てはまった要求は、permit が当てはまっていても拒否します。Gateway の拒否の応答は、forbid が当てはまった場合にそのポリシーの ID を含み、permit が 1 つも当てはまらなかった場合は `denied by default` になります。決まり 2 と 3 を permit と forbid に分けているため、どちらの決まりで拒否されたかを、応答の文面で見分けられます。

上限の 1,000 USD は、`infra/variables.tf` の `claim_limit_cents`（既定は 100000 セント）で決めます。`permit_approve_claim` と `forbid_disburse_over_limit` が、同じ値を使います。

### 決まり 1 のポリシー

`infra/policies/permit_approve_claim.cedar.tftpl` の内容は次のとおりです（Gateway の ARN と上限は、Terraform が埋め込みます）。

```text
permit (
  principal,
  action == AgentCore::Action::"InsuranceAPI___approve_claim",
  resource == AgentCore::Gateway::"<Gateway の ARN>"
)
when {
  context.input.approvedAmountCents <= 100000
};
```

- 承認額が上限を超える要求には、当てはまる permit がないため、承認のツールは実行されません。
- 拒否された承認は、履歴に `response` として記録されません。そのため、同じ請求への支払いも、決まり 2 のポリシーで拒否されます。
- `forbid_disburse_over_limit` は、承認済みの請求であっても、1 回の支払いが上限を超える要求を拒否します（`context.input.amountCents > 100000`）。決まり 2 の permit が支払い額を承認額と同じに限るため、上限を超える支払いは permit にも当てはまりません。この forbid は、決まり 2 の permit を書き間違えたときにも上限を守るための、2 つ目の守りになります。

### 決まり 2 のポリシー

`infra/policies/permit_disburse_approved_claim.dw.tftpl` の内容は次のとおりです。

```text
permit (
  principal,
  action == AgentCore::Action::"InsuranceAPI___disburse_payment",
  resource == AgentCore::Gateway::"<Gateway の ARN>"
)
when temporal {
  !AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId
  }
  since within 1h AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId,
    output.approved: true,
    output.approvedAmountCents: context.input.amountCents
  }
};
```

- `!A since within 1h B` は、「1 時間以内に B が起き、そのあと A が 1 度も起きていない」という意味です。
- B（`since` の右側）は、「同じ請求が、今回の支払い額と同じ額で承認された」です。
- A（`!` の付いた左側）は、「同じ請求の承認のツールが完了した」です。結果が承認でも却下でも数えます。
- 合わせると、「その請求の最後の承認のツールの結果が承認で、承認額が支払い額と同じ」ときだけ当てはまります。承認のあとに却下された請求と、別の額で承認し直された請求の前の額は、B のあとに A が起きているため当てはまりません。
- B にあたる承認そのものは、A には数えられませんでした（手順 4 で、承認の直後の支払いが許可された）。
- `::response` は、許可されて完了したツールのイベントです。拒否された要求は `error` として記録されるため、`response` の条件には当たりません。
- `eventResource: resource` は、すべての条件に必須です。書かないと、ポリシーの作成が失敗します。
- `output.claimId` のように出力を参照するには、ターゲットのツールに出力スキーマを宣言する必要があります。

### 決まり 3 のポリシー

`infra/policies/forbid_disburse_after_payout.dw.tftpl` の内容は次のとおりです。

```text
forbid (
  principal,
  action == AgentCore::Action::"InsuranceAPI___disburse_payment",
  resource == AgentCore::Gateway::"<Gateway の ARN>"
)
when temporal {
  !AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId,
    output.approved: true
  }
  since within 1h AgentCore::Action::"InsuranceAPI___disburse_payment"::response{
    eventResource: resource,
    input.claimId: context.input.claimId
  }
};
```

- 決まり 2 と同じ `!A since within 1h B` の形です。ここでは、「同じ請求への支払いが完了し、そのあと同じ請求が承認し直されていない」ときに当てはまります。
- 承認し直しの条件に `output.approved: true` を入れています。入れないと、支払いのあとの却下（`approved` が `false`）の応答も承認し直しに数えられ、この forbid が当てはまらなくなります（手順 5 の「forbid の条件を直す前」）。

### 承認する側と支払う側で、IAM ロールを分ける場合

時系列ポリシーの履歴は、セッション ID と呼び出し元の ID の組で分かれます。そのため、承認する側と支払う側で IAM ロールを分けると、承認の履歴を支払いの判定に使えません（公式の「[Policy sessions and identity propagation](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-session-based-temporal.html)」の「Principal binding」）。このハンズオンでは、承認も支払いも同じ呼び出し元から行っています。ロールを分けた場合の動作は、実行では確かめていません。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: 時系列ポリシーは、対応しているリージョンでだけ使えます（[対応リージョンの一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal.html#policy-temporal-regions)）。このハンズオンでは、この中からオレゴン（`us-west-2`）を選びました。
- 実行環境: Terraform 1.17、Python 3.15、uv
- 必要な権限（IAM のアクション）: Terraform が作るリソースには、作成と削除だけでなく、読み取りと更新の権限も必要です。Terraform は `apply` のたびにリソースの現在の状態を読み取り、手順 5 ではポリシーを追加し、手順 7 では作成済みのポリシーを更新します。作成の途中で失敗したリソースは、次の `apply` で削除して作り直します（[Terraform の説明](https://developer.hashicorp.com/terraform/cli/state/taint)）。
  - Gateway、ターゲット、ポリシーエンジン、ポリシーの作成・読み取り・更新・削除（`bedrock-agentcore:` の `CreateGateway`、`GetGateway`、`UpdateGateway`、`DeleteGateway`、`CreateGatewayTarget`、`GetGatewayTarget`、`UpdateGatewayTarget`、`DeleteGatewayTarget`、`CreatePolicyEngine`、`GetPolicyEngine`、`UpdatePolicyEngine`、`DeletePolicyEngine`、`CreatePolicy`、`GetPolicy`、`UpdatePolicy`、`DeletePolicy`）
  - `bedrock-agentcore:InvokeGateway`（ツールの呼び出しと、ポリシーの作成時と更新時の検証の両方で使われる）
  - `bedrock-agentcore:ManageResourceScopedPolicy`（特定の Gateway を対象にしたポリシーの作成と更新）
  - AWS Cloud Control API の操作（`cloudformation:CreateResource`、`GetResource`、`UpdateResource`、`DeleteResource`、`GetResourceRequestStatus`）。時系列ポリシーは AWS Cloud Control プロバイダーで作るため、上の `bedrock-agentcore:` のポリシーの権限に加えて必要
  - Lambda の関数の作成・読み取り・更新・削除（`lambda:CreateFunction`、`GetFunction`、`GetFunctionCodeSigningConfig`、`ListVersionsByFunction`、`UpdateFunctionCode`、`UpdateFunctionConfiguration`、`DeleteFunction`）
  - IAM ロールとインラインポリシーの作成・読み取り・更新・削除（`iam:CreateRole`、`GetRole`、`UpdateAssumeRolePolicy`、`DeleteRole`、`PutRolePolicy`、`GetRolePolicy`、`DeleteRolePolicy`、`ListRolePolicies`、`ListAttachedRolePolicies`、`ListInstanceProfilesForRole`）と、`iam:PassRole`（Lambda 用と Gateway 用のロールを、それぞれのサービスに渡す）
  - CloudWatch Logs のロググループの作成・読み取り・更新・削除（`logs:CreateLogGroup`、`DescribeLogGroups`、`PutRetentionPolicy`、`DeleteLogGroup`）
  - タグを付ける操作と読む操作（`bedrock-agentcore:TagResource`、`ListTagsForResource`、`lambda:TagResource`、`ListTags`、`iam:TagRole`、`logs:TagResource`、`ListTagsForResource`）。`infra/versions.tf` の `default_tags` で、Gateway、ポリシーエンジン、Lambda の関数、IAM ロール、ロググループに `Project` のタグを付けている
  - 片付けの確認で使う一覧の操作（`bedrock-agentcore:ListGateways`、`ListPolicyEngines`、`ListWorkloadIdentities`、`logs:DescribeLogGroups`）
  - AgentCore の権限の一覧は、公式の「[AgentCore Gateway and Policy in AgentCore IAM Permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html)」を参照。アクション名は、公式の [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/reference_policies_actions-resources-contextkeys.html) で確かめた。Terraform のプロバイダーが実際に呼ぶ操作を、1 つずつ権限を外して確かめてはいない

### 作られるリソース

`infra/` の Terraform が、次の 13 個を作ります。

- AgentCore Gateway 1（受信の認証は `AWS_IAM`）、ターゲット 1（`InsuranceAPI`）
- ポリシーエンジン 1、ポリシー 4（上の「3 つの決まりと、ポリシーの対応」の表）
- Lambda の関数 1（Python 3.15、ARM64）、ロググループ 1（保持 1 日）
- IAM ロール 2（Gateway 用、Lambda 用）と、それぞれのインラインポリシー

ほかに、Gateway の作成で、AgentCore Identity のワークロード ID が 1 つ、Gateway と同じ名前で自動で作られます。Gateway を削除すると、一緒に削除されます。

## 手順と結果

### 1. 準備

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/004-agentcore-temporal-policy/ で実行する。Python 3.15 の環境と boto3 を入れる。
uv sync
```

### 2. リソースを作る（決まり 3 の forbid を除く）

最初は、決まり 3 の `forbid_disburse_after_payout` を作らずに適用します。決まり 1 と 2 のポリシーだけでは二重の支払いを防げないことを先に見て、あとで forbid の効果を切り分けるためです。

```bash
terraform -chdir=infra init
# 12 個のリソースが作られる。今回は約 2 分かかった。
terraform -chdir=infra apply -var enable_one_time_forbid=false

# 呼び出し先の URL を、環境変数に入れる。
export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
```

ポリシーは、作成のときに検証されます。既定の検証（`FAIL_ON_ANY_FINDINGS`）では、指摘が 1 件でもあると作成に失敗します。このハンズオンの 4 つのポリシーは、どれも既定の検証のまま作成できます。

### 3. 決まり 1 を確かめる: 1,000 USD を超える請求は、エージェントに処理させない

```bash
uv run python run_scenarios.py --rule 1
```

`run_scenarios.py` は、シナリオごとに新しいセッション ID（UUID）を作り、ツールを順に呼びます。前の呼び出しの応答を受け取ってから、次を送ります。

| 番号 | 手順 | 結果 |
| --- | --- | --- |
| 1-1 | 1,000 USD ちょうどの請求を承認して、同じ金額を支払う | 承認も支払いも許可 |
| 1-2 | 1,000.01 USD の請求を承認する | 拒否（当てはまる permit なし） |
| 1-2 | その請求に、500 USD を支払う | 拒否（当てはまる permit なし。承認が履歴にないため） |
| 1-3 | 500 USD の請求を承認して、1,000.01 USD を支払う | 拒否（`forbid_disburse_over_limit`）。500 USD の支払いは許可 |

![決まり 1 の実行結果。上限ちょうどの請求は承認と支払いが許可され、上限を超える請求は承認が拒否され、その請求への支払いも拒否された。承認済みの請求への上限を超える支払いは forbid で拒否された](images/01-rule-1.png)

1-2 の 2 つ目の拒否は、金額の上限によるものではありません。上限を超える承認が拒否されて履歴に残らなかったため、決まり 2 の permit が当てはまらなかった結果です。

### 4. 決まり 2 を確かめる: 承認していない請求には、支払わせない

```bash
uv run python run_scenarios.py --rule 2
```

| 番号 | 手順 | 結果 |
| --- | --- | --- |
| 2-1 | 承認の前に支払う | 拒否（当てはまる permit なし） |
| 2-2 | 同じ請求を承認してから支払う | 許可 |
| 2-3 | 請求 `C-1001` を承認して、`C-2002` に支払う | 拒否（当てはまる permit なし） |
| 2-4 | `approved=false` で承認のツールを呼んでから支払う | 拒否（当てはまる permit なし） |
| 2-5 | 別のセッション ID で支払う | 拒否（当てはまる permit なし）。元のセッション ID では許可 |
| 2-5 | ヘッダーなしで支払う | エラー（`sessionId is required when temporal policies are enabled`） |
| 2-5 | 英数字とハイフン以外を含むセッション ID で支払う | エラー（HTTP 400） |
| 2-6 | 承認したあとに、`approved=false` で承認のツールを呼んでから支払う | 拒否（当てはまる permit なし） |
| 2-7 | 500 USD で承認した請求に、900 USD を支払う | 拒否（当てはまる permit なし）。500 USD の支払いは許可 |
| 2-8 | 500 USD で承認したあと 900 USD で承認し直して、500 USD を支払う | 拒否（当てはまる permit なし）。900 USD の支払いは許可 |

![決まり 2 の実行結果。承認の前の支払い、別の請求への支払い、却下された請求への支払い、別のセッションでの支払い、承認のあとに却下された請求への支払い、承認した額と違う額の支払いは拒否され、承認した請求への承認した額の支払いは許可された。ヘッダーなしと形式に合わないセッション ID はエラーになった](images/02-rule-2.png)

2-4 では、承認のツールの呼び出しそのものは許可されます（金額が上限以下のため）。返った出力の `approved` が `false` のため、支払いの permit の条件に当たりません。

permit の条件を足す前: 最初は、「同じ請求の承認が 1 時間以内に 1 回以上あった」ことだけを見る条件（`formerly within 1h`）で書いていました。この版では、2-6、2-7、2-8 の拒否を見込む支払いが、3 件とも許可されました（22 件のうち 3 件が見込みと違う結果。log.md の 29）。上の条件に変えると、22 件すべてが見込みどおりになりました（log.md の 30）。

### 5. 決まり 3 を確かめる: 1 回の承認で、二重に支払わせない

まず、forbid がない状態で実行します。

```bash
# --one-time-forbid off は、2 回目の支払いの見込みを「許可」に変える指定。
uv run python run_scenarios.py --rule 3 --one-time-forbid off
```

3-1 と 3-2 では、同じ承認での 2 回目の支払いが許可されます。決まり 2 の permit は、最後の承認の結果と額を見るだけで、その承認で支払いが済んでいるかどうかを見ないためです。3-3 の 2 回目の支払いは、あいだに却下を挟んでいるため、決まり 2 の permit に当てはまらずに拒否されます。

![決まり 3 の forbid を作る前の実行結果。同じ承認での 2 回目の支払いが許可された。却下を挟んだあとの 2 回目の支払いは、当てはまる permit がなく拒否された](images/03-rule-3-without-forbid.png)

次に、forbid を足して、もう一度実行します。

```bash
# 時系列ポリシーを 1 つ追加する。今回は約 30 秒かかった。
terraform -chdir=infra apply
uv run python run_scenarios.py --rule 3
```

| 番号 | 手順 | forbid なし | forbid あり |
| --- | --- | --- | --- |
| 3-1 | 同じ承認で 2 回目の支払い | 許可 | 拒否（`forbid_disburse_after_payout`）。承認し直すと許可 |
| 3-2 | 2 つの請求を承認して、それぞれに支払う | どちらも許可 | どちらも許可。片方への 2 回目の支払いは拒否（`forbid_disburse_after_payout`） |
| 3-3 | 承認して支払ったあと、`approved=false` で承認のツールを呼んでから、もう一度支払う | 拒否（当てはまる permit なし） | 拒否（`forbid_disburse_after_payout`） |

![決まり 3 の forbid を作ったあとの実行結果。同じ承認での 2 回目の支払いと、却下のあとの 2 回目の支払いが forbid で拒否され、承認し直したあとの支払いは許可された](images/04-rule-3-with-forbid.png)

時系列ポリシーを追加または変更すると、そのポリシーエンジンで使っていたセッションは無効になります。変更の前のセッション ID で呼ぶと、エラーが返ります（下の「拒否とエラーの応答」の最後の行）。

forbid の条件を直す前: 承認し直しの条件に `output.approved: true` を入れていなかった最初の版では、決まり 2 の permit が前の版だったときに、3-3 の 2 回目の支払いが許可されました。却下の応答も承認し直しに数えられ、forbid が当てはまらなくなったためです（log.md の 17、24）。今の permit では、この支払いは決まり 2 でも拒否されます。

### 6. すべての決まりをまとめて確かめる

```bash
uv run python run_scenarios.py
# 応答の本文をそのまま表示する場合
uv run python run_scenarios.py --verbose
```

43 件の呼び出しが、すべて見込みどおりの結果でした（決まり 1 が 7 件、決まり 2 が 22 件、決まり 3 が 14 件）。

拒否とエラーの応答の本文（`--verbose`）。

![Gateway の応答の本文。当てはまる permit がない拒否は denied by default、forbid による拒否はポリシーの ID、ヘッダーなしは sessionId is required と返っている](images/05-gateway-responses.png)

### 7. 承認の有効期限を確かめる（任意）

```bash
# 承認が有効な時間を 10 秒に変える（時系列ポリシー 2 つが更新される）。
terraform -chdir=infra apply -var approval_window=10s
# 承認のあと 13 秒待ってから支払う。
uv run python run_scenarios.py --only 2-9 --window-seconds 10
```

| 番号 | 手順 | 結果 |
| --- | --- | --- |
| 2-9 | 承認の有効期限（10 秒）のあとに支払う | 拒否（当てはまる permit なし）。承認し直すと許可 |

決まり 2 の permit の `within` の時間が、承認の有効期限になります（log.md の 32）。

### テスト

AWS を呼ばない処理（Lambda のツール、要求の組み立て、応答の分類、シナリオの定義、結果の照合、費用の計算）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
python3.15 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## 結果の補足

### 拒否とエラーの応答

MCP の `tools/call` では、拒否とエラーのほとんどが、HTTP 200 と JSON-RPC の `error` で返りました。

| 状況 | HTTP | `error.code` | `error.message` |
| --- | --- | --- | --- |
| 当てはまる permit がない | 200 | -32002 | `Tool Execution Denied: Tool call not allowed due to policy enforcement [No policy applies to the request (denied by default).]` |
| forbid が当てはまった | 200 | -32002 | `Tool Execution Denied: Tool call not allowed due to policy enforcement [Policy evaluation denied due to <ポリシーの ID>]` |
| セッション ID のヘッダーがない | 200 | -32006 | `Tool Execution Denied: Policy Evaluation rejected the request as invalid [sessionId is required when temporal policies are enabled]` |
| セッション ID の形式が合わない | 400 | -32600 | `Invalid request - Malformed JSON-RPC request` |
| ポリシーを追加したあとの、前のセッション ID | 200 | -32005 | `Policies were updated after the session started. Start a new session and retry.` |

### 要求 1 件だけを見る Cedar のポリシーとの違い

| 決まり | Cedar（要求 1 件だけを見る） | 時系列ポリシー |
| --- | --- | --- |
| 1. 1,000 USD を超える請求は処理させない | 書ける（承認額と支払い額を、それぞれの要求の入力で判定する。シナリオ 1-1〜1-3） | 書ける |
| 2. 承認のあとでなければ支払えない | 書けない（前の操作を参照できない） | 書ける（シナリオ 2-1、2-2） |
| 2. 承認した請求と同じ請求にだけ支払える | 書けない | 書ける（前の操作の出力と、今回の入力の照合。シナリオ 2-3） |
| 2. あとから却下された請求には支払えない | 書けない | 書ける（`since within` と否定。シナリオ 2-6） |
| 2. 承認した額と同じ額だけ支払える | 書けない | 書ける（前の操作の出力と、今回の入力の照合。シナリオ 2-7、2-8） |
| 2. 承認から一定の時間が過ぎたら支払えない | 書けない | 書ける（`within` の時間。シナリオ 2-9） |
| 3. 1 回の承認で支払いは 1 回 | 書けない | 書ける（`since within`。シナリオ 3-1〜3-3） |

2 種類のポリシーは、同じポリシーエンジンに置いて組み合わせられます。シナリオ 1-3 の上限を超える支払いは、承認額と違う額のため時系列の permit に当てはまらず、Cedar の forbid にも当てはまります。この場合の拒否の応答は、forbid のポリシーの ID を含みました。拒否された要求は `response` として記録されないため、その直後の、承認額と同じ額の支払いは許可されました。

### 実行して分かったこと

- 金額の条件を付けた `permit_approve_claim` は、既定の検証（`FAIL_ON_ANY_FINDINGS`）のまま作成できた（log.md の 22）。条件のない permit は、同じ検証で `Overly Permissive` と指摘され、作成に失敗していた（log.md の 05）。
- 支払いの permit がない状態で支払いの forbid を作ると、`Overly Restrictive` と指摘され、作成に失敗した。permit のあとに作る順にした（log.md の 05）。
- 上限を超える承認が拒否されると、その請求への支払いも、金額にかかわらず拒否された。拒否された承認が履歴に残らないためで、決まり 1 の permit と決まり 2 の permit の組み合わせで決まる（シナリオ 1-2）。
- 決まり 2 の permit は、「承認が 1 回以上あった」ことだけを見る最初の書き方では、承認のあとに却下された請求への支払いと、承認した額と違う額の支払いを許可した。最後の承認の結果と額を見る条件に変えると、どちらも拒否に変わった（log.md の 29、30）。
- `!A since within B` の B にあたるイベントは、A には数えられなかった。A と B に同じツールの `response` を書いても、B の直後の要求は条件に当てはまった（log.md の 30）。
- 決まり 3 の forbid は、最初の書き方では、却下の応答で解除された。条件に `output.approved: true` を足すと拒否に変わった（log.md の 17、24）。
- 拒否された要求とエラーになった要求では、Lambda が実行されなかった。手順 6 の実行では、43 件の要求のうち許可は 28 件で、同じ時間帯の Lambda のログの実行回数も 28 回だった（log.md の 31）。
- 時系列ポリシーは、AWS Cloud Control プロバイダーの `awscc_bedrockagentcore_policy`（`definition.policy.statement`）で作成できた。AWS プロバイダーの `aws_bedrockagentcore_policy` は、`definition` に `cedar` だけを受け付ける。
- 呼び出しの間に待ち時間を入れなくても、前の応答を受け取ってから次を送れば、承認は履歴に反映されていた（7 件の呼び出しを 3 回。log.md の 09）。
- 判定の件数は、CloudWatch のメトリクス（名前空間 `AWS/Bedrock-AgentCore`）で、ポリシーごとに読めた。時系列の判定にかかった時間（`TemporalLatency`）は、平均で約 30 ミリ秒だった（log.md の 13）。

### 公式の説明と違った点

- セッションの無効化: 公式は、時系列ポリシーの追加や変更のあとに前のセッションを使うと「HTTP 409 `ConflictException`」で失敗すると説明している。MCP の `tools/call` では、HTTP 200 と JSON-RPC のエラー（`-32005`）が返った。
- ヘッダーがない要求: 公式は「validation error」で失敗すると説明している。実際の応答は、HTTP 200 と JSON-RPC のエラー（`-32006`）だった。
- 公式の例は、前提になる操作に条件のない permit を組み合わせている。この permit は、既定の検証では作成に失敗した。

### 確かめていないこと

- 別の呼び出し元（IAM のプリンシパル）が同じセッション ID を使った場合に、履歴が分かれること。承認する側と支払う側で IAM ロールを分けた場合の動作
- AI エージェントからの呼び出し（今回は、実行する PC から直接呼んでいる）
- `count`、`sum` を使う回数や合計の上限、`LOG_ONLY` モード
- 同じ請求への支払いを、前の応答を待たずに同時に送った場合の判定（決まり 3 の forbid は、完了した支払いの履歴を見る）。実際の支払いでは、ツールの側でも二重の支払いを防ぐ必要がある
- 決まり 2 と 3 を 1 つの permit にまとめる書き方
- セッションが、最後の操作から 24 時間で失効すること
- 同じアカウントに、`name_prefix` を変えた 2 つ目の構成を作れること（ポリシーの名前は `name_prefix` を含まない）
- 請求の画面での費用

## 費用

料金は [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/) で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| Gateway | API の呼び出し 1,000 回あたり 0.005 USD |
| Policy | 認可の判定 1 回あたり 0.000025 USD。ポリシーエンジンごとに、時系列ポリシー 100 個までは追加の料金なし |
| Identity | Gateway を通して使う場合は、追加の料金なし |
| Lambda、CloudWatch Logs | 各サービスの料金に従う |

- 実績の計算値: 約 0.01 USD。Gateway の呼び出し 420 回（0.0021 USD）と、認可の判定 408 回（0.0102 USD）の合計です（log.md の 14、19、26、33）。
- 手順 3〜6 を 1 回ずつ実行した場合の計算値は、約 0.003 USD です（呼び出し 100 回、認可の判定 98 回）。
- Lambda の実行は約 300 回、ログは数十 KB です。単価は確かめていません。
- 作ったリソースに、時間で課金されるものはありません。

## 片付け

**次の操作は、このハンズオンのリソースを削除します。取り消せません。**

```bash
# 削除の対象を確かめる。
terraform -chdir=infra state list
# 13 個のリソースを削除する。今回は約 1 分かかった。
terraform -chdir=infra destroy

# 残りがないことを確かめる。どれも空で返る。
aws bedrock-agentcore-control list-gateways --query 'items[?contains(name,`handson004`)].name'
aws bedrock-agentcore-control list-policy-engines --query 'policyEngines[?contains(name,`handson004`)].name'
aws bedrock-agentcore-control list-workload-identities --query 'workloadIdentities[?contains(name,`handson004`)].name'
aws logs describe-log-groups --query 'logGroups[?contains(logGroupName,`handson004`)].logGroupName'
```

- ロググループは Terraform で作っているため、`destroy` で削除されます。
- 今回の実行での削除の結果は、log.md の 33 にあります。

## 参考資料

- [Temporal policies](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal.html)
- [Authoring temporal policies](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal-authoring.html)
- [Temporal policy examples](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html)
- [Resource configuration for examples](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-reference.html)
- [Policy sessions and identity propagation](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-session-based-temporal.html)
- [AgentCore Gateway and Policy in AgentCore IAM Permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html)
- [Validation and analysis overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-validation-overview.html)
- [Dogwood language guide](https://dogwood-policy.github.io/dogwood/index.html)
- [Amazon Bedrock AgentCore Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)
