# 004 AgentCore の時系列ポリシーで、操作の履歴に基づいて許可と拒否を決める

Policy in Amazon Bedrock AgentCore の時系列ポリシー（temporal policies）を使い、「承認したあとでなければ支払えない」「1 回の承認で支払いは 1 回」という規則を、AgentCore Gateway のツールの呼び出しで確かめるハンズオンです。題材は架空の保険金の支払いで、公式の「[Temporal policy examples](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html)」の例に沿っています。

- 対象: Amazon Bedrock AgentCore（Gateway、Policy、Identity）、AWS Lambda
- 確かめた日: 2026-12-26（Terraform 1.17.3、AWS プロバイダー 6.75.0、AWS Cloud Control プロバイダー 1.112.0、boto3 1.45.8）
- 作業の記録: [log.md](log.md)

## 構成

![AgentCore Gateway がツールの呼び出しごとにポリシーエンジンで判定する構成。承認済みの請求への支払いは許可されて Lambda が実行され、承認のない支払いと、同じ承認での 2 回目の支払いは拒否されて Lambda は実行されない](docs/architecture.svg)

- 時系列ポリシーは、要求 1 件の内容ではなく、同じセッションで前に起きた操作の履歴から、許可と拒否を決めるポリシーです。Cedar と互換のあるポリシー言語 Dogwood で書きます。
- 履歴は、呼び出し元がヘッダー `x-amzn-bedrock-agentcore-policy-session-id` で渡すセッション ID ごとに分かれます。
- Gateway のツールは 2 つです。`approve_claim`（請求の承認）と `disburse_payment`（保険金の支払い）で、どちらも入力を確かめて返すだけの Lambda の関数が処理します。
- モデルとエージェントは使いません。実行する PC から、SigV4 で署名した MCP の `tools/call` を直接送ります。

## 目的

- 承認の前の支払いが拒否され、同じ請求を承認したあとの支払いが許可されることを確かめる。
- 承認した請求と別の請求への支払い、同じ承認での 2 回目の支払いが拒否されることを確かめる。
- セッション ID を変えると履歴が引き継がれないこと、ヘッダーがない要求がエラーになることを確かめる。
- 要求 1 件だけを見る Cedar のポリシーで書ける範囲と、時系列ポリシーで書ける範囲の違いを確かめる。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: 時系列ポリシーは、対応しているリージョンでだけ使えます（[対応リージョンの一覧](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal.html#policy-temporal-regions)）。このハンズオンでは、この中からオレゴン（`us-west-2`）を選びました。
- 実行環境: Terraform 1.17、Python 3.15、uv
- 必要な権限（IAM のアクション）:
  - Gateway、ターゲット、ポリシーエンジン、ポリシーの作成と削除（`bedrock-agentcore:CreateGateway`、`CreateGatewayTarget`、`CreatePolicyEngine`、`CreatePolicy` など）
  - `bedrock-agentcore:InvokeGateway`（ツールの呼び出しと、ポリシーの作成時の検証の両方で使われる）
  - `bedrock-agentcore:ManageResourceScopedPolicy`（特定の Gateway を対象にしたポリシーの作成）
  - Lambda の関数、IAM ロール、CloudWatch Logs のロググループの作成と削除、`iam:PassRole`
  - 一覧は、公式の「[AgentCore Gateway and Policy in AgentCore IAM Permissions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html)」を参照

### 作られるリソース

`infra/` の Terraform が、次の 13 個を作ります。

- AgentCore Gateway 1（受信の認証は `AWS_IAM`）、ターゲット 1（`InsuranceAPI`）
- ポリシーエンジン 1、ポリシー 4（下の表）
- Lambda の関数 1（Python 3.15、ARM64）、ロググループ 1（保持 1 日）
- IAM ロール 2（Gateway 用、Lambda 用）と、それぞれのインラインポリシー

ほかに、Gateway の作成で、AgentCore Identity のワークロード ID が 1 つ、Gateway と同じ名前で自動で作られます。Gateway を削除すると、一緒に削除されます。

### ポリシーの組み方

| ポリシー | 種類 | 内容 |
| --- | --- | --- |
| `permit_approve_claim` | Cedar | 承認のツールを許可する |
| `permit_disburse_approved_claim` | 時系列 | 同じ請求の承認が 1 時間以内に完了している場合だけ、支払いを許可する |
| `forbid_disburse_after_payout` | 時系列 | 支払いが完了したあと、承認し直す（`approved` が `true` の応答が返る）まで、同じ請求への次の支払いを拒否する |
| `forbid_disburse_over_limit` | Cedar | 1 回の支払いが上限（1,000 USD）を超える要求を拒否する |

「請求の一致」と「1 回限り」は、1 つの permit にまとめず、permit と forbid に分けました。Gateway の拒否の応答は、forbid が当てはまった場合にそのポリシーの ID を含み、permit が 1 つも当てはまらなかった場合は `denied by default` になります。分けておくと、拒否の理由を応答の文面で見分けられます。

`infra/policies/permit_disburse_approved_claim.dw.tftpl` の内容は次のとおりです（Gateway の ARN と時間は、Terraform が埋め込みます）。

```text
permit (
  principal,
  action == AgentCore::Action::"InsuranceAPI___disburse_payment",
  resource == AgentCore::Gateway::"<Gateway の ARN>"
)
when temporal {
  formerly within 1h AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId,
    output.approved: true
  }
};
```

- `formerly within 1h` は、「1 時間以内に、条件に合うイベントが 1 回以上あった」という意味です。
- `::response` は、許可されて完了したツールのイベントです。拒否された要求は `error` として記録されるため、`response` の条件には当たりません。
- `eventResource: resource` は、すべての条件に必須です。書かないと、ポリシーの作成が失敗します。
- `output.claimId` のように出力を参照するには、ターゲットのツールに出力スキーマを宣言する必要があります。

## 手順

### 1. 準備

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/004-agentcore-temporal-policy/ で実行する。Python 3.15 の環境と boto3 を入れる。
uv sync
```

### 2. 1 回限りの forbid を除いて、リソースを作る

最初は、`forbid_disburse_after_payout` を作らずに適用します。permit だけの状態での動作を先に見て、あとで forbid の効果を切り分けるためです。

```bash
terraform -chdir=infra init
# 12 個のリソースが作られる。今回は約 1 分かかった。
terraform -chdir=infra apply -var enable_one_time_forbid=false

# 呼び出し先の URL を、環境変数に入れる。
export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
```

### 3. forbid がない状態で実行する

```bash
# --one-time-forbid off は、2 回目の支払いの見込みを「許可」に変える指定。
uv run python run_scenarios.py --one-time-forbid off
```

シナリオ 4 の「同じ承認で 2 回目の支払い」が `ALLOW` になります。

### 4. 1 回限りの forbid を足す

```bash
# 時系列ポリシーを 1 つ追加する。
terraform -chdir=infra apply
```

時系列ポリシーを追加または変更すると、そのポリシーエンジンで使っていたセッションは無効になります。変更の前のセッション ID で呼ぶと、エラーが返ります（「結果」の「ポリシーを追加したあとの、前のセッション ID」）。

### 5. すべてのシナリオを実行する

```bash
uv run python run_scenarios.py
# 応答の本文をそのまま表示する場合
uv run python run_scenarios.py --verbose
```

シナリオごとに新しいセッション ID（UUID）を作り、ツールを順に呼びます。前の呼び出しの応答を受け取ってから、次を送ります。

### 6. 承認の有効期限を確かめる（任意）

```bash
# 承認が有効な時間を 10 秒に変える（時系列ポリシー 2 つが更新される）。
terraform -chdir=infra apply -var approval_window=10s
# 承認のあと 13 秒待ってから支払う。
uv run python run_scenarios.py --only 9 --window-seconds 10
```

### テスト

AWS を呼ばない処理（Lambda のツール、要求の組み立て、応答の分類、結果の照合、費用の計算）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
python3.15 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## 結果

`us-west-2` で実行した結果です。出力の全体は [log.md](log.md) にあります。

| 番号 | 手順 | 結果 |
| --- | --- | --- |
| 1 | 承認の前に支払う | 拒否（当てはまる permit なし） |
| 2 | 同じ請求を承認してから支払う | 許可 |
| 3 | 請求 `C-1001` を承認して、`C-2002` に支払う | 拒否（当てはまる permit なし） |
| 4 | 同じ承認で 2 回目の支払い | forbid なし: 許可。forbid あり: 拒否（`forbid_disburse_after_payout`）。承認し直すと許可 |
| 5 | 別のセッション ID で支払う | 拒否（当てはまる permit なし）。元のセッション ID では許可 |
| 5 | ヘッダーなしで支払う | エラー（`sessionId is required when temporal policies are enabled`） |
| 5 | 英数字とハイフン以外を含むセッション ID で支払う | エラー（HTTP 400） |
| 6 | 承認のあと、上限を超える金額で支払う | 拒否（`forbid_disburse_over_limit`）。上限以下の金額では許可 |
| 7 | `approved=false` で承認のツールを呼んでから支払う | 拒否（当てはまる permit なし） |
| 8 | 2 つの請求を承認して、それぞれに支払う | どちらも許可。片方への 2 回目の支払いは拒否（`forbid_disburse_after_payout`） |
| 9 | 承認の有効期限（10 秒）のあとに支払う | 拒否（当てはまる permit なし）。承認し直すと許可 |
| 10 | 承認して支払ったあと、`approved=false` で承認のツールを呼んでから、もう一度支払う | 拒否（`forbid_disburse_after_payout`）。forbid の条件を直す前は許可（下の「実行して分かったこと」） |

forbid がない状態（手順 3）。2 回目の支払いが許可されています。

![1 回限りの forbid を作る前の実行結果。承認の前の支払いと別の請求への支払いは拒否され、同じ承認での 2 回目の支払いは許可された](images/01-without-one-time-forbid.png)

forbid を足したあと（手順 5）。2 回目の支払いが、`forbid_disburse_after_payout` で拒否されています。

![1 回限りの forbid を作ったあとの実行結果。同じ承認での 2 回目の支払いが forbid で拒否され、承認し直したあとの支払いは許可された](images/02-with-one-time-forbid.png)

セッション ID を変えた場合と、上限を超える金額の場合（手順 5）。

![セッション ID を変えた支払いは拒否、ヘッダーなしはエラーになり、上限を超える金額は Cedar の forbid で拒否された実行結果](images/03-session-and-limit.png)

拒否とエラーの応答の本文（手順 5 の `--verbose`）。

![Gateway の応答の本文。既定の拒否は denied by default、forbid による拒否はポリシーの ID、ヘッダーなしは sessionId is required と返っている](images/04-gateway-responses.png)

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

| 規則 | Cedar（要求 1 件だけを見る） | 時系列ポリシー |
| --- | --- | --- |
| 1 回の支払いは 1,000 USD まで | 書ける（`context.input.amountCents > 100000` を forbid。シナリオ 6） | 書ける |
| 承認のあとでなければ支払えない | 書けない（前の操作を参照できない） | 書ける（`formerly within`。シナリオ 1、2） |
| 承認した請求と同じ請求にだけ支払える | 書けない | 書ける（前の操作の出力と、今回の入力の照合。シナリオ 3） |
| 1 回の承認で支払いは 1 回 | 書けない | 書ける（`since within`。シナリオ 4、8、10） |
| 承認から一定の時間が過ぎたら支払えない | 書けない | 書ける（`within` の時間。シナリオ 9） |

2 種類のポリシーは、同じポリシーエンジンに置いて組み合わせられます。シナリオ 6 では、時系列の permit が当てはまる要求を、Cedar の forbid が拒否しました。拒否された要求は `response` として記録されないため、その直後の上限以下の支払いは許可されました。

### 実行して分かったこと

- 時系列ポリシーは、AWS Cloud Control プロバイダーの `awscc_bedrockagentcore_policy`（`definition.policy.statement`）で作成できた。AWS プロバイダーの `aws_bedrockagentcore_policy` は、`definition` に `cedar` だけを受け付ける。
- 条件のない permit（`permit_approve_claim`）は、既定の検証（`FAIL_ON_ANY_FINDINGS`）で `Overly Permissive` と指摘され、作成に失敗した。このポリシーだけ `IGNORE_ALL_FINDINGS` にした（log.md の 05）。
- 支払いの permit がない状態で支払いの forbid を作ると、`Overly Restrictive` と指摘され、作成に失敗した。permit のあとに作る順にした（log.md の 05）。
- 1 回限りの forbid は、最初の書き方では、却下の応答で解除された。承認して支払ったあとに `approved=false` で承認のツールを呼ぶと、2 回目の支払いが許可された。forbid の「承認し直し」の条件が請求の ID だけを見ていて、却下の応答も承認し直しに数えていたためで、条件に `output.approved: true` を足すと拒否に変わった。プルリクエストのレビューで指摘を受け、同じ構成を作り直して再現した（log.md の 17）。
- 拒否された要求とエラーになった要求では、Lambda が実行されなかった。log.md の 13 の実行では、25 件の要求のうち許可は 16 件で、Lambda のログの実行回数も 16 回だった。
- 呼び出しの間に待ち時間を入れなくても、前の応答を受け取ってから次を送れば、承認は履歴に反映されていた（7 件の呼び出しを 3 回。log.md の 09）。
- 判定の件数は、CloudWatch のメトリクス（名前空間 `AWS/Bedrock-AgentCore`）で、ポリシーごとに読めた。時系列の判定にかかった時間（`TemporalLatency`）は、平均で約 30 ミリ秒だった（log.md の 13）。

### 公式の説明と違った点

- セッションの無効化: 公式は、時系列ポリシーの追加や変更のあとに前のセッションを使うと「HTTP 409 `ConflictException`」で失敗すると説明している。MCP の `tools/call` では、HTTP 200 と JSON-RPC のエラー（`-32005`）が返った。
- ヘッダーがない要求: 公式は「validation error」で失敗すると説明している。実際の応答は、HTTP 200 と JSON-RPC のエラー（`-32006`）だった。
- 公式の例は、前提になる操作に条件のない permit を組み合わせている。この permit は、既定の検証では作成に失敗した。

### 確かめていないこと

- 別の呼び出し元（IAM のプリンシパル）が同じセッション ID を使った場合に、履歴が分かれること
- `count`、`sum` を使う回数や合計の上限、`LOG_ONLY` モード
- 「請求の一致」と「1 回限り」を 1 つの permit にまとめる書き方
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

- 実績の計算値: 約 0.005 USD。Gateway の呼び出し 174 回（0.00087 USD）と、認可の判定 168 回（0.0042 USD）の合計です（log.md の 14、19）。
- Lambda の実行は約 116 回、ログは数十 KB です。単価は確かめていません。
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
- 今回の実行での削除の結果は、log.md の 15 にあります。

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
