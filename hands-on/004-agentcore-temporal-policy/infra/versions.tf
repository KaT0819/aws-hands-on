# Terraform と、使うプロバイダーの版を固定する。
terraform {
  required_version = "~> 1.17.0"

  required_providers {
    # Gateway、ターゲット、ポリシーエンジン、Cedar のポリシー、Lambda、IAM を作る。
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    # 時系列ポリシー（definition.policy.statement）を作る。aws プロバイダーのポリシーは cedar だけを受け付けるため。
    awscc = {
      source  = "hashicorp/awscc"
      version = "~> 1.112"
    }
    # Lambda の関数のコードを zip にまとめる。
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

# リージョンは変数で受け取る。認証情報は、環境変数 AWS_PROFILE から読む。
provider "aws" {
  region = var.region

  # このハンズオンで作ったリソースを、タグで見分けられるようにする。
  default_tags {
    tags = {
      Project = var.name_prefix
    }
  }
}

# awscc も同じリージョンを使う。
provider "awscc" {
  region = var.region
}
