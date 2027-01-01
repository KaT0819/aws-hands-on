# run_experiment.py に渡す値。
output "page_function_name" {
  description = "商品ページの関数の名前"
  value       = aws_lambda_function.page.function_name
}

output "recommend_function_arn" {
  description = "おすすめの関数の ARN（実験の対象が、この関数だけかを確かめるのに使う）"
  value       = aws_lambda_function.recommend.arn
}

output "slow_poll_seconds" {
  description = "FIS の拡張が、設定を読みに行く間隔（秒）"
  value       = var.slow_poll_seconds
}

output "experiments" {
  description = "実験の名前ごとの、テンプレートの ID と、起こす遅延の秒数"
  value = {
    for name, experiment in local.experiments : name => {
      template_id   = aws_fis_experiment_template.this[name].id
      delay_seconds = experiment.fault == "delay" ? var.delay_milliseconds / 1000 : 0
    }
  }
}
