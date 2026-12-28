# リソースの名前の先頭に付ける語。
variable "name_prefix" {
  description = "S3 バケット、ECR リポジトリ、IAM ロールの名前の先頭に付ける語"
  type        = string
  default     = "hands-on-003"
}

# IAM のワークロード ID プロバイダーの名前。プロバイダー自体は identity.py が作る。
variable "provider_name" {
  description = "ワークロード ID プロバイダーの名前（バケットポリシーの Issuer の条件に使う）"
  type        = string
  default     = "hands-on-003-agent-identity"
}

# ワークロード ID テンプレートの名前。テンプレート自体は identity.py が作る。
variable "template_name" {
  description = "ワークロード ID テンプレートの名前"
  type        = string
  default     = "hands-on-003-agentcore-runtime"
}

# 読み取りを許可する側の Runtime の名前。Runtime 自体は runtimes.py が作る。
variable "runtime_a_name" {
  description = "バケットの読み取りを許可する Runtime の名前（英字で始まる英数字と _。ハイフンは使えない）"
  type        = string
  default     = "handson003_agent_a"

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{0,47}$", var.runtime_a_name))
    error_message = "Runtime の名前は、英字で始まる英数字と _ の 48 文字までにしてください。"
  }
}

# 読み取りを拒否する側の Runtime の名前。実行ロールは A と同じものを使う。
variable "runtime_b_name" {
  description = "バケットの読み取りを許可しない Runtime の名前"
  type        = string
  default     = "handson003_agent_b"

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{0,47}$", var.runtime_b_name))
    error_message = "Runtime の名前は、英字で始まる英数字と _ の 48 文字までにしてください。"
  }

  # A と同じ名前にすると、Runtime が 1 つしか作られず、2 つを見分ける確認ができない。
  validation {
    condition     = var.runtime_b_name != var.runtime_a_name
    error_message = "runtime_b_name は、runtime_a_name と違う名前にしてください。"
  }
}

# コンテナイメージのタグ。リポジトリはタグの上書きを禁止しているため、作り直すときは値を変える。
variable "image_tag" {
  description = "ECR に push するコンテナイメージのタグ"
  type        = string
  default     = "v1"
}

# エージェントの ID で絞るバケットポリシーを付けるかどうか。
variable "restrict_to_agent_a" {
  description = "true のとき、Runtime A の ID が付いた呼び出しだけを許可するバケットポリシーを付ける"
  type        = bool
  default     = true
}
