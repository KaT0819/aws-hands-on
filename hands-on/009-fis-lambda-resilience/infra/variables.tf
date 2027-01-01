variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "us-west-2"
}

variable "name_prefix" {
  description = "リソース名の接頭辞"
  type        = string
  default     = "hands-on-009"
}

# 商品ページが、おすすめの関数の応答を待つ時間の上限。障害がないときの応答（約 0.1 秒）の 5 倍にする。
variable "recommend_timeout_seconds" {
  description = "おすすめの関数の応答を待つ時間の上限（秒）"
  type        = number
  default     = 0.5
}

# FIS の拡張が、障害の設定を読みに行く間隔。拡張の既定は 60 秒。
# 短くすると、実験を始めてから障害が効くまでの時間が短くなる。その代わりに、S3 を読む回数が増える。
# 20 秒より短い値は、拡張の検査に通らず、既定の 60 秒に戻される（拡張のログに Validation の行が出るだけで、エラーにはならない）。
variable "slow_poll_seconds" {
  description = "障害を起こしていないときに、FIS の拡張が設定を読みに行く間隔（秒）"
  type        = number
  default     = 20

  validation {
    condition     = var.slow_poll_seconds >= 20
    error_message = "slow_poll_seconds は 20 以上にしてください。20 より短い値は、FIS の拡張が既定の 60 秒に戻します。"
  }
}

# 実験で、おすすめの関数を遅くする時間。
variable "delay_milliseconds" {
  description = "おすすめの関数の開始を遅らせる時間（ミリ秒）"
  type        = number
  default     = 2000
}

# 実験を止めるアラームを、どのメトリクスで鳴らすか。
# false: Lambda の標準のメトリクス（1 分ごと）。true: 商品ページの関数が出すカスタムメトリクス（10 秒ごとに集計）。
variable "high_resolution_stop" {
  description = "実験を止めるアラームに、10 秒単位のカスタムメトリクスを使うか"
  type        = bool
  default     = false
}

# アラームの集計の 1 区間（1 分、または 10 秒）のエラーがこの件数に達したら、実験を止める。
variable "page_error_threshold" {
  description = "実験を止める、商品ページのエラーの件数"
  type        = number
  default     = 5
}
