# ディストリビューションと、方式ごとの CloudFront Functions の関数。

locals {
  check_function_name = "${var.name_prefix}-contract-check"
  # オリジンの ID。functions/ の中の originId と同じ値にする。
  check_origin_id = "contract-check"
  pages_origin_id = "pages"
  functions_dir   = "${path.module}/../functions"
  pages_js        = file("${local.functions_dir}/pages.js")

  # 関数を付けるパス。/open/ は関数なし、/fetch/ とそのほかのパスは fetch-check.js で確認する。
  gated_paths = {
    kvs           = "KeyValueStore で契約を確認する"
    no-catch      = "失敗への対応がない cf.fetch() の関数（比較用）"
    sample        = "公式のサンプル（オリジンの ID だけを変更）"
    sample-signed = "公式のサンプルに、本文のハッシュ値を足したもの"
  }

  function_code = {
    fetch         = "${file("${local.functions_dir}/fetch-check.js")}\n${local.pages_js}"
    kvs           = "${file("${local.functions_dir}/kvs-check.js")}\n${local.pages_js}"
    no-catch      = "${file("${local.functions_dir}/no-catch.js")}\n${local.pages_js}"
    sample        = file("${local.functions_dir}/official-sample.js")
    sample-signed = file("${local.functions_dir}/official-sample-signed.js")
  }
}

# 契約の状態を置く KeyValueStore。中身は seed.py で入れる。
resource "aws_cloudfront_key_value_store" "contracts" {
  name = "${var.name_prefix}-contracts"
}

resource "aws_cloudfront_function" "gate" {
  for_each = local.function_code

  name    = "${var.name_prefix}-${each.key}"
  comment = each.key == "fetch" ? "cf.fetch() で契約を確認する" : local.gated_paths[each.key]
  # cf.fetch() と KeyValueStore は、ランタイム 2.0 で使える。
  runtime = "cloudfront-js-2.0"
  code    = each.value
  publish = true
  # KeyValueStore を使う関数にだけ関連付ける。
  key_value_store_associations = each.key == "kvs" ? [aws_cloudfront_key_value_store.contracts.arn] : null
}

# S3 へのリクエストに CloudFront が署名する設定。
resource "aws_cloudfront_origin_access_control" "pages" {
  name                              = "${var.name_prefix}-pages"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# Lambda の関数 URL へのリクエストに CloudFront が署名する設定。cf.fetch() の呼び出しにも使われる。
resource "aws_cloudfront_origin_access_control" "check" {
  name                              = "${var.name_prefix}-contract-check"
  origin_access_control_origin_type = "lambda"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# キャッシュのキーに Cookie を入れない。許可した全員が、同じキャッシュを使う。
resource "aws_cloudfront_cache_policy" "pages" {
  name        = "${var.name_prefix}-pages"
  min_ttl     = 1
  default_ttl = 86400
  max_ttl     = 86400

  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_brotli = true
    enable_accept_encoding_gzip   = true

    cookies_config {
      cookie_behavior = "none"
    }
    headers_config {
      header_behavior = "none"
    }
    query_strings_config {
      query_string_behavior = "none"
    }
  }
}

# 閲覧者に返すときに no-store を付ける。CloudFront には残し、ブラウザには残さない。
resource "aws_cloudfront_response_headers_policy" "no_browser_cache" {
  name = "${var.name_prefix}-no-browser-cache"

  custom_headers_config {
    items {
      header   = "Cache-Control"
      value    = "no-store"
      override = true
    }
  }
}

resource "aws_cloudfront_distribution" "this" {
  enabled         = true
  comment         = "${var.name_prefix} contract gate"
  is_ipv6_enabled = true
  http_version    = "http2and3"
  # 日本のエッジを含む料金クラス。
  price_class = "PriceClass_200"

  # ページを置いた S3。
  origin {
    origin_id                = local.pages_origin_id
    domain_name              = aws_s3_bucket.pages.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.pages.id
  }

  # 契約の確認先。どのパスにも割り当てないので、閲覧者からは届かず、関数の cf.fetch() だけが使う。
  origin {
    origin_id                = local.check_origin_id
    domain_name              = trimsuffix(trimprefix(aws_lambda_function_url.check.function_url, "https://"), "/")
    origin_access_control_id = aws_cloudfront_origin_access_control.check.id

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      # 接続を長めに残し、問い合わせのたびに接続し直す回数を減らす。
      origin_keepalive_timeout = 60
    }
  }

  # 既定は「確認する」。パスの設定が漏れても、確認なしで見えることがないようにする。
  default_cache_behavior {
    target_origin_id           = local.pages_origin_id
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.pages.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.no_browser_cache.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.gate["fetch"].arn
    }
  }

  # 確認なしの方式。比べるために、関数を付けない。
  ordered_cache_behavior {
    path_pattern               = "/open/*"
    target_origin_id           = local.pages_origin_id
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.pages.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.no_browser_cache.id
  }

  # KeyValueStore の方式と、比較用の関数。関数のほかは、すべて同じ設定にする。
  dynamic "ordered_cache_behavior" {
    for_each = local.gated_paths

    content {
      path_pattern               = "/${ordered_cache_behavior.key}/*"
      target_origin_id           = local.pages_origin_id
      viewer_protocol_policy     = "redirect-to-https"
      allowed_methods            = ["GET", "HEAD"]
      cached_methods             = ["GET", "HEAD"]
      compress                   = true
      cache_policy_id            = aws_cloudfront_cache_policy.pages.id
      response_headers_policy_id = aws_cloudfront_response_headers_policy.no_browser_cache.id

      function_association {
        event_type   = "viewer-request"
        function_arn = aws_cloudfront_function.gate[ordered_cache_behavior.key].arn
      }
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # 独自ドメインを使わないため、CloudFront の既定の証明書を使う。
  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
