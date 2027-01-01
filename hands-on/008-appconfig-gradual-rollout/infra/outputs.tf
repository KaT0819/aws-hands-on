# run_rollout.py に渡す値。
output "function_name" {
  description = "注文を計算する関数の名前"
  value       = aws_lambda_function.order.function_name
}

output "alarm_name" {
  description = "切り戻しのきっかけになるアラームの名前"
  value       = aws_cloudwatch_metric_alarm.order_errors.alarm_name
}

output "application_id" {
  description = "AppConfig のアプリケーションの ID"
  value       = aws_appconfig_application.shop.id
}

output "environment_id" {
  description = "AppConfig の環境の ID"
  value       = aws_appconfig_environment.prod.environment_id
}

output "configuration_profile_id" {
  description = "AppConfig の設定プロファイルの ID"
  value       = aws_appconfig_configuration_profile.order_flags.configuration_profile_id
}

output "config_versions" {
  description = "設定の版の番号"
  value = {
    off   = aws_appconfig_hosted_configuration_version.off.version_number
    buggy = aws_appconfig_hosted_configuration_version.buggy.version_number
    fixed = aws_appconfig_hosted_configuration_version.fixed.version_number
  }
}

output "strategies" {
  description = "公開の戦略の ID"
  value = {
    # AWS が用意している、一度に全体へ公開する戦略（10 分間アラームを見張る）。
    "all-at-once" = "AppConfig.AllAtOnce"
    gradual       = aws_appconfig_deployment_strategy.gradual.id
    instant       = aws_appconfig_deployment_strategy.instant.id
  }
}
