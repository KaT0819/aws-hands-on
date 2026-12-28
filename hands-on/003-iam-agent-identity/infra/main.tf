# 実行しているアカウントとリージョンを取得する。アカウント ID をコードに書かないため。
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region

  # エージェントに読ませるオブジェクトのキー。
  object_key = "report.txt"

  # ワークロード ID プロバイダーの ARN。バケットポリシーの aws:OriginIdentity/Issuer と比べる値。
  issuer_arn = "arn:aws:iam::${local.account_id}:workload-identity-provider/${var.provider_name}"

  # Runtime A の識別子のパターン。バケットポリシーの aws:OriginIdentity/Subject と比べる値。
  # 識別子の形式はテンプレートで決まるため、Runtime を作る前に書ける。
  # Runtime ID は「名前-乱数」のため、「名前-*」で、同じ名前で作り直した Runtime にも一致する。
  agent_a_subject_pattern = "spiffe://${local.account_id}.aws.internal/${local.region}/bedrock-agentcore/runtime/${var.runtime_a_name}/${var.runtime_a_name}-*"
}

# ---------------------------------------------------------------------------
# S3: エージェントに読ませるオブジェクトを置くバケット
# ---------------------------------------------------------------------------

# バケット。名前の末尾は Terraform が付ける（アカウント ID を名前に入れないため）。
resource "aws_s3_bucket" "data" {
  bucket_prefix = "${var.name_prefix}-agent-identity-"
  # 片付けの terraform destroy で、中のオブジェクトごと削除できるようにする。
  force_destroy = true
}

# 公開アクセスをすべて止める。
resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# エージェントが読むオブジェクト。暗号化は、S3 の既定（S3 が管理する鍵）を使う。
resource "aws_s3_object" "report" {
  bucket       = aws_s3_bucket.data.id
  key          = local.object_key
  content      = "agent identity hands-on: report for agent A only\n"
  content_type = "text/plain"
}

# ---------------------------------------------------------------------------
# ECR: エージェントのコンテナイメージを置くリポジトリ
# ---------------------------------------------------------------------------

resource "aws_ecr_repository" "agent" {
  name = "${var.name_prefix}-agent-identity"
  # 同じタグの上書きを禁止する。Runtime が参照するイメージが、あとから入れ替わらないようにする。
  image_tag_mutability = "IMMUTABLE"
  # 片付けの terraform destroy で、イメージごと削除できるようにする。
  force_delete = true

  # push のときに、既知の脆弱性を調べる（基本スキャン。追加の料金はかからない）。
  image_scanning_configuration {
    scan_on_push = true
  }
}

# ---------------------------------------------------------------------------
# IAM: Runtime A と B が共有する実行ロール
# ---------------------------------------------------------------------------

# 信頼ポリシー。このアカウントの AgentCore の Runtime だけが、ロールを引き受けられる。
# エージェントの ID を使うために、信頼ポリシーを変える必要はない。
data "aws_iam_policy_document" "assume_role" {
  statement {
    sid     = "AssumeRolePolicy"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }

    # ほかのアカウントの Runtime から、このロールを使われないようにする。
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:bedrock-agentcore:${local.region}:${local.account_id}:*"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${var.name_prefix}-agent-execution"
  description        = "Hands-on 003: execution role shared by AgentCore Runtime A and B"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

# 実行ロールの権限。A と B は同じロールを使うため、ロールの権限だけでは 2 つを見分けられない。
data "aws_iam_policy_document" "execution" {
  # コンテナイメージを取得する。対象は、このハンズオンのリポジトリだけにする。
  statement {
    sid       = "ECRImageAccess"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [aws_ecr_repository.agent.arn]
  }

  # ECR にログインするためのトークンを取得する。このアクションは、リソースを指定できない。
  statement {
    sid       = "ECRTokenAccess"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  # Runtime のロググループを作り、ログを書く。
  statement {
    sid       = "LogGroupAccess"
    actions   = ["logs:DescribeLogStreams", "logs:CreateLogGroup"]
    resources = ["arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/bedrock-agentcore/runtimes/*"]
  }

  statement {
    sid       = "LogGroupList"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["arn:aws:logs:${local.region}:${local.account_id}:log-group:*"]
  }

  statement {
    sid       = "LogStreamAccess"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*"]
  }

  # バケットのオブジェクトを読む。ロールの権限としては、A にも B にも読み取りを許可している。
  statement {
    sid       = "ReadReportObject"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]
  }
}

resource "aws_iam_role_policy" "execution" {
  name   = "${var.name_prefix}-agent-execution"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution.json
}

# ---------------------------------------------------------------------------
# バケットポリシー: 同じ実行ロールのうち、Runtime A の ID が付いた呼び出しだけを許可する
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "bucket" {
  # 許可: 実行ロールの呼び出しのうち、識別子が Runtime A のもので、発行元がこのプロバイダーのもの。
  # 識別子はプロバイダーの中でだけ一意のため、Subject と Issuer の両方を条件にする。
  statement {
    sid       = "AllowAgentA"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]

    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.execution.arn]
    }

    condition {
      test     = "StringLike"
      variable = "aws:OriginIdentity/Subject"
      values   = [local.agent_a_subject_pattern]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:OriginIdentity/Issuer"
      values   = [local.issuer_arn]
    }
  }

  # 拒否: 実行ロールの呼び出しのうち、識別子が Runtime A のものでないもの。
  # ID の付いていない呼び出し（キーが存在しない）も、StringNotLike に一致して拒否される。
  # ロール自身のポリシーが読み取りを許可しているため、Allow だけでは絞れない。Deny が必要になる。
  statement {
    sid       = "DenyRoleWithoutAgentA"
    effect    = "Deny"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]

    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.execution.arn]
    }

    condition {
      test     = "StringNotLike"
      variable = "aws:OriginIdentity/Subject"
      values   = [local.agent_a_subject_pattern]
    }
  }

  # 拒否: 実行ロールの呼び出しのうち、発行元がこのプロバイダーでないもの。
  statement {
    sid       = "DenyRoleWithOtherProvider"
    effect    = "Deny"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]

    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.execution.arn]
    }

    condition {
      test     = "StringNotEquals"
      variable = "aws:OriginIdentity/Issuer"
      values   = [local.issuer_arn]
    }
  }
}

# restrict_to_agent_a が false のときは、バケットポリシーを付けない（ロールの権限だけで判定される状態）。
resource "aws_s3_bucket_policy" "data" {
  count  = var.restrict_to_agent_a ? 1 : 0
  bucket = aws_s3_bucket.data.id
  policy = data.aws_iam_policy_document.bucket.json

  # 公開アクセスの設定を先に済ませる。
  depends_on = [aws_s3_bucket_public_access_block.data]
}
