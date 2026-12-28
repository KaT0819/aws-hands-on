# S3 の読み取り（GetObject）を、どのエージェントが行ったかログで確かめるためのリソース。
# GetObject はデータイベントで、CloudTrail のイベント履歴には出ない。
# 証跡で記録して CloudWatch Logs に送り、CloudWatch Logs Insights で検索する。

locals {
  # 証跡の名前。
  trail_name = "${var.name_prefix}-agent-identity"

  # 証跡の ARN。バケットポリシーと信頼ポリシーの aws:SourceArn と比べる値。
  # 証跡を作る前にポリシーを書く必要があるため、名前から組み立てる。
  trail_arn = "arn:aws:cloudtrail:${local.region}:${local.account_id}:trail/${local.trail_name}"

  # CloudTrail が作るログストリームの名前の先頭の部分（<アカウント ID>_CloudTrail_<リージョン>）。
  trail_log_stream_prefix = "${local.account_id}_CloudTrail_${local.region}"
}

# ---------------------------------------------------------------------------
# S3: 証跡のログファイルの配信先（証跡には、S3 の配信先が必ず要る）
# ---------------------------------------------------------------------------

# 証跡用のバケット。エージェントが読むバケットとは分ける。
resource "aws_s3_bucket" "trail" {
  bucket_prefix = "${var.name_prefix}-trail-"
  # 片付けの terraform destroy で、配信されたログファイルごと削除できるようにする。
  force_destroy = true
}

# 公開アクセスをすべて止める。
resource "aws_s3_bucket_public_access_block" "trail" {
  bucket                  = aws_s3_bucket.trail.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# CloudTrail がログファイルを書くためのバケットポリシー。文は 2 つとも、この証跡からの要求だけに絞る。
data "aws_iam_policy_document" "trail_bucket" {
  # CloudTrail は、書く前にバケットの ACL を確かめる。
  statement {
    sid       = "AWSCloudTrailAclCheck"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.trail.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  # ログファイルの書き込み。置き場所は AWSLogs/<アカウント ID>/ の下に決まっている。
  statement {
    sid       = "AWSCloudTrailWrite"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail.arn}/AWSLogs/${local.account_id}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    # バケットの所有者がログファイルを読めるように、CloudTrail はこの ACL を付けて書く。
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }
}

resource "aws_s3_bucket_policy" "trail" {
  bucket = aws_s3_bucket.trail.id
  policy = data.aws_iam_policy_document.trail_bucket.json

  # 公開アクセスの設定を先に済ませる。
  depends_on = [aws_s3_bucket_public_access_block.trail]
}

# ---------------------------------------------------------------------------
# CloudWatch Logs: 証跡のイベントを受け取り、Logs Insights で検索するロググループ
# ---------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "trail" {
  name = "/aws/cloudtrail/${local.trail_name}"
  # 確認が済めば要らないログのため、保持は最短の 1 日にする。
  retention_in_days = 1
}

# ---------------------------------------------------------------------------
# IAM: CloudTrail が、ロググループにイベントを書くときに引き受けるロール
# ---------------------------------------------------------------------------

# 信頼ポリシー。この証跡のための CloudTrail だけが、ロールを引き受けられる。
data "aws_iam_policy_document" "trail_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }
}

resource "aws_iam_role" "trail" {
  name               = "${var.name_prefix}-trail-to-logs"
  description        = "Hands-on 003: lets CloudTrail deliver events to the CloudWatch Logs log group"
  assume_role_policy = data.aws_iam_policy_document.trail_assume_role.json
}

# ロールの権限。このロググループの、CloudTrail のログストリームの作成と書き込みだけにする。
data "aws_iam_policy_document" "trail_logs" {
  statement {
    sid       = "AWSCloudTrailCreateLogStream"
    actions   = ["logs:CreateLogStream"]
    resources = ["${aws_cloudwatch_log_group.trail.arn}:log-stream:${local.trail_log_stream_prefix}*"]
  }

  statement {
    sid       = "AWSCloudTrailPutLogEvents"
    actions   = ["logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.trail.arn}:log-stream:${local.trail_log_stream_prefix}*"]
  }
}

resource "aws_iam_role_policy" "trail" {
  name   = "${var.name_prefix}-trail-to-logs"
  role   = aws_iam_role.trail.id
  policy = data.aws_iam_policy_document.trail_logs.json
}

# ---------------------------------------------------------------------------
# CloudTrail: エージェントが読むバケットの、オブジェクトの読み取りだけを記録する証跡
# ---------------------------------------------------------------------------

resource "aws_cloudtrail" "data_read" {
  name           = local.trail_name
  s3_bucket_name = aws_s3_bucket.trail.id

  # このリージョンのイベントだけを記録する。
  is_multi_region_trail = false
  # IAM などのグローバルサービスのイベントは記録しない。
  include_global_service_events = false

  # イベントの送り先のロググループと、書き込みに使うロール。ロググループの ARN は、末尾に :* を付けて渡す。
  cloud_watch_logs_group_arn = "${aws_cloudwatch_log_group.trail.arn}:*"
  cloud_watch_logs_role_arn  = aws_iam_role.trail.arn

  # 記録するイベントを 1 つのセレクターで決める。管理イベントのセレクターは書かないため、管理イベントは記録されない。
  advanced_event_selector {
    name = "Read events for objects in the hands-on bucket"

    # データイベントだけ。
    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }

    # S3 のオブジェクトに対する操作だけ。
    field_selector {
      field  = "resources.type"
      equals = ["AWS::S3::Object"]
    }

    # 読み取り（GetObject など）だけ。書き込みは記録しない。
    field_selector {
      field  = "readOnly"
      equals = ["true"]
    }

    # エージェントが読むバケットのオブジェクトだけ。ほかのバケットは記録しない。
    field_selector {
      field       = "resources.ARN"
      starts_with = ["${aws_s3_bucket.data.arn}/"]
    }
  }

  # 証跡を作るとき、CloudTrail はバケットとロググループに書けることを確かめる。ポリシーを先に付けておく。
  depends_on = [aws_s3_bucket_policy.trail, aws_iam_role_policy.trail]
}
