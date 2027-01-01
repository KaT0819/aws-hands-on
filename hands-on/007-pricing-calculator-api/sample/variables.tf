# 見積もりの対象のリージョン。料金の項目名は、このリージョンの接頭辞（USW2-）で始まる。
variable "region" {
  description = "見積もりの対象のリージョン"
  type        = string
  default     = "us-west-2"
}

# リソースの名前の先頭に付ける文字。
variable "name_prefix" {
  description = "リソースの名前の先頭に付ける文字"
  type        = string
  default     = "handson007"
}

# false: ふだんの構成（使った分だけ払うもの）。true: NAT ゲートウェイと RDS を足した変更。
variable "add_nat_and_rds" {
  description = "NAT ゲートウェイと RDS を足すかどうか"
  type        = bool
  default     = false
}

# true: Kinesis のストリームを足した変更。見積もりの対応表にないリソースが、計画に入った場合の例。
variable "add_kinesis" {
  description = "Kinesis のストリームを足すかどうか"
  type        = bool
  default     = false
}
