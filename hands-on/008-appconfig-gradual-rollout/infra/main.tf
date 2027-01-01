# 注文を計算する Lambda の関数と、その新機能を切り替える AppConfig のフラグ、切り戻しのきっかけになるアラームを作る。

# アカウント ID は、データソースで受け取る（コードに書かない）。
data "aws_caller_identity" "current" {}

locals {
  account_id    = data.aws_caller_identity.current.account_id
  function_name = "${var.name_prefix}-order"
  alarm_name    = "${var.name_prefix}-order-errors"
  # AppConfig の名前。関数は、この 3 つの名前で設定を受け取る。
  application_name = "${var.name_prefix}-shop"
  environment_name = "prod"
  profile_name     = "order-flags"

  # フラグの定義。3 つの版で共通にする。属性は、会員ランクごとの割引率（%）。
  flag_definition = {
    new_discount = {
      name = "new_discount"
      attributes = {
        gold_percent   = { constraints = { type = "number" } }
        silver_percent = { constraints = { type = "number" } }
        # required を付けていないため、値が入っていない設定も作成できる（不具合を残した版を作るため）。
        guest_percent = { constraints = { type = "number" } }
      }
    }
  }

  # フラグの値。版ごとに変える。
  flag_values = {
    # 版 1: 機能をオフにした、公開の前の状態。
    off = { enabled = false }
    # 版 2: ゲストの割引率が入っていない、不具合のある設定。
    buggy = { enabled = true, gold_percent = 15, silver_percent = 10 }
    # 版 3: ゲストの割引率を足した、直した設定。
    fixed = { enabled = true, gold_percent = 15, silver_percent = 10, guest_percent = 5 }
  }
}

# ---------- AppConfig ----------

# 設定をまとめる入れ物。
resource "aws_appconfig_application" "shop" {
  name        = local.application_name
  description = "Hands-on 008: online shop"
}

# 公開の先。見張るアラームは、環境に結び付ける。
resource "aws_appconfig_environment" "prod" {
  name           = local.environment_name
  description    = "Hands-on 008: orders in production"
  application_id = aws_appconfig_application.shop.id

  # 公開の途中と、そのあとの見張りの時間に、このアラームの状態を AppConfig が確かめる。
  monitor {
    alarm_arn      = aws_cloudwatch_metric_alarm.order_errors.arn
    alarm_role_arn = aws_iam_role.appconfig.arn
  }

  # アラームを読む権限が付いてから環境を作る。
  depends_on = [aws_iam_role_policy.appconfig]
}

# フィーチャーフラグの設定プロファイル。設定の本体は AppConfig に保存する（hosted）。
resource "aws_appconfig_configuration_profile" "order_flags" {
  name           = local.profile_name
  description    = "Hands-on 008: feature flags for orders"
  application_id = aws_appconfig_application.shop.id
  location_uri   = "hosted"
  type           = "AWS.AppConfig.FeatureFlags"
}

# 3 つの版の中身を覚えておく、Terraform の中だけのデータ（AWS のリソースは作らない）。
# AppConfig は、フラグの設定に作成日時（_createdAt、_updatedAt）を書き足して保存する。
# そのまま比べると、適用のたびに「中身が違う」と判定されて版が作り直されるため、送った側の中身が変わったときだけ作り直す。
resource "terraform_data" "flag_content" {
  for_each = local.flag_values

  input = jsonencode({
    version = "1", flags = local.flag_definition, values = { new_discount = each.value }
  })
}

# 版 1。版の番号は作った順に付くため、depends_on で順番を決める。
resource "aws_appconfig_hosted_configuration_version" "off" {
  application_id           = aws_appconfig_application.shop.id
  configuration_profile_id = aws_appconfig_configuration_profile.order_flags.configuration_profile_id
  description              = "new_discount is off"
  content_type             = "application/json"
  content                  = terraform_data.flag_content["off"].input

  lifecycle {
    # 書き足された日時との違いは無視し、送った中身が変わったときだけ作り直す。
    ignore_changes       = [content]
    replace_triggered_by = [terraform_data.flag_content["off"]]
  }
}

# 版 2。不具合のある設定。
resource "aws_appconfig_hosted_configuration_version" "buggy" {
  application_id           = aws_appconfig_application.shop.id
  configuration_profile_id = aws_appconfig_configuration_profile.order_flags.configuration_profile_id
  description              = "new_discount is on, guest_percent is missing"
  content_type             = "application/json"
  content                  = terraform_data.flag_content["buggy"].input

  lifecycle {
    # 書き足された日時との違いは無視し、送った中身が変わったときだけ作り直す。
    ignore_changes       = [content]
    replace_triggered_by = [terraform_data.flag_content["buggy"]]
  }

  depends_on = [aws_appconfig_hosted_configuration_version.off]
}

# 版 3。直した設定。
resource "aws_appconfig_hosted_configuration_version" "fixed" {
  application_id           = aws_appconfig_application.shop.id
  configuration_profile_id = aws_appconfig_configuration_profile.order_flags.configuration_profile_id
  description              = "new_discount is on, guest_percent is set"
  content_type             = "application/json"
  content                  = terraform_data.flag_content["fixed"].input

  lifecycle {
    # 書き足された日時との違いは無視し、送った中身が変わったときだけ作り直す。
    ignore_changes       = [content]
    replace_triggered_by = [terraform_data.flag_content["fixed"]]
  }

  depends_on = [aws_appconfig_hosted_configuration_version.buggy]
}

# 少しずつ公開する戦略。AWS が推奨する Canary10Percent20Minutes と同じ増やし方（10% から倍ずつ）で、時間だけを短くする。
resource "aws_appconfig_deployment_strategy" "gradual" {
  name                           = "${var.name_prefix}-gradual"
  description                    = "Hands-on 008: exponential 10 percent, short duration"
  growth_type                    = "EXPONENTIAL"
  growth_factor                  = 10
  deployment_duration_in_minutes = var.gradual_minutes
  final_bake_time_in_minutes     = var.gradual_bake_minutes
  replicate_to                   = "NONE"
}

# すぐに全体へ反映し、見張りの時間を置かない戦略。最初の設定の公開と、試行の間に元の状態へ戻すために使う。
resource "aws_appconfig_deployment_strategy" "instant" {
  name                           = "${var.name_prefix}-instant"
  description                    = "Hands-on 008: reset between measurements"
  growth_type                    = "LINEAR"
  growth_factor                  = 100
  deployment_duration_in_minutes = 0
  final_bake_time_in_minutes     = 0
  replicate_to                   = "NONE"
}

# ---------- CloudWatch のアラームと、AppConfig がそれを読むロール ----------

# 関数のエラーを数えるアラーム。AppConfig は、この状態を見て設定を戻す。
resource "aws_cloudwatch_metric_alarm" "order_errors" {
  alarm_name        = local.alarm_name
  alarm_description = "Hands-on 008: errors of the order function"
  namespace         = "AWS/Lambda"
  metric_name       = "Errors"
  dimensions        = { FunctionName = local.function_name }
  # 60 秒ごとの合計が 0 を超えたら、その区間を異常と数える。
  statistic           = "Sum"
  period              = 60
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  # 異常な区間が alarm_periods 個続いたら ALARM にする。
  evaluation_periods  = var.alarm_periods
  datapoints_to_alarm = var.alarm_periods
  # データがない区間（注文がない時間）の扱い。
  treat_missing_data = var.alarm_missing_data
}

# AppConfig のサービスだけが引き受けられるロール。
data "aws_iam_policy_document" "appconfig_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["appconfig.amazonaws.com"]
    }
    # このアカウントの AppConfig からの引き受けに限る。
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "appconfig" {
  name               = "${var.name_prefix}-appconfig-alarm"
  assume_role_policy = data.aws_iam_policy_document.appconfig_assume.json
}

# 上のアラーム 1 つの状態を読む権限だけを付ける。
data "aws_iam_policy_document" "appconfig" {
  statement {
    effect    = "Allow"
    actions   = ["cloudwatch:DescribeAlarms"]
    resources = [aws_cloudwatch_metric_alarm.order_errors.arn]
  }
}

resource "aws_iam_role_policy" "appconfig" {
  name   = "describe-order-errors-alarm"
  role   = aws_iam_role.appconfig.id
  policy = data.aws_iam_policy_document.appconfig.json
}

# ---------- Lambda ----------

# AppConfig Agent の Lambda 拡張（AWS が公開しているレイヤー）の、最新の ARN を受け取る。
data "aws_ssm_parameter" "appconfig_extension" {
  name = "/aws/service/aws-appconfig/lambda-extension/arm64/latest"
}

# 関数のコードを zip にまとめる。
data "archive_file" "order" {
  type        = "zip"
  source_file = "${path.module}/lambda/handler.py"
  output_path = "${path.module}/.build/handler.zip"
}

# ロググループ。関数より先に作り、保持期間を 1 日にする（自動で作らせると、無期限で残るため）。
resource "aws_cloudwatch_log_group" "order" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 1
}

# Lambda のサービスだけが引き受けられるロール。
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

resource "aws_iam_role" "order" {
  name               = "${var.name_prefix}-order"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# 関数の権限。ログの書き込みと、このハンズオンの設定の受け取りだけを許可する。
data "aws_iam_policy_document" "order" {
  statement {
    sid       = "WriteOwnLogs"
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.order.arn}:*"]
  }

  # Lambda 拡張は、関数の実行ロールで AppConfig を呼ぶ。
  statement {
    sid     = "ReadOrderFlags"
    effect  = "Allow"
    actions = ["appconfig:StartConfigurationSession", "appconfig:GetLatestConfiguration"]
    resources = [
      "${aws_appconfig_environment.prod.arn}/configuration/${aws_appconfig_configuration_profile.order_flags.configuration_profile_id}",
    ]
  }
}

resource "aws_iam_role_policy" "order" {
  name   = "logs-and-order-flags"
  role   = aws_iam_role.order.id
  policy = data.aws_iam_policy_document.order.json
}

# 注文を計算する関数。公開の URL は作らず、PC から SDK で呼ぶ。
resource "aws_lambda_function" "order" {
  function_name    = local.function_name
  role             = aws_iam_role.order.arn
  runtime          = "python3.15"
  architectures    = ["arm64"]
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.order.output_path
  source_code_hash = data.archive_file.order.output_base64sha256
  # 拡張も関数と同じメモリを使うため、最小の 128 MB より増やす。
  memory_size = 256
  timeout     = 10
  # AppConfig Agent を、関数と同じ実行環境で動かす。
  layers = [nonsensitive(data.aws_ssm_parameter.appconfig_extension.value)]

  environment {
    variables = {
      # 関数が読む、AppConfig の名前。
      APPCONFIG_APPLICATION = local.application_name
      APPCONFIG_ENVIRONMENT = local.environment_name
      APPCONFIG_PROFILE     = local.profile_name
      # Agent が、新しい設定を問い合わせる間隔。
      AWS_APPCONFIG_EXTENSION_POLL_INTERVAL_SECONDS = tostring(var.poll_interval_seconds)
    }
  }

  # ロググループと権限ができてから関数を作る。
  depends_on = [aws_cloudwatch_log_group.order, aws_iam_role_policy.order]
}
