# AWS に接続しない。プロバイダーを差し替えて、証跡まわりの設定を確かめる。
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_region" {
    defaults = { region = "us-west-2" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-west-2:123456789012:log-group:mock" }
  }
}

# 2 つのバケットに、別の ARN を返す。同じ値にすると、記録の対象を証跡用のバケットに取り違えても、試験が通ってしまう。
override_resource {
  target = aws_s3_bucket.data
  values = { arn = "arn:aws:s3:::mock-data-bucket" }
}
override_resource {
  target = aws_s3_bucket.trail
  values = { arn = "arn:aws:s3:::mock-trail-bucket" }
}

run "trail_records_only_object_reads_of_the_data_bucket" {
  command = apply

  assert {
    condition     = aws_cloudtrail.data_read.is_multi_region_trail == false
    error_message = "証跡は単一リージョンにする。"
  }
  assert {
    condition     = aws_cloudtrail.data_read.include_global_service_events == false
    error_message = "グローバルサービスのイベントは記録しない。"
  }
  assert {
    condition     = length(aws_cloudtrail.data_read.advanced_event_selector) == 1
    error_message = "セレクターは 1 つだけにする。"
  }
  assert {
    condition = {
      for s in aws_cloudtrail.data_read.advanced_event_selector[0].field_selector :
      s.field => jsonencode({ equals = s.equals, starts_with = s.starts_with })
      } == {
      "eventCategory"  = jsonencode({ equals = ["Data"], starts_with = null })
      "resources.type" = jsonencode({ equals = ["AWS::S3::Object"], starts_with = null })
      "readOnly"       = jsonencode({ equals = ["true"], starts_with = null })
      "resources.ARN"  = jsonencode({ equals = null, starts_with = ["${aws_s3_bucket.data.arn}/"] })
    }
    error_message = "記録するのは、このハンズオンのバケットのオブジェクトの読み取り（データイベント）だけにする。"
  }
  assert {
    condition     = aws_s3_bucket.data.arn != aws_s3_bucket.trail.arn
    error_message = "試験の前提: 2 つのバケットの ARN は、別の値にする。"
  }
  assert {
    condition     = aws_cloudtrail.data_read.cloud_watch_logs_group_arn == "${aws_cloudwatch_log_group.trail.arn}:*"
    error_message = "証跡を、このハンズオンのロググループに送る。"
  }
}

run "log_group_keeps_one_day" {
  command = apply

  assert {
    condition     = aws_cloudwatch_log_group.trail.retention_in_days == 1
    error_message = "ロググループの保持は 1 日にする。"
  }
}

run "trail_bucket_is_private_and_removable" {
  command = apply

  assert {
    condition     = aws_s3_bucket.trail.force_destroy == true
    error_message = "証跡用のバケットは、terraform destroy で中身ごと消せるようにする。"
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.trail.block_public_acls,
      aws_s3_bucket_public_access_block.trail.block_public_policy,
      aws_s3_bucket_public_access_block.trail.ignore_public_acls,
      aws_s3_bucket_public_access_block.trail.restrict_public_buckets,
    ])
    error_message = "証跡用のバケットは、公開アクセスをすべて止める。"
  }
  assert {
    condition = alltrue([
      for s in data.aws_iam_policy_document.trail_bucket.statement :
      anytrue([for c in s.condition : c.variable == "aws:SourceArn" && c.test == "StringEquals" && c.values == tolist(["arn:aws:cloudtrail:us-west-2:123456789012:trail/hands-on-003-agent-identity"])])
    ])
    error_message = "バケットポリシーの文は、すべて aws:SourceArn でこの証跡に絞る。"
  }
}

run "trail_role_is_limited_to_this_trail_and_log_group" {
  command = apply

  assert {
    condition = anytrue([
      for c in data.aws_iam_policy_document.trail_assume_role.statement[0].condition :
      c.variable == "aws:SourceArn" && c.values == tolist(["arn:aws:cloudtrail:us-west-2:123456789012:trail/hands-on-003-agent-identity"])
    ])
    error_message = "信頼ポリシーは、aws:SourceArn でこの証跡に絞る。"
  }
  assert {
    condition     = toset(flatten([for s in data.aws_iam_policy_document.trail_logs.statement : s.actions])) == toset(["logs:CreateLogStream", "logs:PutLogEvents"])
    error_message = "ロールの権限は、logs:CreateLogStream と logs:PutLogEvents だけにする。"
  }
  assert {
    condition = alltrue(flatten([
      for s in data.aws_iam_policy_document.trail_logs.statement :
      [for r in s.resources : startswith(r, "${aws_cloudwatch_log_group.trail.arn}:log-stream:")]
    ]))
    error_message = "ロールの権限の対象は、このロググループのログストリームだけにする。"
  }
}

run "outputs_for_the_search" {
  command = apply

  assert {
    condition     = output.trail_log_group_name == "/aws/cloudtrail/hands-on-003-agent-identity"
    error_message = "検索するロググループの名前を出力する。"
  }
  assert {
    condition     = output.issuer_arn == "arn:aws:iam::123456789012:workload-identity-provider/hands-on-003-agent-identity"
    error_message = "検索文の issuer に使う ARN を出力する。"
  }
}
