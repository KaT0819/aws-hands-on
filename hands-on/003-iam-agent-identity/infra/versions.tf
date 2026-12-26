# Terraform 本体と AWS プロバイダーの版を固定する。
terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

# リージョンとプロファイルは、環境変数（AWS_REGION、AWS_PROFILE）から受け取る。
provider "aws" {
  # 作ったリソースを見分けられるように、共通のタグを付ける。
  default_tags {
    tags = {
      Project = "aws-hands-on-003-iam-agent-identity"
    }
  }
}
