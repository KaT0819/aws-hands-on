# Python のスクリプト（identity.py、runtimes.py、invoke.py、cloudtrail.py）は、
# `terraform output -json` でここの値を読む。名前を 2 か所に書かないため。

output "bucket_name" {
  description = "エージェントが読むオブジェクトのあるバケット"
  value       = aws_s3_bucket.data.id
}

output "object_key" {
  description = "エージェントが読むオブジェクトのキー"
  value       = aws_s3_object.report.key
}

output "ecr_repository_url" {
  description = "コンテナイメージの push 先"
  value       = aws_ecr_repository.agent.repository_url
}

output "image_tag" {
  description = "コンテナイメージのタグ"
  value       = var.image_tag
}

output "execution_role_arn" {
  description = "Runtime A と B が共有する実行ロール"
  value       = aws_iam_role.execution.arn
}

output "provider_name" {
  description = "ワークロード ID プロバイダーの名前"
  value       = var.provider_name
}

output "template_name" {
  description = "ワークロード ID テンプレートの名前"
  value       = var.template_name
}

output "runtime_names" {
  description = "Runtime の名前。1 つ目が、読み取りを許可する側"
  value       = [var.runtime_a_name, var.runtime_b_name]
}

output "restrict_to_agent_a" {
  description = "エージェントの ID で絞るバケットポリシーを付けているか"
  value       = var.restrict_to_agent_a
}

output "agent_a_subject_pattern" {
  description = "バケットポリシーが許可する識別子のパターン"
  value       = local.agent_a_subject_pattern
}

# ここから下は、CloudWatch Logs Insights の検索（README の手順 8）で使う値。

output "trail_log_group_name" {
  description = "証跡のイベントが届くロググループ。Logs Insights の検索の対象"
  value       = aws_cloudwatch_log_group.trail.name
}

output "issuer_arn" {
  description = "ワークロード ID プロバイダーの ARN。検索文の userIdentity.onBehalfOf.issuer と比べる値"
  value       = local.issuer_arn
}
