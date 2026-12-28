# 呼び出しのスクリプトに渡す値。
output "gateway_url" {
  description = "Gateway の MCP のエンドポイント"
  value       = aws_bedrockagentcore_gateway.this.gateway_url
}

output "gateway_id" {
  description = "Gateway の ID"
  value       = aws_bedrockagentcore_gateway.this.gateway_id
}

output "target_name" {
  description = "ターゲットの名前（ツール名の接頭辞）"
  value       = local.target_name
}

output "policy_engine_id" {
  description = "ポリシーエンジンの ID"
  value       = aws_bedrockagentcore_policy_engine.this.policy_engine_id
}

output "function_name" {
  description = "ツールを模擬する Lambda の関数の名前"
  value       = aws_lambda_function.tools.function_name
}

output "claim_limit_cents" {
  description = "エージェントに処理させる請求の上限（セント）"
  value       = var.claim_limit_cents
}
