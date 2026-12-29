# ハンズオン 004 の構成（Gateway、ポリシーエンジン、ポリシー 4 つ、Lambda、IAM ロール）を読み込んで作る。
# 004 と違うのは、名前の接頭辞と、承認のツールの処理だけ。ポリシーは変えない。

terraform {
  required_version = "~> 1.17.0"
}

# 承認のツールに、請求の記録を確かめさせるかどうか。false にすると、004 と同じツール（直す前）になる。
variable "check_claims" {
  description = "承認のツールで、書類、支払い済みかどうか、査定額を確かめるか"
  type        = bool
  default     = true
}

locals {
  # 004 の構成の場所。
  base = "${path.module}/../../004-agentcore-temporal-policy/infra"
}

module "insurance" {
  source = "../../004-agentcore-temporal-policy/infra"

  # Lambda の zip に入れるファイル。004 の関数のコードも、名前を変えて一緒に入れる。
  lambda_files = var.check_claims ? {
    "handler.py"         = "${path.module}/lambda/handler.py"
    "claims.json"        = "${path.module}/lambda/claims.json"
    "insurance_tools.py" = "${local.base}/lambda/handler.py"
  } : {}

  # リソースの名前とタグを、004 で作ったものと区別する。
  name_prefix = "handson005"
}

# 会話を動かすスクリプトに渡す、Gateway の MCP のエンドポイント。
output "gateway_url" {
  description = "Gateway の MCP のエンドポイント"
  value       = module.insurance.gateway_url
}

# Lambda の実行の回数を数えるときに使う、関数の名前。
output "function_name" {
  description = "ツールを模擬する Lambda の関数の名前"
  value       = module.insurance.function_name
}
