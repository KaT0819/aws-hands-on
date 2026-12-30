# S3、Lambda、DynamoDB を作るリージョン。CloudFront は全世界共通のため、この指定の影響を受けない。
variable "region" {
  description = "S3、Lambda、DynamoDB を作るリージョン"
  type        = string
  default     = "us-west-2"
}

# リソース名の接頭辞。S3 のバケット名にも使うため、英小文字と数字で書く。
variable "name_prefix" {
  description = "リソース名の接頭辞"
  type        = string
  default     = "handson006"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,19}$", var.name_prefix))
    error_message = "name_prefix は、英小文字で始まる 3〜20 文字の英小文字と数字にしてください。"
  }
}

# 契約を確認する Lambda の関数のメモリの量。CPU の割り当ても、この量に比例して増える。
variable "check_memory_mb" {
  description = "契約を確認する Lambda の関数のメモリの量（MB）"
  type        = number
  default     = 512
}

# 確認先のエラーと遅延を試すときだけ true にする。
variable "allow_faults" {
  description = "閲覧者の項目の fault の値に従って、確認先でエラーか遅延を起こすか"
  type        = bool
  default     = false
}

# 確認先が呼び出しを拒否する場合を試すときだけ false にする。
variable "allow_cloudfront_invoke" {
  description = "CloudFront に、確認用の Lambda の関数の呼び出しを許可するか"
  type        = bool
  default     = true
}
