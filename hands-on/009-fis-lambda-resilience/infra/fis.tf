# FIS の実験テンプレートと、実験を止めるアラーム、FIS が使う IAM ロールを作る。

# ---------- 実験を止めるアラーム ----------

# 備えを比べる実験で使う。対策のない商品ページはわざと失敗させるため、エラーの件数では止めない。
# 代わりに、同時実行の上限に達したら止める（上限は、同じアカウントのほかの関数と共有しているため）。
resource "aws_cloudwatch_metric_alarm" "throttles" {
  alarm_name          = "${var.name_prefix}-throttles"
  alarm_description   = "2 つの関数のどちらかで、スロットリングが起きた"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  evaluation_periods  = 1
  # 呼び出しがない時間は、正常とみなす。
  treat_missing_data = "notBreaching"

  # 2 つの関数のスロットリングの件数を足す。
  metric_query {
    id          = "total"
    expression  = "page + recommend"
    label       = "Throttles"
    return_data = true
  }

  metric_query {
    id = "page"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Throttles"
      dimensions  = { FunctionName = aws_lambda_function.page.function_name }
      period      = 60
      stat        = "Sum"
    }
  }

  metric_query {
    id = "recommend"
    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Throttles"
      dimensions  = { FunctionName = aws_lambda_function.recommend.function_name }
      period      = 60
      stat        = "Sum"
    }
  }
}

# 自動で止まることを確かめる実験で使う。商品ページのエラーが増えたら止める。
resource "aws_cloudwatch_metric_alarm" "page_errors" {
  alarm_name          = "${var.name_prefix}-page-errors"
  alarm_description   = "商品ページのエラーが増えた"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = var.page_error_threshold
  statistic           = "Sum"
  # 1 区間でも件数に達したら、すぐに鳴らす。
  evaluation_periods = 1
  treat_missing_data = "notBreaching"

  # Lambda の標準のメトリクスは 1 分ごとに出る。10 秒ごとに集計するときは、関数が出すカスタムメトリクスを使う。
  namespace   = var.high_resolution_stop ? local.error_metric_namespace : "AWS/Lambda"
  metric_name = var.high_resolution_stop ? "PageErrors" : "Errors"
  dimensions  = var.high_resolution_stop ? {} : { FunctionName = aws_lambda_function.page.function_name }
  period      = var.high_resolution_stop ? 10 : 60
}

# ---------- FIS が使う IAM ロール ----------

# 信頼ポリシー。このアカウントの FIS の実験だけが引き受けられる。
data "aws_iam_policy_document" "fis_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["fis.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:${local.partition}:fis:${var.region}:${local.account_id}:experiment/*"]
    }
  }
}

resource "aws_iam_role" "fis" {
  name               = "${var.name_prefix}-fis"
  assume_role_policy = data.aws_iam_policy_document.fis_assume.json
}

data "aws_iam_policy_document" "fis" {
  # 障害の設定のファイルを書き、終わったら消す。
  statement {
    sid       = "AllowFisToWriteAndDeleteFaultConfigurations"
    effect    = "Allow"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.fis_config.arn}/${local.fis_config_prefix}/*"]
  }

  # おすすめの関数の設定から、障害の設定を置く場所を読む。対象を、この関数だけに絞る。
  statement {
    sid       = "AllowFisToInspectRecommendFunction"
    effect    = "Allow"
    actions   = ["lambda:GetFunction"]
    resources = [aws_lambda_function.recommend.arn]
  }
}

resource "aws_iam_role_policy" "fis" {
  name   = "inject-fault-into-recommend"
  role   = aws_iam_role.fis.id
  policy = data.aws_iam_policy_document.fis.json
}

# ---------- 実験テンプレート ----------

locals {
  # 障害の種類ごとの、アクションの ID と引数。
  faults = {
    # 関数の開始を遅らせる。
    delay = {
      action_id  = "aws:lambda:invocation-add-delay"
      parameters = { startupDelayMilliseconds = tostring(var.delay_milliseconds) }
    }
    # 関数を失敗させる。コードは実行し、結果だけをエラーに変える。
    error = {
      action_id  = "aws:lambda:invocation-error"
      parameters = { preventExecution = "false" }
    }
  }

  # 実験の一覧。percentage は、障害を起こす呼び出しの割合。
  experiments = {
    delay-100  = { fault = "delay", percentage = 100, duration = "PT3M", alarm_arn = aws_cloudwatch_metric_alarm.throttles.arn }
    error-100  = { fault = "error", percentage = 100, duration = "PT2M", alarm_arn = aws_cloudwatch_metric_alarm.throttles.arn }
    delay-50   = { fault = "delay", percentage = 50, duration = "PT3M", alarm_arn = aws_cloudwatch_metric_alarm.throttles.arn }
    error-50   = { fault = "error", percentage = 50, duration = "PT3M", alarm_arn = aws_cloudwatch_metric_alarm.throttles.arn }
    error-stop = { fault = "error", percentage = 100, duration = "PT5M", alarm_arn = aws_cloudwatch_metric_alarm.page_errors.arn }
  }
}

resource "aws_fis_experiment_template" "this" {
  for_each = local.experiments

  description = "${var.name_prefix} ${each.key}"
  role_arn    = aws_iam_role.fis.arn

  # 対象は、おすすめの関数だけ。タグではなく ARN で指定し、ほかの関数が対象に入らないようにする。
  target {
    name           = "recommend"
    resource_type  = "aws:lambda:function"
    resource_arns  = [aws_lambda_function.recommend.arn]
    selection_mode = "ALL"
  }

  action {
    name      = each.value.fault
    action_id = local.faults[each.value.fault].action_id

    target {
      key   = "Functions"
      value = "recommend"
    }

    # 障害の長さと割合に、種類ごとの引数を足す。
    dynamic "parameter" {
      for_each = merge(
        { duration = each.value.duration, invocationPercentage = tostring(each.value.percentage) },
        local.faults[each.value.fault].parameters,
      )
      content {
        key   = parameter.key
        value = parameter.value
      }
    }
  }

  # このアラームが ALARM になったら、FIS が実験を止める。
  stop_condition {
    source = "aws:cloudwatch:alarm"
    value  = each.value.alarm_arn
  }

  tags = {
    Name = "${var.name_prefix}-${each.key}"
  }

  # 権限が付く前に、実験を始められる状態にしない。
  depends_on = [aws_iam_role_policy.fis]
}
