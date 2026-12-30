# スクリプトに渡す値。環境変数に入れて使う。
output "domain_name" {
  description = "ディストリビューションのドメイン名"
  value       = aws_cloudfront_distribution.this.domain_name
}

output "table_name" {
  description = "契約の状態を置いた DynamoDB のテーブルの名前"
  value       = aws_dynamodb_table.contracts.name
}

output "kvs_arn" {
  description = "契約の状態を置いた KeyValueStore の ARN"
  value       = aws_cloudfront_key_value_store.contracts.arn
}

output "check_function_name" {
  description = "契約を確認する Lambda の関数の名前"
  value       = aws_lambda_function.check.function_name
}

output "check_url" {
  description = "契約を確認する Lambda の関数 URL"
  value       = aws_lambda_function_url.check.function_url
}

output "bucket_domain_name" {
  description = "ページを置いた S3 のバケットのドメイン名"
  value       = aws_s3_bucket.pages.bucket_regional_domain_name
}
