# 契約の状態を確認する Lambda の関数と、状態を置く DynamoDB のテーブル。

data "aws_caller_identity" "current" {}

# 契約の状態。キーは、閲覧者の Cookie の値の SHA-256。
resource "aws_dynamodb_table" "contracts" {
  name         = "${var.name_prefix}-contracts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "viewer"

  attribute {
    name = "viewer"
    type = "S"
  }
}

data "archive_file" "check" {
  type        = "zip"
  source_dir  = "${path.module}/lambda"
  excludes    = ["__pycache__/**"]
  output_path = "${path.module}/.build/check.zip"
}

# Lambda が使う IAM ロール。
data "aws_iam_policy_document" "check_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }

    # 同じアカウントの、この名前の関数からだけ使えるようにする。
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = ["arn:aws:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:${local.check_function_name}"]
    }
  }
}

resource "aws_iam_role" "check" {
  name               = local.check_function_name
  assume_role_policy = data.aws_iam_policy_document.check_assume.json
}

# 使うテーブルの 1 件の読み取りと、自分のロググループへの書き込みだけを許可する。
data "aws_iam_policy_document" "check" {
  statement {
    actions   = ["dynamodb:GetItem"]
    resources = [aws_dynamodb_table.contracts.arn]
  }

  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.check.arn}:*"]
  }
}

resource "aws_iam_role_policy" "check" {
  name   = "read-contracts"
  role   = aws_iam_role.check.id
  policy = data.aws_iam_policy_document.check.json
}

# 自動で作られると保持期間が無期限になるため、先に作る。
resource "aws_cloudwatch_log_group" "check" {
  name              = "/aws/lambda/${local.check_function_name}"
  retention_in_days = 1
}

resource "aws_lambda_function" "check" {
  function_name    = local.check_function_name
  role             = aws_iam_role.check.arn
  runtime          = "python3.15"
  architectures    = ["arm64"]
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.check.output_path
  source_code_hash = data.archive_file.check.output_base64sha256
  memory_size      = var.check_memory_mb
  timeout          = 5

  environment {
    variables = {
      TABLE_NAME   = aws_dynamodb_table.contracts.name
      ALLOW_FAULTS = tostring(var.allow_faults)
    }
  }

  depends_on = [aws_cloudwatch_log_group.check, aws_iam_role_policy.check]
}

# 関数 URL。AWS_IAM にして、署名のない呼び出しを拒否する。
resource "aws_lambda_function_url" "check" {
  function_name      = aws_lambda_function.check.function_name
  authorization_type = "AWS_IAM"
}

# このディストリビューションにだけ、関数 URL の呼び出しを許可する。
resource "aws_lambda_permission" "check_url" {
  count = var.allow_cloudfront_invoke ? 1 : 0

  statement_id           = "AllowThisDistributionUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.check.function_name
  principal              = "cloudfront.amazonaws.com"
  source_arn             = aws_cloudfront_distribution.this.arn
  function_url_auth_type = "AWS_IAM"
}

# 関数 URL の呼び出しには、lambda:InvokeFunction の許可も要る。関数 URL を通した呼び出しに限る。
resource "aws_lambda_permission" "check_invoke" {
  count = var.allow_cloudfront_invoke ? 1 : 0

  statement_id             = "AllowThisDistributionInvoke"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.check.function_name
  principal                = "cloudfront.amazonaws.com"
  source_arn               = aws_cloudfront_distribution.this.arn
  invoked_via_function_url = true
}
