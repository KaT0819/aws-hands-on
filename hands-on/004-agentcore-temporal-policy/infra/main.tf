# 保険金の承認と支払いのツールを持つ Gateway と、時系列ポリシーを含むポリシーエンジンを作る。

# アカウント ID とパーティションは、データソースで受け取る（コードに書かない）。
data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  # リソースの名前。Gateway はハイフン、ポリシーエンジンはアンダースコアを使う（名前に使える文字が違うため）。
  gateway_name       = "${var.name_prefix}-insurance-gw"
  policy_engine_name = "${var.name_prefix}_insurance_pe"
  function_name      = "${var.name_prefix}-insurance-tools"
  # ターゲットの名前。ポリシーの中の操作の名前（InsuranceAPI___approve_claim など）の前半になる。
  target_name = "InsuranceAPI"

  # AgentCore の ARN の共通部分。
  agentcore_arn_prefix = "arn:${local.partition}:bedrock-agentcore:${var.region}:${local.account_id}"

  # ポリシーの文に埋め込む値。
  policy_vars = {
    gateway_arn = aws_bedrockagentcore_gateway.this.gateway_arn
    target_name = local.target_name
    window      = var.approval_window
    limit_cents = var.claim_limit_cents
  }
}

# ---------- Lambda（ツールの模擬） ----------

# 関数のコードを zip にまとめる。
data "archive_file" "tools" {
  type = "zip"
  # 既定では、このハンズオンの関数のコードだけを入れる。
  source_file = length(var.lambda_files) == 0 ? "${path.module}/lambda/handler.py" : null
  output_path = "${path.module}/.build/handler.zip"

  # ほかのハンズオンから読み込むときは、指定されたファイルを入れる。
  dynamic "source" {
    for_each = var.lambda_files
    content {
      filename = source.key
      content  = file(source.value)
    }
  }
}

# Lambda がログを書くロググループ。関数より先に作り、保持期間を 1 日にする（自動で作らせると、無期限で残るため）。
resource "aws_cloudwatch_log_group" "tools" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 1
}

# Lambda の実行ロールの信頼ポリシー。Lambda のサービスだけが引き受けられる。
data "aws_iam_policy_document" "lambda_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.name_prefix}-insurance-tools-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# Lambda の権限。上のロググループへの書き込みだけを許可する。
data "aws_iam_policy_document" "lambda_logs" {
  statement {
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.tools.arn}:*"]
  }
}

resource "aws_iam_role_policy" "lambda_logs" {
  name   = "write-own-log-group"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda_logs.json
}

# ツールを模擬する関数。VPC には入れず、外部にも接続しない。
resource "aws_lambda_function" "tools" {
  function_name    = local.function_name
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.15"
  architectures    = ["arm64"]
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.tools.output_path
  source_code_hash = data.archive_file.tools.output_base64sha256
  # 入力を確かめて返すだけのため、最小のメモリと短いタイムアウトにする。
  memory_size = 128
  timeout     = 5

  # ロググループと権限ができてから関数を作る。
  depends_on = [aws_cloudwatch_log_group.tools, aws_iam_role_policy.lambda_logs]
}

# ---------- Gateway の実行ロール ----------

# 信頼ポリシー。このアカウントの AgentCore のリソースからの引き受けだけを許可する。
data "aws_iam_policy_document" "gateway_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["${local.agentcore_arn_prefix}:*"]
    }
  }
}

resource "aws_iam_role" "gateway" {
  name               = "${var.name_prefix}-insurance-gw"
  assume_role_policy = data.aws_iam_policy_document.gateway_assume.json
}

# Gateway の権限。Gateway の ID は作成後に決まるため、名前の接頭辞で範囲を絞る。
data "aws_iam_policy_document" "gateway" {
  # ターゲットの Lambda を呼ぶ。
  statement {
    sid       = "InvokeToolFunction"
    effect    = "Allow"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.tools.arn]
  }

  # ポリシーエンジンの設定を読む。
  statement {
    sid       = "PolicyEngineConfiguration"
    effect    = "Allow"
    actions   = ["bedrock-agentcore:GetPolicyEngine"]
    resources = [aws_bedrockagentcore_policy_engine.this.policy_engine_arn]
  }

  # ポリシーで、要求の許可と拒否を判定する。ポリシーエンジンと Gateway の両方をリソースに含める必要がある。
  statement {
    sid     = "PolicyEngineAuthorization"
    effect  = "Allow"
    actions = ["bedrock-agentcore:AuthorizeAction", "bedrock-agentcore:PartiallyAuthorizeActions"]
    resources = [
      aws_bedrockagentcore_policy_engine.this.policy_engine_arn,
      "${local.agentcore_arn_prefix}:gateway/${local.gateway_name}-*",
    ]
  }

  # 時系列ポリシーに必要な権限。Gateway が、セッションと呼び出し元を結び付けるトークン（WAT）を取得する。
  statement {
    sid     = "PolicySessionWorkloadIdentity"
    effect  = "Allow"
    actions = ["bedrock-agentcore:GetWorkloadAccessToken"]
    resources = [
      "${local.agentcore_arn_prefix}:workload-identity-directory/default",
      "${local.agentcore_arn_prefix}:workload-identity-directory/default/workload-identity/${local.gateway_name}-*",
    ]
  }
}

resource "aws_iam_role_policy" "gateway" {
  name   = "gateway-policy-and-target"
  role   = aws_iam_role.gateway.id
  policy = data.aws_iam_policy_document.gateway.json
}

# ---------- ポリシーエンジン、Gateway、ターゲット ----------

# ポリシーの入れ物。暗号化の鍵を指定しない（AWS が所有する鍵で暗号化される）。
resource "aws_bedrockagentcore_policy_engine" "this" {
  name        = local.policy_engine_name
  description = "Hands-on 004: temporal policies for insurance claim tools"
}

# Gateway。受信の認証は IAM（SigV4）にし、ポリシーエンジンを ENFORCE で結び付ける。
resource "aws_bedrockagentcore_gateway" "this" {
  name        = local.gateway_name
  description = "Hands-on 004: insurance claim tools guarded by temporal policies"
  role_arn    = aws_iam_role.gateway.arn

  # 呼び出し元を IAM で認証する。セッションは、呼び出し元の ID と結び付けられる。
  authorizer_type = "AWS_IAM"
  protocol_type   = "MCP"
  # エラーの詳細を応答に含める（拒否の理由を読むため）。
  exception_level = "DEBUG"

  # ENFORCE は、ポリシーの判定のとおりに許可と拒否を行う。LOG_ONLY は、判定を記録するだけで拒否しない。
  policy_engine_configuration {
    arn  = aws_bedrockagentcore_policy_engine.this.policy_engine_arn
    mode = "ENFORCE"
  }

  # ロールの権限が付いてから Gateway を作る（権限がないと、ポリシーエンジンの結び付けに失敗する）。
  depends_on = [aws_iam_role_policy.gateway]
}

# Lambda をツールとして公開するターゲット。
resource "aws_bedrockagentcore_gateway_target" "insurance" {
  name               = local.target_name
  gateway_identifier = aws_bedrockagentcore_gateway.this.gateway_id
  description        = "Mock insurance tools (approve_claim, disburse_payment)"

  # Lambda は、Gateway の実行ロールで呼ぶ。
  credential_provider_configuration {
    gateway_iam_role {}
  }

  target_configuration {
    mcp {
      lambda {
        lambda_arn = aws_lambda_function.tools.arn

        # ツールの定義。tool_schema は 1 つで、その中に inline_payload をツールごとに並べる。
        tool_schema {
          # 承認のツール。出力スキーマを宣言することで、ポリシーから output.claimId と output.approved を参照できる。
          inline_payload {
            name        = "approve_claim"
            description = "Approve a filed claim."

            input_schema {
              type = "object"

              property {
                name        = "claimId"
                type        = "string"
                description = "The claim identifier"
                required    = true
              }
              property {
                name        = "approved"
                type        = "boolean"
                description = "Whether the claim is approved"
                required    = true
              }
              property {
                name        = "approvedAmountCents"
                type        = "integer"
                description = "Approved amount, in cents"
                required    = true
              }
            }

            output_schema {
              type = "object"

              property {
                name     = "claimId"
                type     = "string"
                required = true
              }
              property {
                name     = "approved"
                type     = "boolean"
                required = true
              }
              property {
                name     = "approvedAmountCents"
                type     = "integer"
                required = true
              }
            }
          }

          # 支払いのツール。金額は整数（セント）で受け取る（時系列の条件での大小の比較と合計には、整数が必要なため）。
          inline_payload {
            name        = "disburse_payment"
            description = "Disburse payment for an approved claim."

            input_schema {
              type = "object"

              property {
                name        = "claimId"
                type        = "string"
                description = "The claim identifier"
                required    = true
              }
              property {
                name        = "amountCents"
                type        = "integer"
                description = "Amount to disburse, in cents"
                required    = true
              }
            }

            output_schema {
              type = "object"

              property {
                name     = "claimId"
                type     = "string"
                required = true
              }
              property {
                name     = "status"
                type     = "string"
                required = true
              }
              property {
                name     = "amountCents"
                type     = "integer"
                required = true
              }
            }
          }
        }
      }
    }
  }
}

# ---------- ポリシー ----------
# ポリシーの作成では、文の中の操作の名前が Gateway のツールと照合される。そのため、ターゲットのあとに作る。

# 1. 承認額が上限以下のときだけ、承認を許可する（Cedar。決まり 1）。
resource "aws_bedrockagentcore_policy" "permit_approve_claim" {
  name             = "permit_approve_claim"
  policy_engine_id = aws_bedrockagentcore_policy_engine.this.policy_engine_id
  description      = "Allow approve_claim only when the approved amount is within the limit"
  # validation_mode は指定しない。既定の FAIL_ON_ANY_FINDINGS のまま、検証の指摘が 1 件でもあれば作成に失敗する。
  # 条件のない permit は「Overly Permissive」と指摘されるため、金額の条件で対象を絞っている。

  definition {
    cedar {
      statement = templatefile("${path.module}/policies/permit_approve_claim.cedar.tftpl", local.policy_vars)
    }
  }

  depends_on = [aws_bedrockagentcore_gateway_target.insurance]
}

# 2. 上限を超える支払いを拒否する（Cedar。要求 1 件だけを見る。決まり 1）。
resource "aws_bedrockagentcore_policy" "forbid_disburse_over_limit" {
  name             = "forbid_disburse_over_limit"
  policy_engine_id = aws_bedrockagentcore_policy_engine.this.policy_engine_id
  description      = "Deny a single disbursement above the limit (stateless Cedar condition)"

  definition {
    cedar {
      statement = templatefile("${path.module}/policies/forbid_disburse_over_limit.cedar.tftpl", local.policy_vars)
    }
  }

  # 支払いの permit よりあとに作る。permit がない状態で forbid を作ると、
  # 「支払いの要求がすべて拒否される」（Overly Restrictive）と指摘され、作成に失敗する。
  depends_on = [awscc_bedrockagentcore_policy.permit_disburse_approved_claim]
}

# 3. 同じ請求が承認されている場合だけ、支払いを許可する（時系列。決まり 2）。
resource "awscc_bedrockagentcore_policy" "permit_disburse_approved_claim" {
  name             = "permit_disburse_approved_claim"
  policy_engine_id = aws_bedrockagentcore_policy_engine.this.policy_engine_id
  description      = "Allow disburse_payment only after approve_claim for the same claim in the session"
  validation_mode  = "FAIL_ON_ANY_FINDINGS"

  definition = {
    policy = {
      statement = templatefile("${path.module}/policies/permit_disburse_approved_claim.dw.tftpl", local.policy_vars)
    }
  }

  depends_on = [aws_bedrockagentcore_gateway_target.insurance]
}

# 4. 支払いのあと、承認し直すまで次の支払いを拒否する（時系列。決まり 3）。変数で作成を切り替える。
resource "awscc_bedrockagentcore_policy" "forbid_disburse_after_payout" {
  count = var.enable_one_time_forbid ? 1 : 0

  name             = "forbid_disburse_after_payout"
  policy_engine_id = aws_bedrockagentcore_policy_engine.this.policy_engine_id
  description      = "Deny a second disburse_payment for the same claim until it is approved again"
  validation_mode  = "FAIL_ON_ANY_FINDINGS"

  definition = {
    policy = {
      statement = templatefile("${path.module}/policies/forbid_disburse_after_payout.dw.tftpl", local.policy_vars)
    }
  }

  # 同じポリシーエンジンへの作成を 1 件ずつにする。
  depends_on = [awscc_bedrockagentcore_policy.permit_disburse_approved_claim]
}
