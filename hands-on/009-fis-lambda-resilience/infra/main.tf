# 商品ページとおすすめの 2 つの関数と、FIS が障害の設定を渡すための S3 バケットを作る。

# アカウント ID とパーティションは、データソースで受け取る（コードに書かない）。
data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  page_function_name      = "${var.name_prefix}-product-page"
  recommend_function_name = "${var.name_prefix}-recommend"

  # 障害の設定を置くフォルダー。FIS が書き、おすすめの関数に付けた拡張が読む。
  fis_config_prefix = "FisConfigs"

  # 商品ページの関数が出す、カスタムメトリクスの名前空間。
  error_metric_namespace = var.name_prefix
}

# ---------- 障害の設定を渡す S3 バケット ----------

# 名前の後半は、Terraform が重ならない文字列を付ける。
resource "aws_s3_bucket" "fis_config" {
  bucket_prefix = "${var.name_prefix}-fis-config-"
  # 設定のファイルが残っていても、terraform destroy で削除できるようにする。
  force_destroy = true
}

# バケットを公開しない。
resource "aws_s3_bucket_public_access_block" "fis_config" {
  bucket                  = aws_s3_bucket.fis_config.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------- 2 つの関数に共通の設定 ----------

# 信頼ポリシー。Lambda のサービスだけが引き受けられる。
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

# ---------- おすすめの関数（障害を起こす対象） ----------

data "archive_file" "recommend" {
  type        = "zip"
  source_file = "${path.module}/lambda/recommend.py"
  output_path = "${path.module}/.build/recommend.zip"
}

# ロググループを関数より先に作り、保持期間を 1 日にする（自動で作らせると、無期限で残るため）。
resource "aws_cloudwatch_log_group" "recommend" {
  name              = "/aws/lambda/${local.recommend_function_name}"
  retention_in_days = 1
}

resource "aws_iam_role" "recommend" {
  name               = local.recommend_function_name
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "recommend" {
  # 自分のロググループに書く。
  statement {
    sid       = "WriteOwnLogs"
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.recommend.arn}:*"]
  }

  # FIS の拡張が、障害の設定のファイルを探す。
  statement {
    sid       = "AllowListingConfigLocation"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.fis_config.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.fis_config_prefix}/*"]
    }
  }

  # FIS の拡張が、障害の設定のファイルを読む。
  statement {
    sid       = "AllowReadingObjectFromConfigLocation"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.fis_config.arn}/${local.fis_config_prefix}/*"]
  }
}

resource "aws_iam_role_policy" "recommend" {
  name   = "logs-and-fis-config"
  role   = aws_iam_role.recommend.id
  policy = data.aws_iam_policy_document.recommend.json
}

# FIS の拡張（Lambda のレイヤー）の ARN。AWS が公開しているパラメータから、最新の版を読む。
data "aws_ssm_parameter" "fis_extension" {
  name = "/aws/service/fis/lambda-extension/AWS-FIS-extension-arm64/1.x.x"
}

resource "aws_lambda_function" "recommend" {
  function_name    = local.recommend_function_name
  role             = aws_iam_role.recommend.arn
  runtime          = "python3.15"
  architectures    = ["arm64"]
  handler          = "recommend.lambda_handler"
  filename         = data.archive_file.recommend.output_path
  source_code_hash = data.archive_file.recommend.output_base64sha256
  memory_size      = 256
  # 実験で起こす遅延より長くする。短いと、遅いのではなく、タイムアウトの失敗になる。
  timeout = 10

  # FIS の拡張を付ける。
  layers = [data.aws_ssm_parameter.fis_extension.insecure_value]

  environment {
    variables = {
      # 障害の設定を置く場所。
      AWS_FIS_CONFIGURATION_LOCATION = "${aws_s3_bucket.fis_config.arn}/${local.fis_config_prefix}/"
      # 関数の呼び出しを、FIS の拡張を通して受け取るようにする。
      AWS_LAMBDA_EXEC_WRAPPER = "/opt/aws-fis/bootstrap"
      # 障害を起こしていないときに、設定を読みに行く間隔。
      AWS_FIS_SLOW_POLL_INTERVAL_SECONDS = tostring(var.slow_poll_seconds)
    }
  }

  depends_on = [aws_cloudwatch_log_group.recommend, aws_iam_role_policy.recommend]
}

# ---------- 商品ページの関数 ----------

data "archive_file" "page" {
  type        = "zip"
  source_file = "${path.module}/lambda/product_page.py"
  output_path = "${path.module}/.build/product_page.zip"
}

resource "aws_cloudwatch_log_group" "page" {
  name              = "/aws/lambda/${local.page_function_name}"
  retention_in_days = 1
}

resource "aws_iam_role" "page" {
  name               = local.page_function_name
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "page" {
  # 自分のロググループに書く。
  statement {
    sid       = "WriteOwnLogs"
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.page.arn}:*"]
  }

  # おすすめの関数だけを呼べるようにする。
  statement {
    sid       = "InvokeRecommend"
    effect    = "Allow"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.recommend.arn]
  }
}

resource "aws_iam_role_policy" "page" {
  name   = "logs-and-invoke-recommend"
  role   = aws_iam_role.page.id
  policy = data.aws_iam_policy_document.page.json
}

resource "aws_lambda_function" "page" {
  function_name    = local.page_function_name
  role             = aws_iam_role.page.arn
  runtime          = "python3.15"
  architectures    = ["arm64"]
  handler          = "product_page.lambda_handler"
  filename         = data.archive_file.page.output_path
  source_code_hash = data.archive_file.page.output_base64sha256
  # SDK の読み込みと通信の準備が、測る時間に大きく影響しないようにする。
  memory_size = 512
  timeout     = 10

  environment {
    variables = {
      RECOMMEND_FUNCTION_NAME   = aws_lambda_function.recommend.function_name
      RECOMMEND_TIMEOUT_SECONDS = tostring(var.recommend_timeout_seconds)
      # 10 秒単位のエラーのメトリクスを出す名前空間。使わないときは空にして、メトリクスを出さない。
      ERROR_METRIC_NAMESPACE = var.high_resolution_stop ? local.error_metric_namespace : ""
    }
  }

  depends_on = [aws_cloudwatch_log_group.page, aws_iam_role_policy.page]
}
