# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on AWS_REGION=us-west-2` を済ませた端末で、`hands-on/004-agentcore-temporal-policy/` の中から実行しています。

## 01. 公式ドキュメントと料金を読む（成功）

- 操作: 次の文書を読んだ。
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal.html>
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal-authoring.html>
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-reference.html>
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-session-based-temporal.html>
  - <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html>
  - <https://aws.amazon.com/bedrock/agentcore/pricing/>
- 結果: 構成に反映した点は次のとおり。
  - `us-west-2` は、時系列ポリシーに対応している（「Supported AWS Regions」の表で `US West (Oregon)` が `Yes`）。
  - 履歴はセッションごとに分かれ、セッション ID は呼び出し元がヘッダーで渡す。
    > You generate the session ID and send it on each request in the `x-amzn-bedrock-agentcore-policy-session-id` header, starting with your first request. The Gateway does not generate a session ID on your behalf.
  - Gateway の実行ロールに、`bedrock-agentcore:GetWorkloadAccessToken` が必要になる。
    > The IAM role configured for the Gateway must permit the `bedrock-agentcore:GetWorkloadAccessToken` action. This requirement holds even when you use IAM for your outbound authorization.
  - 前提になる操作（承認）にも permit が必要になる。
    > An action records a `response` event only if a policy permitted it and it completed. A denied action records an `error` event instead.
  - `output.*` を参照するには、ツールの出力スキーマの宣言が必要になる。
    > `output.*` fields exist on a `response` event only when the target declares an output schema for the tool.
  - 料金は、Gateway が「$0.005 per 1,000 invocations」、Policy が「$0.000025 per request」。時系列ポリシーについては「Your first 100 temporal policies per policy engine incur no additional authorization charges」とある。
- Terraform のプロバイダーも確かめた。AWS プロバイダー 6.75.0 の `aws_bedrockagentcore_policy` は、`definition` に `cedar` のブロックだけを持つ。AWS Cloud Control プロバイダー 1.112.0 の `awscc_bedrockagentcore_policy` は、`definition` に `cedar`、`policy_generation`、`policy`（`statement`）を持つ。時系列ポリシーは `awscc` で作り、Cedar のポリシーは `aws` で作ることにした。`awscc` で実際に作成できるかは、05 の適用で確かめた。
- 費用の見込み: 上の単価では、呼び出しが 200 回でも、Gateway が 0.001 USD、Policy が 0.005 USD。時間で課金されるリソースは作らない。

## 02. 作成の前の状態と、自動で作られるリソースを確かめる（成功）

- 操作: `aws bedrock-agentcore-control` の `list-gateways`、`list-policy-engines`、`list-workload-identities` を実行した。
- 結果: `handson004` で始まる名前のリソースは、どれにもなかった。
- 自動で作られるリソースの見込み:

  | リソース | 作るもの | 対応 |
  | --- | --- | --- |
  | AgentCore Identity のワークロード ID | Gateway の作成 | Gateway の削除のあとに、残っていないかを確かめる |
  | Lambda のロググループ | Lambda の最初の実行 | 自動で作らせず、Terraform で先に作る（保持 1 日）。`destroy` で削除される |

- Gateway のログの配信と、トレースは設定しない。このため、Gateway 用のロググループは作られない。

## 03. AWS を呼ばない処理のテストを先に書く（成功）

- 操作: Lambda のツール（`infra/lambda/handler.py`）、要求の組み立て（`temporal_check/mcp.py`）、費用の計算（`temporal_check/cost.py`）のテストを書き、失敗を確かめてから実装した。
- 結果:
  ```text
  E   ImportError: cannot import name 'mcp' from 'temporal_check' (unknown location)
  3 errors in 0.09s
  ```
  実装のあと:
  ```text
  30 passed in 0.02s
  ```
- 応答の分類（`judge.py`）、シナリオ（`scenarios.py`）、結果の照合（`report.py`）のテストは、06 で応答の実物を見てから書いた。

## 04. `terraform validate` が、ツールの定義で失敗する（失敗 → 解決）

- 操作: `terraform -chdir=infra validate`
- 結果:
  ```text
  Error: Invalid Attribute Value

    with aws_bedrockagentcore_gateway_target.insurance,
    on main.tf line 213, in resource "aws_bedrockagentcore_gateway_target" "insurance":
   213:       lambda {

  Attribute target_configuration[0].mcp[0].lambda[0].tool_schema list must
  contain at most 1 elements, got: 2
  ```
- 原因: ツールごとに `tool_schema` のブロックを書いていた。`tool_schema` は 1 つだけ書き、その中に `inline_payload` をツールごとに並べる。
- 出典: <https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/bedrockagentcore_gateway_target>
- 直した内容: 2 つの `inline_payload` を、1 つの `tool_schema` にまとめた。
- 再実行の結果: `Success! The configuration is valid.`

## 05. 1 回目の `terraform apply` で、Cedar のポリシー 2 つが作成に失敗する（失敗 → 解決）

- ねらい: 1 回限りの forbid を除いた構成を作り、permit だけの状態での動きを先に見る。
- 参考にした箇所: 公式の例（<https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>）。前提の操作に条件のない permit を置き、支払いに時系列の permit を置く組み方を、そのまま Terraform にした。
- 操作: `terraform -chdir=infra apply -var enable_one_time_forbid=false`（12 個のリソース。約 1 分 10 秒）
- 結果: Gateway、ターゲット、ポリシーエンジン、Lambda、IAM ロール、時系列の permit（`awscc_bedrockagentcore_policy`）は作成された。Cedar のポリシー 2 つが失敗した。
  ```text
  awscc_bedrockagentcore_policy.permit_disburse_approved_claim: Creation complete after 30s

  Error: creating Bedrock AgentCore Policy

    with aws_bedrockagentcore_policy.permit_approve_claim,
    on main.tf line 319, in resource "aws_bedrockagentcore_policy" "permit_approve_claim":

  ID: permit_approve_claim-mithcfjbjq
  Cause: While waiting, unexpected state 'CREATE_FAILED', wanted target
  'ACTIVE'. last error: Overly Permissive: Policy Engine will allow every
  request for the specified principal (AgentCore::IamEntity), action
  (InsuranceAPI___approve_claim) and resource
  (arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-1rsppxnxy5)
  combination if the policy is added or updated; Overly Permissive: Policy
  Engine will allow every request for the specified principal
  (AgentCore::OAuthUser), action (InsuranceAPI___approve_claim) and resource
  (arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-1rsppxnxy5)
  combination if the policy is added or updated"

  Error: creating Bedrock AgentCore Policy

    with aws_bedrockagentcore_policy.forbid_disburse_over_limit,
    on main.tf line 334, in resource "aws_bedrockagentcore_policy" "forbid_disburse_over_limit":

  ID: forbid_disburse_over_limit-mmbvllpdmw
  Cause: While waiting, unexpected state 'CREATE_FAILED', wanted target
  'ACTIVE'. last error: Overly Restrictive: Policy Engine will deny every
  request for the specified principal (AgentCore::IamEntity), action
  (InsuranceAPI___disburse_payment) and resource
  (arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-1rsppxnxy5)
  combination if the policy is added or updated; Overly Restrictive: Policy
  Engine will deny every request for the specified principal
  (AgentCore::OAuthUser), action (InsuranceAPI___disburse_payment) and
  resource
  (arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-1rsppxnxy5)
  combination if the policy is added or updated"
  ```
- 適用の前の見込み: 作成できるかが分からなかったのは、`awscc` の時系列ポリシーの方だった。実際は、`awscc` の時系列ポリシーは 1 回で作成され、失敗したのは Cedar の 2 つだった。
- 原因: ポリシーの作成では、既定の検証（`FAIL_ON_ANY_FINDINGS`）が、ポリシーエンジンの全体を対象に行われる。
  > **Overly permissive policies** — If created, the policy engine will allow all requests for the specified principal, action, and resource combination
  >
  > **Overly restrictive policies** — If created, the policy engine will deny all requests for the specified principal, action, and resource combination
  - `permit_approve_claim` は条件のない permit のため、承認の要求がすべて許可される。
  - `forbid_disburse_over_limit` は、3 つのポリシーの作成が同時に始まり、支払いの permit がまだない状態で検証された。permit がなければ、支払いの要求はすべて拒否される。
- 出典: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-validation-overview.html>、<https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-create-update-validation.html>
- 直した内容:
  - `permit_approve_claim` に `validation_mode = "IGNORE_ALL_FINDINGS"` を指定した。承認を無条件に許可するのは設計どおりのため、このポリシーだけ、意味の検証を外した。スキーマの検査は、この指定でも行われる。
  - `forbid_disburse_over_limit` に、時系列の permit への `depends_on` を足した。検証の指定は既定のままにした。
- `forbid_disburse_over_limit` の原因は、この時点では「permit がまだなかった可能性」という見立てだった。検証の指定を変えず、作成の順だけを変えて通るかで確かめることにした。
- 再実行の結果（2 回目の適用。53 秒）: 作成に失敗した 2 つが置き換えられ、どちらも `ACTIVE` になった。順を変えただけの forbid が通ったので、見立ては合っていた。
  ```text
  aws_bedrockagentcore_policy.permit_approve_claim: Creation complete after 21s [name=permit_approve_claim]
  aws_bedrockagentcore_policy.forbid_disburse_over_limit: Creation complete after 34s [name=forbid_disburse_over_limit]

  Apply complete! Resources: 2 added, 0 changed, 2 destroyed.
  ```
- こうした方がよい: forbid は、同じ操作の permit のあとに作る。時系列の permit も、検証では permit として数えられた。

## 06. Gateway を呼び、応答の実物を確かめる（成功）

- 操作: SigV4（サービス名 `bedrock-agentcore`）で署名した `tools/list` と `tools/call` を、同じセッション ID で順に送った。
- 結果:
  ```text
  ### 承認の前の支払い（HTTP 200）
  {"jsonrpc":"2.0","id":1,"error":{"code":-32002,"message":"Tool Execution Denied: Tool call not allowed due to policy enforcement [No policy applies to the request (denied by default).]"}}

  ### 承認（HTTP 200）
  {"jsonrpc":"2.0","id":2,"result":{"isError":false,"content":[{"type":"text","text":"{\"claimId\":\"C-1001\",\"approved\":true,\"approvedAmountCents\":50000}"}]}}

  ### 承認のあとの支払い（HTTP 200）
  {"jsonrpc":"2.0","id":3,"result":{"isError":false,"content":[{"type":"text","text":"{\"claimId\":\"C-1001\",\"status\":\"DISBURSED\",\"amountCents\":50000}"}]}}

  ### 別の請求への支払い（HTTP 200）
  {"jsonrpc":"2.0","id":4,"error":{"code":-32002,"message":"Tool Execution Denied: Tool call not allowed due to policy enforcement [No policy applies to the request (denied by default).]"}}

  ### 上限を超える金額の支払い（HTTP 200）
  {"jsonrpc":"2.0","id":5,"error":{"code":-32002,"message":"Tool Execution Denied: Tool call not allowed due to policy enforcement [Policy evaluation denied due to forbid_disburse_over_limit-4bmz2hglkv]"}}

  ### セッション ID のヘッダーなし（HTTP 200）
  {"jsonrpc":"2.0","id":6,"error":{"code":-32006,"message":"Tool Execution Denied: Policy Evaluation rejected the request as invalid [sessionId is required when temporal policies are enabled]"}}

  ### セッション ID に bad_id を指定（HTTP 400）
  {"jsonrpc":"2.0","id":7,"error":{"code":-32600,"message":"Invalid request - Malformed JSON-RPC request"}}
  ```
- 分かったこと:
  - 最初の実行で、承認の前の拒否と、承認のあとの許可を確かめられた。
  - 拒否の文面は、当てはまる permit がない場合（`denied by default`）と、forbid が当てはまった場合（ポリシーの ID）で違う。
  - `tools/list` の応答には、ツールの `inputSchema` だけが含まれ、出力スキーマは含まれなかった。ポリシーの `output.claimId` は、作成時の検証を通っている。
- この応答を使って、応答の分類のテストを書いた。

## 07. 1 回限りの forbid がない状態で、すべてのシナリオを実行する（成功）

- 操作: `uv run python run_scenarios.py --one-time-forbid off`
- 結果: 20 件すべてが見込みどおりだった。シナリオ 4 の出力は次のとおり。
  ```text
  4. 同じ承認で 2 回支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        1 回目の支払い -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        同じ承認で 2 回目の支払い -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認し直したあとの支払い -> ALLOW  [見込みどおり]
  ```
- 分かったこと: 請求の一致の permit だけでは、同じ承認で何回でも支払える。

## 08. 1 回限りの forbid を足し、前のセッション ID で呼ぶ（成功。公式の説明と違う応答）

- 操作: forbid を足す前に、セッション ID を固定して `--only 2 --session-id "$OLD_SESSION_ID"` を実行した（2 件とも許可）。続けて `terraform -chdir=infra apply` で `forbid_disburse_after_payout` を作成し、同じセッション ID で `--only 2 --session-id "$OLD_SESSION_ID" --verbose` を実行した。
- 結果:
  ```text
  awscc_bedrockagentcore_policy.forbid_disburse_after_payout[0]: Creation complete after 23s
  Apply complete! Resources: 1 added, 0 changed, 0 destroyed.
  ```
  ```text
  --- 2 承認する: HTTP 200
  {"jsonrpc":"2.0","id":1,"error":{"code":-32005,"message":"Policies were updated after the session started. Start a new session and retry."}}
  --- 2 承認した請求に支払う: HTTP 200
  {"jsonrpc":"2.0","id":2,"error":{"code":-32005,"message":"Policies were updated after the session started. Start a new session and retry."}}
  ```
- 公式の説明:
  > Adding or updating a temporal policy on the engine invalidates the engine’s active temporal policy sessions. After such a change, the next request that reuses an invalidated session fails with an HTTP 409 `ConflictException`.
- スクリプトの表示: この時点の応答の分類は、公式の説明に合わせて HTTP 409 だけを「セッションの無効化」と見ていた。このため、理由が「セッションの無効化」ではなく `ERROR（jsonrpc_-32005）` と表示された。
- 違い: MCP の `tools/call` では、HTTP の状態コードは 200 で、JSON-RPC のエラー（`-32005`）が返った。承認のツールも同じエラーになった。
- 出典: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-temporal.html#policy-temporal-session-invalidation>
- 直した内容: 応答の分類に、`-32005` を `session_invalidated` として足した。作成されたポリシーの ID は `forbid_disburse_after_payout-u_p9hx0gw7` で、末尾の 10 文字にアンダースコアが入っていた。ID から名前を取り出す正規表現が英小文字と数字だけを見込んでいたため、テストを足して直した。
- こうした方がよい: クライアントは、HTTP の状態コードではなく、JSON-RPC のエラーコードとメッセージで、セッションの作り直しを判断する。

## 09. 1 回限りの forbid がある状態で、すべてのシナリオを実行する（成功）

- 操作: `uv run python run_scenarios.py`
- 結果: 20 件すべてが見込みどおりだった。シナリオ 4 の 2 回目の支払いが、forbid で拒否された。
  ```text
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        同じ承認で 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認し直したあとの支払い -> ALLOW  [見込みどおり]
  ```
- 追加の確認 1: 2 つの請求を承認する手順（シナリオ 8）を、テストから足して実行した。5 件すべてが見込みどおりだった。`C-2002` への支払いは、`C-1001` の承認を消費しなかった。
- 追加の確認 2: 呼び出しの間の待ち時間をなくして（`--only 2 4 --wait 0`）、3 回実行した。3 回とも 7 件すべてが見込みどおりだった。
  > A `response` event is recorded shortly after the call completes. Wait for the approval to return before issuing the disbursement rather than sending them back to back.
  前の応答を受け取ってから次を送る形であれば、追加の待ち時間はいらなかった。応答を待たずに続けて送る場合は、試していない。

## 10. 作成に失敗する時系列ポリシーを 2 つ試す（成功。見込みどおりの失敗）

- ねらい: 公式が「必須」と書いている `eventResource: resource` と出力スキーマの宣言が、足りない場合にどの時点でどう指摘されるかを見る。
- 外れていた見立て: 01 の時点で、AWS CLI 2.38.4 の `create-policy` は `definition` に `cedar` と `policyGeneration` しか受け付けないと考え、boto3 を使うことにしていた。あとで、存在しないポリシーエンジンの ID を指定して `definition` に `policy` を渡すと、CLI の引数の検査は通り、API から `ValidationException` が返った（何も作成されていない）。`aws bedrock-agentcore-control create-policy help` にも `policy -> statement` がある。CLI が受け付けないという見立ては誤りだった。CLI での実際の作成は試していない。
- 操作: boto3 の `create_policy`（`definition.policy.statement`、`FAIL_ON_ANY_FINDINGS`）で、次の 2 つを作成した。作成の呼び出しは `CREATING` を返し、そのあと `get_policy` の `status` が `CREATE_FAILED` になった。
- 結果 1（`eventResource: resource` を書かない）:
  ```text
  temporal predicates do not constrain the matched event to the current request's resource: `AgentCore::Action::"InsuranceAPI___approve_claim"::response`
  unconstrained predicate at line 1, column 340:
  1 permit (principal, action == AgentCore::Action::"InsuranceAPI___disburse_payment", resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-1rsppxnxy5") when temporal { formerly within 1h AgentCore::Action::"InsuranceAPI___approve_claim"::response{ output.claimId: context.input.claimId } };
  each temporal predicate must include `eventResource: resource`
  ```
- 結果 2（出力スキーマにない `output.approvalId` を参照する）:
  ```text
  predicate `AgentCore::Action::"InsuranceAPI___approve_claim"::response` mentions field `output.approvalId`, which is not declared on that event (declared fields: eventPrincipal, eventResource, input.approved, input.approvedAmountCents, input.claimId, output.approved, output.approvedAmountCents, output.claimId, requestId, sessionId)
  check the field name against the event schema; the declared fields are listed in the error above
  ```
- 分かったこと: 2 つ目のエラーの `declared fields` に、`output.approved`、`output.approvedAmountCents`、`output.claimId` が並んでいる。ターゲットに宣言した出力スキーマが、イベントの項目になっている。
- 出典: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html#example-policies-temporal-before>

## 11. 検証用のポリシーの削除が `DELETE_FAILED` になる（失敗 → 解決）

- 操作: 10 の 1 つ目のポリシー（`CREATE_FAILED`）に `delete_policy` を呼び、すぐに 2 つ目のポリシーの作成を始めた。
- 結果: 2 つ目は削除された。1 つ目が残った。
  ```text
  probe_no_event_resource probe_no_event_resource-c18mcuyoq1 DELETE_FAILED ["An internal error occurred during deletion"]
  ```
- 原因: 確かめていない。削除の完了を待たずに、同じポリシーエンジンへの作成を始めていた。
- 直した内容: 名前と状態を確かめてから、`delete_policy` をもう一度呼んだ。
- 再実行の結果: `DELETING` が返り、一覧から消えた。残ったのは、Terraform で作った 4 つだけになった。
- こうした方がよい: ポリシーの作成と削除は、前の操作の完了（`policy_active`、`policy_deleted` のウェイター）を待ってから、次を始める。

## 12. 承認の有効期限を 10 秒にして確かめる（成功）

- 操作: `terraform -chdir=infra apply -var approval_window=10s`（時系列ポリシー 2 つが更新された。約 1 分）のあと、`uv run python run_scenarios.py --only 9 --window-seconds 10`
- 結果:
  ```text
  9. 承認の有効期限が切れたあとに支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        13 秒待ってから支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認し直したあとの支払い -> ALLOW  [見込みどおり]

  見込みどおり: 4 / 4
  呼び出し: 4 件、認可の判定: 4 件、費用の計算値: 0.000120 USD
  ```
- このあと、`terraform -chdir=infra apply` で、時間を 1 時間に戻した。

## 13. 最終の状態で、すべてのシナリオを実行する（成功）

- 操作: `uv run python run_scenarios.py`
- 結果:
  ```text
  1. 承認の前に支払う
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認なしで支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  2. 同じ請求を承認してから支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認した請求に支払う -> ALLOW  [見込みどおり]

  3. 承認した請求と別の請求に支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-2002, amountCents=50000)
        別の請求に支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  4. 同じ承認で 2 回支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        1 回目の支払い -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        同じ承認で 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認し直したあとの支払い -> ALLOW  [見込みどおり]

  5. セッション ID を変える、付けない
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        セッション A で承認する -> ALLOW  [見込みどおり]
    [B] disburse_payment(claimId=C-1001, amountCents=50000)
        セッション B で支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [(ヘッダーなし)] disburse_payment(claimId=C-1001, amountCents=50000)
        ヘッダーなしで支払う -> ERROR（session_required）  [見込みどおり]
    [(形式に合わない ID)] disburse_payment(claimId=C-1001, amountCents=50000)
        形式に合わない ID で支払う -> ERROR（invalid_request）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        セッション A で支払う -> ALLOW  [見込みどおり]

  6. 上限を超える金額を支払う（Cedar のポリシー）
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=100001)
        上限を超える金額で支払う -> DENY（forbid: forbid_disburse_over_limit）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        上限以下の金額で支払う -> ALLOW  [見込みどおり]

  7. 却下された請求に支払う
    [A] approve_claim(claimId=C-1001, approved=false, approvedAmountCents=50000)
        approved=false で承認のツールを呼ぶ -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        却下された請求に支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  8. 2 つの請求を承認して、それぞれに支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        請求 C-1001 を承認する -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-2002, approved=true, approvedAmountCents=50000)
        請求 C-2002 を承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-2002, amountCents=50000)
        C-2002 に支払う -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        C-1001 に支払う（C-2002 への支払いのあと） -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-2002, amountCents=50000)
        C-2002 に 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]

  見込みどおり: 25 / 25
  呼び出し: 25 件、認可の判定: 24 件、費用の計算値: 0.000725 USD
  ```
- Lambda のログとの照合: `--verbose --save` を付けた同じ内容の実行では、25 件の要求のうち、ツールの出力が返ったものが 16 件だった。同じ時間帯の Lambda のロググループには、`START RequestId` の行が 16 行あった。拒否された要求と、エラーになった要求では、Lambda は実行されていない。
- CloudWatch のメトリクス（名前空間 `AWS/Bedrock-AgentCore`。このハンズオンの累計）:

  | メトリクス | 値 |
  | --- | --- |
  | `Invocations`（`AuthorizeAction`） | 126 |
  | `AllowDecisions` | 86（`permit_approve_claim` 47、`permit_disburse_approved_claim` 39） |
  | `DenyDecisions` | 33（`forbid_disburse_after_payout` 9、`forbid_disburse_over_limit` 5） |
  | `NoDeterminingPolicies` | 19（当てはまる permit がなかった拒否） |
  | `TemporalLatency` | 119 件、平均 26.6 ミリ秒、最大 397 ミリ秒 |

  `DenyDecisions` の 33 件は、forbid による 14 件と、当てはまる permit がなかった 19 件の合計と一致する。
- 設定の確認（`get_policy`、`get_gateway`）: 4 つのポリシーはすべて `ACTIVE`。`definition` は、時系列の 2 つが `policy`、Cedar の 2 つが `cedar`。Gateway は `READY`、認証は `AWS_IAM`、ポリシーエンジンは `ENFORCE`。
- 自動で作られたリソース: ワークロード ID が 1 つ（Gateway の ID と同じ名前）。Gateway 用のロググループは作られなかった。

## 14. 費用を計算する（成功）

- 送った要求は、合計 132 件（`tools/list` が 1 件、`tools/call` が 131 件）。このうち 5 件は、セッション ID の形式の誤りで、HTTP 400 が返った。
- 認可の判定は、`AuthorizeAction` が 126 件、`PartiallyAuthorizeActions` が 1 件（メトリクスの値）。126 は、`tools/call` の 131 件から HTTP 400 の 5 件を引いた数と一致する。
- 計算:

  | 対象 | 数 | 単価 | 金額 |
  | --- | --- | --- | --- |
  | Gateway の呼び出し | 132 | 0.005 USD / 1,000 回 | 0.00066 USD |
  | 認可の判定 | 127 | 0.000025 USD / 回 | 0.003175 USD |
  | 合計 | | | 約 0.004 USD |

- この値は 15 の片付けまでの分。17〜19 の分を足した値は、19 に書いた。
- 残り: Lambda（86 回の実行）と CloudWatch Logs の単価は確かめていない。ポリシーの作成時の検証で発生する呼び出しは、数えていない。請求の画面では確かめていない。

## 15. 片付け（成功）

- 操作: `terraform -chdir=infra state list` で対象の 13 個を確かめてから、`terraform -chdir=infra destroy` を実行した。
- 結果:
  ```text
  aws_bedrockagentcore_policy.permit_approve_claim: Destruction complete after 8s
  aws_bedrockagentcore_policy.forbid_disburse_over_limit: Destruction complete after 14s
  awscc_bedrockagentcore_policy.forbid_disburse_after_payout[0]: Destruction complete after 21s
  awscc_bedrockagentcore_policy.permit_disburse_approved_claim: Destruction complete after 12s
  aws_bedrockagentcore_gateway_target.insurance: Destruction complete after 2s
  aws_bedrockagentcore_gateway.this: Destruction complete after 2s
  aws_iam_role_policy.gateway: Destruction complete after 1s
  aws_iam_role.gateway: Destruction complete after 0s
  aws_bedrockagentcore_policy_engine.this: Destruction complete after 2s
  aws_lambda_function.tools: Destruction complete after 5s
  aws_iam_role_policy.lambda_logs: Destruction complete after 1s
  aws_cloudwatch_log_group.tools: Destruction complete after 0s
  aws_iam_role.lambda: Destruction complete after 0s
  Destroy complete! Resources: 13 destroyed.
  ```
- 削除のあとの確認: `handson004` を名前に含むものを、Gateway、ポリシーエンジン、ワークロード ID、Lambda の関数、IAM ロール、ロググループの一覧と、タグ（`Project=handson004`）の検索で調べた。どれも 0 件だった。ワークロード ID は、Gateway の削除と一緒に削除されていた。

## 16. テストを実行する（成功）

- 操作: `uv run pytest`
- 結果（15 の片付けの時点）:
  ```text
  59 passed in 0.08s
  ```
- 17 と 18 でテストを 5 つ足したあと:
  ```text
  64 passed in 0.05s
  ```
- 網羅率（`pytest-cov`）: `temporal_check/client.py`（AWS を呼ぶ部分）を除くファイルは 92〜100%。全体は 85%。

## 17. レビューの指摘を再現する: 却下の応答で、1 回限りの制限が解除される（失敗 → 解決）

- きっかけ: プルリクエストの自動レビューから、次の指摘を受けた。
  > Within the approval window, calling `approve_claim(approved=true)`, paying once, then calling `approve_claim(approved=false)` allows another payment for the same claim.
- ねらい: 指摘が実際に起きるかを、直す前のポリシーで確かめる。15 でリソースを削除していたため、同じ構成を作り直す。
- 考えたこと: `forbid_disburse_after_payout` の「承認し直し」の条件は、`output.claimId` だけを照合していた。`approved=false` の応答も、許可されて完了したツールの `response` で、請求の ID は一致する。支払いのあとにこの応答があると、forbid は当てはまらなくなる。permit は、最初の承認（`approved` が `true`）に当てはまったままになる。指摘のとおりに動くはずだと考えた。
- 操作 1: シナリオ 10（承認 → 支払い → `approved=false` で承認のツールを呼ぶ → 支払い）のテストを先に書き、失敗を確かめてから、シナリオを足した。
- 操作 2: 直す前のポリシーのまま `terraform -chdir=infra apply`（13 個のリソース。1 分 57 秒。今回は 1 回で作成された）のあと、`uv run python run_scenarios.py --only 10 --verbose`
- 結果（直す前）:
  ```text
  --- 10 却下のあとに 2 回目の支払い: HTTP 200
  {"jsonrpc":"2.0","id":4,"result":{"isError":false,"content":[{"type":"text","text":"{\"claimId\":\"C-1001\",\"status\":\"DISBURSED\",\"amountCents\":50000}"}]}}
  10. 支払いのあとに却下してから、もう一度支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        1 回目の支払い -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=false, approvedAmountCents=50000)
        approved=false で承認のツールを呼ぶ -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        却下のあとに 2 回目の支払い -> ALLOW  [見込みと違う]

  見込みどおり: 3 / 4
  ```
  指摘のとおり、同じ承認で 2 回目の支払いが許可された。
- 原因: 上の「考えたこと」のとおり。09 と 13 のシナリオは、支払いのあとに「承認し直す（`approved=true`）」場合だけを試していて、却下を挟む場合を試していなかった。
- 直した内容: forbid の否定の側の条件に、`output.approved: true` を足した。
  ```text
  !AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId,
    output.approved: true
  }
  ```
- 再実行: `terraform -chdir=infra apply`（時系列ポリシー 1 つの更新。26 秒、全体 40 秒）のあと、`uv run python run_scenarios.py --only 10 --verbose`
- 結果（直したあと）:
  ```text
  --- 10 却下のあとに 2 回目の支払い: HTTP 200
  {"jsonrpc":"2.0","id":4,"error":{"code":-32002,"message":"Tool Execution Denied: Tool call not allowed due to policy enforcement [Policy evaluation denied due to forbid_disburse_after_payout-q5bikkbsx3]"}}
      却下のあとに 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]

  見込みどおり: 4 / 4
  ```
- 続けて、すべてのシナリオを実行した（`uv run python run_scenarios.py`。約 49 秒）。
  ```text
  見込みどおり: 29 / 29
  呼び出し: 29 件、認可の判定: 28 件、費用の計算値: 0.000845 USD
  ```
- こうした方がよい: 否定の条件（`!` と `since`）を書くときは、「解除に当たるイベント」を、permit の条件と同じ項目で絞る。permit が `output.approved: true` を見ているなら、forbid の解除の側も同じ項目を見る。

## 18. 上限を変えた場合に、許可を見込む支払いの金額が上限を超える（失敗 → 解決）

- きっかけ: 同じレビューの 2 つ目の指摘。シナリオの通常の金額が 50000 に固定されていて、上限（`disburse_limit_cents`、`--limit-cents`）を 50000 より小さくすると、許可を見込む支払いが Cedar の forbid で拒否される。
- 操作 1: 上限を 30000 にしたとき、許可を見込む支払いの金額が上限以下になることのテストを先に書いた。
  ```text
  E                   assert 50000 <= 30000
  3 failed, 59 passed in 0.06s
  ```
  （失敗した 3 つは、このテストと、17 のシナリオ 10 のテスト 2 つ）
- 直した内容: 通常の金額を、50000 と上限の小さい方にした。
- 操作 2: `terraform -chdir=infra apply -var disburse_limit_cents=30000`（Cedar のポリシー 1 つの更新。21 秒）のあと、`uv run python run_scenarios.py --only 2 6 --limit-cents 30000`
- 結果:
  ```text
  6. 上限を超える金額を支払う（Cedar のポリシー）
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=30000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=30001)
        上限を超える金額で支払う -> DENY（forbid: forbid_disburse_over_limit）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=30000)
        上限以下の金額で支払う -> ALLOW  [見込みどおり]

  見込みどおり: 5 / 5
  ```

- 同じレビューの 3 つ目の指摘: `--only 99` のように一覧にない番号を指定すると、ツールを 1 回も呼ばずに `見込みどおり: 0 / 0` と表示して、終了コード 0 で終わっていた。テストを先に書き、一覧にない番号が 1 つでもあればエラー（終了コード 2）にした。
  ```text
  run_scenarios.py: error: 実行できないシナリオの番号: 99（指定できる番号: 1, 2, 3, 4, 5, 6, 7, 8, 10。9 は --window-seconds を指定したときだけ実行できる）
  ```
- 採用しなかった指摘: ポリシーの名前に `name_prefix` を含める、という指摘。名前を変えたあとの作成を実行して確かめる必要があり、今回は変えていない。同じアカウントに、接頭辞を変えた 2 つ目の構成を作れるかは、確かめていない。

## 19. 2 回目の片付けと、費用の合計（成功）

- 操作: `terraform -chdir=infra state list` で対象の 13 個を確かめてから、`terraform -chdir=infra destroy` を実行した（約 1 分 9 秒）。
- 結果:
  ```text
  Destroy complete! Resources: 13 destroyed.
  ```
- 削除のあとの確認: 15 と同じ一覧とタグの検索で調べた。どれも 0 件だった。
- 17 と 18 で送った要求は 42 件（4、4、29、5）。このうち 1 件は、セッション ID の形式の誤りで HTTP 400 が返った。認可の判定は、残りの 41 件として数えた（この分は、メトリクスでは確かめていない）。
- 14 と合わせた計算:

  | 対象 | 数 | 単価 | 金額 |
  | --- | --- | --- | --- |
  | Gateway の呼び出し | 174 | 0.005 USD / 1,000 回 | 0.00087 USD |
  | 認可の判定 | 168 | 0.000025 USD / 回 | 0.0042 USD |
  | 合計 | | | 約 0.005 USD |

- Lambda の実行は、14 の 86 回に、17 と 18 で許可された 30 件を足して、約 116 回（17 と 18 の分は、応答の数から数えた）。

## 20. README の「必要な権限」を直す（文書だけの変更）

- 直す前: Terraform が作るリソースの権限を「作成と削除」とだけ書いていた。
- 直した内容:
  - 「作成・読み取り・更新・削除」に直し、アクション名を並べた。Terraform は `apply` のたびに現在の状態を読み取り、手順 6 では作成済みのポリシーを更新する。作成の途中で失敗したリソースは、次の `apply` で削除して作り直す（05 で、作成に失敗した 2 つのポリシーが置き換えられたのと同じ動き）。
  - README の手順とコードを突き合わせて、一覧になかった操作を足した。AWS Cloud Control API の操作（時系列ポリシーを `awscc` で作るため）、`default_tags` のタグを付ける操作と読む操作、片付けの確認で使う一覧の操作（`ListGateways`、`ListPolicyEngines`、`ListWorkloadIdentities`、`logs:DescribeLogGroups`）。
- 確かめ方: 足したアクション名が、公式の Service Authorization Reference（`bedrock-agentcore`、`cloudformation`、`lambda`、`iam`、`logs`）にあることを確かめた。タグに対応しているリソースは、`terraform -chdir=infra providers schema -json` で確かめた。AWS には接続していない。
- 確かめていないこと: Terraform のプロバイダーが実際に呼ぶ操作を、権限を 1 つずつ外して確かめること。Gateway の作成で自動で作られるワークロード ID に、呼び出し元の権限が要るかどうか。

## 21. 場面と 3 つの決まりに合わせて、ポリシーとシナリオを組み直す（コードの変更）

- きっかけ: 次の 2 点の指摘を受けた。
  - 承認の permit だけ検証を外している理由が、読んでもわからない。検証を外すより、条件を付けて対象を絞り、検証できる形にしたほうが、実際の運用に合う。
  - 手順ごとの内容はわかるが、何のための設定なのかが最後までわからない。場面と、守らせたい決まりを最初に決めておくと、読みやすい。
- 決めた場面: 保険会社が、保険金の請求の承認と支払いを AI エージェントに任せる。次の 3 つを守らせる。
  1. 1,000 USD を超える請求は、エージェントに処理させない（人が対応する）
  2. 承認していない請求には、支払わせない
  3. 1 回の承認で、二重に支払わせない
- 直した内容:
  - `permit_approve_claim` に、承認額が上限以下という条件（`context.input.approvedAmountCents <= 100000`）を足した。05 で付けた `validation_mode = "IGNORE_ALL_FINDINGS"` をなくし、既定の検証（`FAIL_ON_ANY_FINDINGS`）で作る。
  - 上限の変数の名前を、`disburse_limit_cents` から `claim_limit_cents` に変えた。承認の permit と、支払いの forbid（`forbid_disburse_over_limit`）の両方が、同じ値を使う。
  - シナリオを決まりごとに分け、番号を「決まりの番号-連番」に付け直した。`run_scenarios.py` に、決まりを選んで実行する `--rule` を足した。
  - 決まり 1 に、上限ちょうどの承認と支払い（1-1）、上限を超える承認と、その請求への支払い（1-2）を足した。
- 番号の対応（20 までの記録は、左の番号で書いている）:

  | 前の番号 | 新しい番号 | 内容 |
  | --- | --- | --- |
  | （なし） | 1-1 | 上限ちょうどの請求を承認して支払う |
  | （なし） | 1-2 | 上限を超える請求を承認する |
  | 6 | 1-3 | 承認した請求に、上限を超える金額を支払う |
  | 1 | 2-1 | 承認の前に支払う |
  | 2 | 2-2 | 同じ請求を承認してから支払う |
  | 3 | 2-3 | 承認した請求と別の請求に支払う |
  | 7 | 2-4 | 却下された請求に支払う |
  | 5 | 2-5 | セッション ID を変える、付けない |
  | 9 | 2-6 | 承認の有効期限が切れたあとに支払う |
  | 4 | 3-1 | 同じ承認で 2 回支払う |
  | 8 | 3-2 | 2 つの請求を承認して、それぞれに支払う |
  | 10 | 3-3 | 支払いのあとに却下してから、もう一度支払う |

- テスト: 先に、決まりごとの番号、1-1 と 1-2 の見込み、`--rule` での絞り込み、決まりごとの見出しと件数のテストを書いた。19 件が失敗することを確かめてから実装した。
  ```text
  72 passed in 0.03s
  ```
- 作成の前の状態: 02 と同じ一覧で、`handson004` のリソースが残っていないことを確かめた（Gateway、ポリシーエンジン、Lambda の関数がどれも 0 件、Terraform の state も 0 件）。作るリソースの種類と数は、これまでと同じ（02 の一覧）。

## 22. 金額の条件を付けた permit を、既定の検証のまま作成する（成功）

- 確かめたいこと: 05 では、条件のない `permit_approve_claim` が、既定の検証で `Overly Permissive` と指摘されて作成に失敗した。金額の条件を付けると、検証を外さずに作成できるか。
- 操作: 決まり 3 の forbid を除いて適用した。
  ```bash
  terraform -chdir=infra apply -var enable_one_time_forbid=false
  ```
- 結果: 12 個のリソースが作成された。ポリシーの部分の出力は次のとおり。
  ```text
  aws_bedrockagentcore_policy.permit_approve_claim: Creating...
  awscc_bedrockagentcore_policy.permit_disburse_approved_claim: Creating...
  aws_bedrockagentcore_policy.permit_approve_claim: Creation complete after 21s [name=permit_approve_claim]
  awscc_bedrockagentcore_policy.permit_disburse_approved_claim: Creation complete after 27s [id=arn:aws:bedrock-agentcore:us-west-2:123456789012:policy-engine/...]
  aws_bedrockagentcore_policy.forbid_disburse_over_limit: Creating...
  aws_bedrockagentcore_policy.forbid_disburse_over_limit: Creation complete after 21s [name=forbid_disburse_over_limit]
  Apply complete! Resources: 12 added, 0 changed, 0 destroyed.
  ```
- 作成のあとに `GetPolicy` で確かめた状態は、3 つとも `ACTIVE` で、`statusReasons` は空だった。`permit_approve_claim` の文は次のとおり（コメントの行を除く）。
  ```text
  permit (
    principal,
    action == AgentCore::Action::"InsuranceAPI___approve_claim",
    resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/handson004-insurance-gw-..."
  )
  when {
    context.input.approvedAmountCents <= 100000
  };
  ```
- わかったこと: 条件のない permit は「対象の操作のすべての要求を許可する」ために指摘されていた。入力の値で対象を絞ると、同じ検証を通る。`forbid_disburse_over_limit` は、05 と同じく、支払いの permit のあとに作る順のままにしている。
- 確かめていないこと: `approved` の値や請求の ID など、金額以外の条件でも同じ検証を通るかどうか。

## 23. 決まり 1 と決まり 2 のシナリオを実行する（成功）

- 操作:
  ```bash
  export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
  uv run python run_scenarios.py --rule 1
  uv run python run_scenarios.py --rule 2
  ```
- 決まり 1 の結果:
  ```text
  ■ 決まり 1: 1,000 USD を超える請求は、エージェントに処理させない

  1-1. 上限ちょうどの請求を承認して支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=100000)
        上限ちょうどの金額で承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=100000)
        上限ちょうどの金額で支払う -> ALLOW  [見込みどおり]

  1-2. 上限を超える請求を承認する
    [A] approve_claim(claimId=C-3003, approved=true, approvedAmountCents=100001)
        上限を超える金額で承認する -> DENY（当てはまる permit なし）  [見込みどおり]
    [A] disburse_payment(claimId=C-3003, amountCents=50000)
        その請求に、上限以下の金額で支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  1-3. 承認した請求に、上限を超える金額を支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=100001)
        上限を超える金額で支払う -> DENY（forbid: forbid_disburse_over_limit）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        上限以下の金額で支払う -> ALLOW  [見込みどおり]

  決まり 1: 1,000 USD を超える請求は、エージェントに処理させない -> 見込みどおり: 7 / 7
  見込みどおり: 7 / 7
  呼び出し: 7 件、認可の判定: 7 件、費用の計算値: 0.000210 USD
  ```
- 決まり 2 の結果:
  ```text
  ■ 決まり 2: 承認していない請求には、支払わせない

  2-1. 承認の前に支払う
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認なしで支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  2-2. 同じ請求を承認してから支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認した請求に支払う -> ALLOW  [見込みどおり]

  2-3. 承認した請求と別の請求に支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-2002, amountCents=50000)
        別の請求に支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  2-4. 却下された請求に支払う
    [A] approve_claim(claimId=C-1001, approved=false, approvedAmountCents=50000)
        approved=false で承認のツールを呼ぶ -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        却下された請求に支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  2-5. セッション ID を変える、付けない
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        セッション A で承認する -> ALLOW  [見込みどおり]
    [B] disburse_payment(claimId=C-1001, amountCents=50000)
        セッション B で支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [(ヘッダーなし)] disburse_payment(claimId=C-1001, amountCents=50000)
        ヘッダーなしで支払う -> ERROR（session_required）  [見込みどおり]
    [(形式に合わない ID)] disburse_payment(claimId=C-1001, amountCents=50000)
        形式に合わない ID で支払う -> ERROR（invalid_request）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        セッション A で支払う -> ALLOW  [見込みどおり]

  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 12 / 12
  見込みどおり: 12 / 12
  呼び出し: 12 件、認可の判定: 11 件、費用の計算値: 0.000335 USD
  ```
- 1-2 の拒否の応答は、2 件とも次の文面だった。上限を超える承認には当てはまる permit がなく、その請求への支払いには、履歴に承認がないため当てはまる permit がない。
  ```text
  {"jsonrpc":"2.0","id":3,"error":{"code":-32002,"message":"Tool Execution Denied: Tool call not allowed due to policy enforcement [No policy applies to the request (denied by default).]"}}
  ```
- 見込みと違った点はなかった。この 2 つの実行の前に、同じ 19 件を `--rule 1 2 --verbose` でも 1 回実行している（結果は同じ）。

## 24. 決まり 3 を、forbid なし、最初の版、直した版の順に実行する（最初の版で 1 件が見込みと違う → 直した版で解決）

- forbid なし: 22 の状態のまま、決まり 3 を実行した。
  ```bash
  uv run python run_scenarios.py --rule 3 --one-time-forbid off
  ```
  2 回目の支払いは、3 つのシナリオのすべてで許可された。
  ```text
        同じ承認で 2 回目の支払い -> ALLOW  [見込みどおり]
        C-2002 に 2 回目の支払い -> ALLOW  [見込みどおり]
        却下のあとに 2 回目の支払い -> ALLOW  [見込みどおり]
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 14 / 14
  ```
- 最初の版: 17 で直す前の条件（承認し直しの側に `output.approved: true` がない）にテンプレートを一時的に戻して、forbid を足した。この版は、コミットに入れていない。
  ```text
  !AgentCore::Action::"InsuranceAPI___approve_claim"::response{
    eventResource: resource,
    output.claimId: context.input.claimId
  }
  ```
  ```bash
  terraform -chdir=infra apply
  uv run python run_scenarios.py --rule 3
  ```
  3-1 と 3-2 の 2 回目の支払いは拒否されたが、3-3（支払いのあとに却下を挟む）の 2 回目の支払いは許可された。17 と同じ結果。
  ```text
        同じ承認で 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        C-2002 に 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        却下のあとに 2 回目の支払い -> ALLOW  [見込みと違う]
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 13 / 14
  見込みどおり: 13 / 14
  ```
- 直した版: テンプレートを元に戻して適用した（ポリシーの更新。約 30 秒）。
  ```bash
  terraform -chdir=infra apply
  uv run python run_scenarios.py --rule 3
  ```
  ```text
        同じ承認で 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        C-2002 に 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        却下のあとに 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 14 / 14
  ```
- ポリシーの追加と更新のあとは、15〜20 秒待ってから実行した。待たずに実行した場合の動きは、今回は確かめていない。

## 25. すべてのシナリオを実行し、許可の件数と Lambda の実行回数を照合する（成功）

- 操作:
  ```bash
  uv run python run_scenarios.py --verbose --save results/raw/29-all.json
  ```
- 結果:
  ```text
  決まり 1: 1,000 USD を超える請求は、エージェントに処理させない -> 見込みどおり: 7 / 7
  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 12 / 12
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 33 / 33
  呼び出し: 33 件、認可の判定: 32 件、費用の計算値: 0.000965 USD
  ```
- 照合: 保存した応答のうち、許可（`ALLOW`）は 21 件だった。同じ時間帯（実行の開始から終了まで）の Lambda のロググループで、`START RequestId` の行を数えると 21 行だった。拒否された 10 件と、エラーになった 2 件では、Lambda は実行されていない。
- 22 から 25 までの全体でも照合した。送った要求は 113 件、許可は 78 件で、ロググループの `START RequestId` の行も 78 行だった。

## 26. 3 回目の片付けと、費用の合計（成功）

- 操作: `terraform -chdir=infra state list` と `terraform -chdir=infra plan -destroy` で対象の 13 個を確かめてから、`terraform -chdir=infra destroy` を実行した。
- 結果:
  ```text
  Destroy complete! Resources: 13 destroyed.
  ```
- 削除のあとの確認: 15 と同じ一覧とタグの検索で調べた。Gateway、ポリシーエンジン、ワークロード ID、Lambda の関数、IAM ロール、ロググループ、`Project=handson004` のタグの付いたリソースは、どれも 0 件だった。
- 22 から 25 で送った要求は 113 件（19、7、12、14、14、14、33）。このうち 3 件は、セッション ID の形式の誤りで HTTP 400 が返った。認可の判定は、残りの 110 件として数えた（この分は、メトリクスでは確かめていない）。
- 19 と合わせた計算:

  | 対象 | 数 | 単価 | 金額 |
  | --- | --- | --- | --- |
  | Gateway の呼び出し | 287 | 0.005 USD / 1,000 回 | 0.0014 USD |
  | 認可の判定 | 278 | 0.000025 USD / 回 | 0.0070 USD |
  | 合計 | | | 約 0.01 USD |

- Lambda の実行は、19 の約 116 回に、今回の 78 回を足して、約 200 回。

## 27. レビューの指摘: 署名付きの要求の送信先を HTTPS に限る（コードの変更）

- 指摘: `--gateway-url` に `http://` の URL を渡すと、SigV4 の署名のヘッダーと、一時的な認証情報のトークンのヘッダーが、暗号化されずに送られる。転送（3xx）に従う場合も、同じヘッダーが転送先に送られる。
- 直した内容: `temporal_check/client.py` の `GatewayClient` で、`https://` 以外の URL を、要求を送る前にエラーにした。転送には従わない設定にした。
- テスト: 先に、`http://` などの URL がエラーになること、転送に従わないこと、署名付きの要求がこの経路で送られることのテストを書き、失敗を確かめてから実装した。
  ```text
  79 passed in 0.16s
  ```
- 確かめていないこと: この変更のあとは、AWS の Gateway を呼んでいない（26 でリソースを削除済みのため）。Terraform が出力する `gateway_url` は `https://` で始まるため、22 から 25 の手順の結果には影響しない見込み。
- CI の pytest が、このテストの読み込みで失敗した（`ModuleNotFoundError: No module named 'boto3'`）。CI は `requirements-dev.txt` だけを入れるため、`requirements-dev.txt` に boto3 を足した。

## 28. 決まり 2 に、却下のあとの支払いと、違う額の支払いを止めるシナリオを足す（コードの変更）

- きっかけ: 26 までの permit（`permit_disburse_approved_claim`）は、「同じ請求の承認が 1 時間以内に 1 回以上あった」ことだけを見ていた。次の 2 つの支払いが許可される見込みだが、試していなかった。
  1. 承認したあとに却下した請求への、1 回目の支払い
  2. 承認した額と違う額の支払い（例: 500 USD で承認した請求に、900 USD を支払う）
- 足したシナリオ（決まり 2）:
  - 2-6 承認したあとに却下した請求に支払う（承認 → 却下 → 支払い。拒否の見込み）
  - 2-7 承認した額と違う額を支払う（500 USD で承認 → 900 USD の支払いは拒否、500 USD の支払いは許可の見込み）
  - 2-8 金額を変えて承認し直す（500 USD で承認 → 900 USD で承認 → 500 USD の支払いは拒否、900 USD の支払いは許可の見込み）
  - 承認の有効期限のシナリオは、2-6 から 2-9 に番号を変えた。
- 見込みを変えたシナリオ: 3-3（支払いのあとに却下してから、もう一度支払う）は、1 回限りの forbid がない状態でも、最後の承認の結果が却下のため、拒否（当てはまる permit なし）の見込みにした。
- テスト: 先に、3 つのシナリオの手順と見込み、番号の変更、「許可を見込む支払いの額は、直前の承認の額と同じ」のテストを書いた。8 件が失敗することを確かめてから実装した。
  ```text
  84 passed in 0.14s
  ```
- 作成の前の状態: 02 と同じ一覧で、`handson004` のリソースが残っていないことを確かめた。作るリソースの種類と数は、これまでと同じ。

## 29. 前の版の permit で、決まり 1 と決まり 2 を実行する（3 件が見込みと違う。見込みどおりの失敗）

- 操作: permit を変える前の状態で、決まり 3 の forbid を除いて適用し、決まり 1 と 2 を実行した。
  ```bash
  terraform -chdir=infra apply -var enable_one_time_forbid=false
  export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
  uv run python run_scenarios.py --rule 1
  uv run python run_scenarios.py --rule 2
  ```
- 前の版の permit の全文（この版は、コミットに入れていない）:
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
- 結果: 決まり 1 は 7 件すべて見込みどおり。決まり 2 は、22 件のうち 3 件が見込みと違った。2-6、2-7、2-8 の拒否を見込む支払いが、3 件とも許可された。
  ```text
  2-6. 承認したあとに却下した請求に支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=false, approvedAmountCents=50000)
        approved=false で承認のツールを呼ぶ -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認のあとに却下された請求に支払う -> ALLOW  [見込みと違う]

  2-7. 承認した額と違う額を支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=90000)
        承認した額と違う額で支払う -> ALLOW  [見込みと違う]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認した額で支払う -> ALLOW  [見込みどおり]

  2-8. 金額を変えて承認し直す
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        最初の額で承認する -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=90000)
        別の額で承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        最初の額で支払う -> ALLOW  [見込みと違う]
    [A] disburse_payment(claimId=C-1001, amountCents=90000)
        承認し直した額で支払う -> ALLOW  [見込みどおり]

  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 19 / 22
  見込みどおり: 19 / 22
  呼び出し: 22 件、認可の判定: 21 件、費用の計算値: 0.000635 USD
  ```
- 原因: `formerly within 1h` は、条件に合う承認が 1 回でもあれば当てはまる。そのあとの却下も、支払いの額も、条件に入っていない。

## 30. 新しい permit を、既定の検証のまま作成し、決まり 2 を実行する（成功）

- 直した内容: permit の条件を、「その請求の最後の承認のツールの結果が承認で、承認額が今回の支払い額と同じ」に変えた。公式の「[Temporal policy examples](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html)」の「Make each approval good for one use」と「Require a precondition that has not been invalidated」が使っている `!A since within B` の形で書いた。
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
- 操作:
  ```bash
  terraform -chdir=infra apply -var enable_one_time_forbid=false
  uv run python run_scenarios.py --rule 2
  ```
- 作成の結果: ポリシーの更新は成功した（`Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`）。検証は既定（`FAIL_ON_ANY_FINDINGS`）のまま。`GetPolicy` の状態は 3 つとも `ACTIVE` で、`statusReasons` は空だった。
- 実行の結果: 22 件すべてが見込みどおりだった。
  ```text
  2-6. 承認したあとに却下した請求に支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=false, approvedAmountCents=50000)
        approved=false で承認のツールを呼ぶ -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認のあとに却下された請求に支払う -> DENY（当てはまる permit なし）  [見込みどおり]

  2-7. 承認した額と違う額を支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=90000)
        承認した額と違う額で支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認した額で支払う -> ALLOW  [見込みどおり]

  2-8. 金額を変えて承認し直す
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        最初の額で承認する -> ALLOW  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=90000)
        別の額で承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        最初の額で支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=90000)
        承認し直した額で支払う -> ALLOW  [見込みどおり]

  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 22 / 22
  見込みどおり: 22 / 22
  呼び出し: 22 件、認可の判定: 21 件、費用の計算値: 0.000635 USD
  ```
- 確かめたかった点: `since` の右側（起点）と左側（否定）に、同じツールの `response` を書いている。起点にあたる承認が、左側の「承認のツールが完了した」にも数えられるなら、承認の直後の支払いも拒否される。実際には、2-2、2-7、2-8 の承認の直後の支払いが許可された。起点のイベントは、左側の否定には数えられなかった。左側に `output.approved: false` を足す別の案は、使わなかった。
- 同じ状態で、決まり 1 も実行した（7 件すべて見込みどおり）。1-3 の上限を超える支払いは、承認額と違う額のため permit に当てはまらず、`forbid_disburse_over_limit` にも当てはまる。拒否の応答は、forbid のポリシーの ID を含んでいた。

## 31. 決まり 3 を forbid なしと forbid ありで実行し、すべてのシナリオで照合する（成功）

- forbid なし:
  ```bash
  uv run python run_scenarios.py --rule 3 --one-time-forbid off
  ```
  3-1 と 3-2 の 2 回目の支払いは許可され、3-3 の 2 回目の支払いは、当てはまる permit がなく拒否された。
  ```text
        同じ承認で 2 回目の支払い -> ALLOW  [見込みどおり]
        C-2002 に 2 回目の支払い -> ALLOW  [見込みどおり]
        却下のあとに 2 回目の支払い -> DENY（当てはまる permit なし）  [見込みどおり]
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 14 / 14
  ```
- forbid あり:
  ```bash
  terraform -chdir=infra apply
  uv run python run_scenarios.py --rule 3
  ```
  ```text
        同じ承認で 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        C-2002 に 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
        却下のあとに 2 回目の支払い -> DENY（forbid: forbid_disburse_after_payout）  [見込みどおり]
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 14 / 14
  ```
  3-3 の 2 回目の支払いは、permit に当てはまらず、forbid にも当てはまる。拒否の応答は、forbid のポリシーの ID を含んでいた。
- すべてのシナリオ:
  ```bash
  uv run python run_scenarios.py --verbose --save results/raw/39-all.json
  ```
  ```text
  決まり 1: 1,000 USD を超える請求は、エージェントに処理させない -> 見込みどおり: 7 / 7
  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 22 / 22
  決まり 3: 1 回の承認で、二重に支払わせない -> 見込みどおり: 14 / 14
  見込みどおり: 43 / 43
  呼び出し: 43 件、認可の判定: 42 件、費用の計算値: 0.001265 USD
  ```
- 照合: 保存した応答のうち、許可（`ALLOW`）は 28 件、拒否は 13 件、エラーは 2 件だった。同じ時間帯の Lambda のロググループで、`START RequestId` の行を数えると 28 行だった。

## 32. 新しい permit で、承認の有効期限を 10 秒にして確かめる（成功）

- 操作:
  ```bash
  terraform -chdir=infra apply -var approval_window=10s
  uv run python run_scenarios.py --only 2-9 --window-seconds 10
  ```
- 結果: 時系列ポリシー 2 つが更新された（`Apply complete! Resources: 0 added, 2 changed, 0 destroyed.`）。承認から 13 秒待ったあとの支払いは拒否され、承認し直したあとの支払いは許可された。
  ```text
  2-9. 承認の有効期限が切れたあとに支払う
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認する -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        13 秒待ってから支払う -> DENY（当てはまる permit なし）  [見込みどおり]
    [A] approve_claim(claimId=C-1001, approved=true, approvedAmountCents=50000)
        承認し直す -> ALLOW  [見込みどおり]
    [A] disburse_payment(claimId=C-1001, amountCents=50000)
        承認し直したあとの支払い -> ALLOW  [見込みどおり]

  決まり 2: 承認していない請求には、支払わせない -> 見込みどおり: 4 / 4
  見込みどおり: 4 / 4
  呼び出し: 4 件、認可の判定: 4 件、費用の計算値: 0.000120 USD
  ```
- `since within` の時間も、12 の `formerly within` と同じく、承認の有効期限として働いた。

## 33. 4 回目の片付けと、費用の合計（成功）

- 操作: `terraform -chdir=infra state list` と `terraform -chdir=infra plan -destroy` で対象の 13 個を確かめてから、`terraform -chdir=infra destroy` を実行した。
- 結果:
  ```text
  Destroy complete! Resources: 13 destroyed.
  ```
- 削除のあとの確認: 15 と同じ一覧とタグの検索で調べた。Gateway、ポリシーエンジン、ワークロード ID、Lambda の関数、IAM ロール、ロググループ、`Project=handson004` のタグの付いたリソースは、どれも 0 件だった。
- 29 から 32 で送った要求は 133 件（7、22、22、7、14、14、43、4）。このうち 3 件は、セッション ID の形式の誤りで HTTP 400 が返った。認可の判定は、残りの 130 件として数えた（この分は、メトリクスでは確かめていない）。許可は 92 件で、Lambda のロググループの `START RequestId` の行も 92 行だった。
- 26 と合わせた計算:

  | 対象 | 数 | 単価 | 金額 |
  | --- | --- | --- | --- |
  | Gateway の呼び出し | 420 | 0.005 USD / 1,000 回 | 0.0021 USD |
  | 認可の判定 | 408 | 0.000025 USD / 回 | 0.0102 USD |
  | 合計 | | | 約 0.01 USD |

- Lambda の実行は、26 の約 200 回に、今回の 92 回を足して、約 300 回。
