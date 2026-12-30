# 配信するページを置く S3 のバケット。CloudFront からだけ読める。

resource "aws_s3_bucket" "pages" {
  # 後ろに重ならない文字列を付けて、バケット名を決める。
  bucket_prefix = "${var.name_prefix}-pages-"
  # 片付けのときに、中のページごと削除する。
  force_destroy = true
}

# 公開の設定を、すべて禁止する。
resource "aws_s3_bucket_public_access_block" "pages" {
  bucket                  = aws_s3_bucket.pages.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# このディストリビューションからの読み取りだけを許可する。
data "aws_iam_policy_document" "pages" {
  statement {
    sid       = "AllowThisDistribution"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.pages.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    # ほかのディストリビューションからの読み取りを防ぐ。
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.this.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "pages" {
  bucket     = aws_s3_bucket.pages.id
  policy     = data.aws_iam_policy_document.pages.json
  depends_on = [aws_s3_bucket_public_access_block.pages]
}

# 同じ内容のページを、方式ごとのパスに置く。
resource "aws_s3_object" "report" {
  for_each = toset(concat(["open", "fetch"], keys(local.gated_paths)))

  bucket       = aws_s3_bucket.pages.id
  key          = "${each.key}/report.html"
  source       = "${path.module}/pages/report.html"
  source_hash  = filemd5("${path.module}/pages/report.html")
  content_type = "text/html; charset=utf-8"
}
