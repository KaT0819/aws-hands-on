# ふだんの構成: 使った分だけ料金がかかるもの（Lambda、DynamoDB、S3、CloudWatch Logs）。

# Lambda の関数のコードを zip にまとめる。
data "archive_file" "api" {
  type        = "zip"
  source_file = "${path.module}/lambda/handler.py"
  output_path = "${path.module}/.build/handler.zip"
}

# Lambda だけが引き受けられる IAM ロールの信頼ポリシー。
data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# Lambda の実行ロール。IAM には料金がかからない。
resource "aws_iam_role" "api" {
  name               = "${var.name_prefix}-api"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

# 実行ロールに渡す権限。使う表、バケット、ロググループだけに絞る。
data "aws_iam_policy_document" "api" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.items.arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.files.arn}/*"]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
}

# 上の権限を、実行ロールに付ける。
resource "aws_iam_role_policy" "api" {
  name   = "api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

# Lambda のログの出力先。自動で作らせると保持期間が無期限になるため、先に作る。
resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.name_prefix}-api"
  retention_in_days = 7
}

# Lambda の関数。料金は、リクエスト数と、メモリ × 実行時間で決まる。
resource "aws_lambda_function" "api" {
  function_name    = "${var.name_prefix}-api"
  role             = aws_iam_role.api.arn
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  handler          = "handler.handler"
  runtime          = "python3.15"
  architectures    = ["arm64"]
  memory_size      = 256
  timeout          = 10

  # ロググループを先に作る。
  depends_on = [aws_cloudwatch_log_group.api]
}

# データの置き場所。オンデマンドなので、読み書きの回数と保存量で料金が決まる。
resource "aws_dynamodb_table" "items" {
  name         = "${var.name_prefix}-items"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }
}

# ファイルの置き場所。保存量とリクエスト数で料金が決まる。名前の重複を避けるため、末尾は AWS に付けさせる。
resource "aws_s3_bucket" "files" {
  bucket_prefix = "${var.name_prefix}-files-"
}

# バケットの公開を、すべて止める。この設定に料金はかからない。
resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
