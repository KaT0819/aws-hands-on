# Terraform と、使うプロバイダーの版を固定する。
terraform {
  required_version = "~> 1.17.0"

  required_providers {
    # AppConfig、Lambda、CloudWatch、IAM のリソースを作る。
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
