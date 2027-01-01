# Terraform と、使うプロバイダーの版を固定する。
terraform {
  required_version = "~> 1.17.0"

  required_providers {
    # 見積もりの対象になる AWS のリソースを書くために使う。
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    # Lambda の関数のコードを zip にまとめる。
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.8"
    }
  }
}

# この見本は plan までしか使わない。新しく作るリソースだけの plan は AWS に問い合わせないため、認証情報なしで通る形にする。
provider "aws" {
  region = var.region

  # プロバイダーは、認証情報が 1 つも見つからないと起動の時点で失敗する。そのため、使われないダミーの値を渡す。
  access_key = "dummy"
  secret_key = "dummy"

  # ダミーの認証情報を STS に問い合わせて確かめる処理を省く（省かないと、ここで失敗する）。
  skip_credentials_validation = true
  # アカウント ID の取得を省く（同じ理由。取得には有効な認証情報が必要）。
  skip_requesting_account_id = true
  # EC2 のメタデータから認証情報を探す処理を省く（PC と GitHub Actions では応答がなく、待ち時間になる）。
  skip_metadata_api_check = true
}
