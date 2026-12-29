# リージョン。時系列ポリシーに対応しているリージョンを指定する。
variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "us-west-2"
}

# リソース名の接頭辞。英小文字と数字で書く（Gateway の名前と、ポリシーエンジンの名前の両方に使うため）。
variable "name_prefix" {
  description = "リソース名の接頭辞"
  type        = string
  default     = "handson004"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,19}$", var.name_prefix))
    error_message = "name_prefix は、英小文字で始まる 3〜20 文字の英小文字と数字にしてください。"
  }
}

# 承認を必須にする時系列ポリシーが、さかのぼって履歴を見る時間。
variable "approval_window" {
  description = "承認が有効な時間（Dogwood の within に書く値。例: 1h、5m）"
  type        = string
  default     = "1h"

  validation {
    condition     = can(regex("^[0-9]+[smhd]$", var.approval_window))
    error_message = "approval_window は、整数と単位（s、m、h、d）で書いてください。上限は 24 時間です。"
  }
}

# 「1 回の承認で支払いは 1 回」の forbid を作るかどうか。
# false で適用すると、請求の一致の permit だけが残り、2 回目の支払いが許可される。
# 拒否がどのポリシーによるものかを、この切り替えで切り分ける。
variable "enable_one_time_forbid" {
  description = "同じ承認での 2 回目の支払いを拒否する時系列ポリシーを作るか"
  type        = bool
  default     = true
}

# エージェントに処理させる請求の上限（セント）。次の 2 つのポリシーが、同じ値を使う。
# - permit_approve_claim: 承認額がこの値以下のときだけ、承認を許可する
# - forbid_disburse_over_limit: この値を超える支払いを拒否する
variable "claim_limit_cents" {
  description = "エージェントに処理させる請求の上限（セント）。承認額と、1 回の支払い額の両方に使う"
  type        = number
  default     = 100000
}

# Lambda の zip に入れるファイル。ほかのハンズオンが、この構成のツールの処理だけを差し替えるときに使う。
variable "lambda_files" {
  description = "zip に入れるファイル（zip の中の名前 = PC の中のパス）。空の場合は lambda/handler.py だけを入れる"
  type        = map(string)
  default     = {}

  validation {
    condition     = length(var.lambda_files) == 0 || contains(keys(var.lambda_files), "handler.py")
    error_message = "lambda_files には、handler.py を含めてください（関数の入口のため）。"
  }
}
