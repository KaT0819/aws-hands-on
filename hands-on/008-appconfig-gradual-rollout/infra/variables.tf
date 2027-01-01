variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  description = "リソース名の先頭に付ける文字"
  type        = string
  default     = "hands-on-008"
}

# ---------- アラームの条件 ----------

# 何分続けてエラーが出たらアラームにするか。CloudWatch の推奨（Lambda の Errors）は 3。
variable "alarm_periods" {
  description = "アラームにするまでの、エラーが続いた分数（60 秒の区間の数）"
  type        = number
  default     = 1

  validation {
    condition     = var.alarm_periods >= 1 && floor(var.alarm_periods) == var.alarm_periods
    error_message = "alarm_periods は、1 以上の整数にしてください。"
  }
}

# データがない区間の扱い。CloudWatch の既定は missing で、すべて欠けると INSUFFICIENT_DATA になる。
variable "alarm_missing_data" {
  description = "データがない区間の扱い（missing、notBreaching、breaching、ignore）"
  type        = string
  default     = "notBreaching"

  validation {
    condition     = contains(["missing", "notBreaching", "breaching", "ignore"], var.alarm_missing_data)
    error_message = "alarm_missing_data は、missing、notBreaching、breaching、ignore のどれかにしてください。"
  }
}

# ---------- 設定の取得 ----------

# AppConfig Agent が、新しい設定を問い合わせる間隔。Agent の既定は 45 秒。
variable "poll_interval_seconds" {
  description = "AppConfig Agent が設定を問い合わせる間隔（秒）"
  type        = number
  default     = 15
}

# ---------- 公開の戦略 ----------

# 100% に達するまでの時間。短い時間で試すための値で、本番ではもっと長くする。
variable "gradual_minutes" {
  description = "少しずつ公開する戦略で、100% に達するまでの分数"
  type        = number
  default     = 10
}

# 100% に達したあとに、アラームを見張る時間。
variable "gradual_bake_minutes" {
  description = "少しずつ公開する戦略で、100% に達したあとに見張る分数"
  type        = number
  default     = 5
}
