# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on` を済ませた端末で、`hands-on/007-pricing-calculator-api/` の中から実行しています。

## 01. 公式の説明と、boto3 の定義を読む（成功）

- ねらい: API に何を渡し、何が返るのかを、呼ぶ前に確かめる。
- 参考にした箇所:
  - <https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_AWSBCMPricingCalculator_GetUsageLinesEstimatedCost.html>
  - <https://docs.aws.amazon.com/boto3/latest/reference/services/bcm-pricing-calculator/client/get_usage_lines_estimated_cost.html>
  - <https://docs.aws.amazon.com/service-authorization/latest/reference/list_bcm-pricing-calculator.html>
- 結果: 設計に関わる点は次のとおり。
  - 計算できなかった行は、合計に入らない。
    > The sum of the estimated costs of all usage lines that were priced. Usage lines returned in `errors` aren't included.
  - 量は、その項目の料金の単位で渡す。
    > The usage amount to price for the usage line in the usage type's pricing unit. This value must be 0 or greater.
  - `key` は英数字だけで、10 文字まで（`Maximum length of 10`、`Pattern: [a-zA-Z0-9]*`）。`aws_nat_gateway.main[0]` のような Terraform のアドレスは渡せない。
  - 必要な権限は `bcm-pricing-calculator:GetUsageLinesEstimatedCost` の 1 つ。
- boto3 1.45.11 で、リージョンに `us-east-1`、`us-west-2`、`ap-northeast-1`、`eu-west-1` を指定して送信先を調べると、どれも `https://bcm-pricing-calculator.us-east-1.api.aws/` だった。見積もりの対象のリージョンは、送信先ではなく `usageType` の接頭辞で決まる。
- 次に試すこと: 見本の Terraform の計画を、認証情報なしで作る。

## 02. 認証情報なしで、計画の JSON を作る（成功）

- ねらい: リソースを作らずに、見積もりの入力になる計画の JSON を用意する。
- 実行した内容: `sample/versions.tf` でダミーの認証情報を渡し、`skip_credentials_validation`、`skip_requesting_account_id`、`skip_metadata_api_check` を有効にした。AWS の設定ファイルを読めない状態で `terraform plan` を実行した。
- 結果: (a) ふだんの構成と (b) NAT ゲートウェイと RDS を足した変更の、どちらも作れた。2 つを同時に実行して 4 秒だった。
- 分かったこと: 計画の JSON を読むうえで、気をつける点が 3 つあった。
  1. コードに書いていない設定も、`after_unknown` が `true` になる。RDS の `iops` は、書いていなければ `after` が `null`、`after_unknown` が `true` になる。「書いていない」のか「まだ決まっていない」のかを、`resource_changes` だけでは区別できない。
  2. コードに書いた設定の名前は、`configuration` の `expressions` に残る。ただし、`dynamic` ブロックで書いた設定は、ここに出てこない。`after` には、`dynamic` で書いた値も入る。
  3. `-target` を付けた計画は、`complete` が `false` になる。
     ```text
     target: complete= False ['aws_s3_bucket.files']
     ```
- 直した内容: 料金が変わる設定は `after` の値で調べ、コードに書いてあるのに値が決まっていない設定は `configuration` と照らし合わせて止める。`complete` が `true` でない計画は受け付けない。

## 03. 公式の説明にある値を、1 行だけ渡す（成功）

- ねらい: API を使えることと、応答の形を確かめる。
- 参考にした箇所: boto3 の説明の例。`serviceCode` は `AmazonEC2`、`usageType` は `BoxUsage:t3.micro`、`operation` は `RunInstances`。
- 実行した内容: 量を 1 にして、1 行だけ渡した（`uv run python try_api.py --only 1` と同じ内容）。
- 結果（原文）:
  ```json
  {
    "rateType": "BEFORE_DISCOUNTS",
    "totalCost": 0.0104,
    "currency": "USD",
    "lineItems": [
      {
        "key": "1",
        "serviceCode": "AmazonEC2",
        "usageType": "BoxUsage:t3.micro",
        "operation": "RunInstances",
        "estimatedCost": {
          "usageAmount": 1.0,
          "usageUnit": "Hrs",
          "cost": 0.0104,
          "currency": "USD"
        }
      }
    ],
    "errors": []
  }
  ```
- 分かったこと: 単位の `Hrs` が一緒に返る。量の 1 は、1 台ではなく 1 時間になる。
- 次に試すこと: 例の `usageType` には、リージョンを表すものがない。オレゴンの単価になっているのかを確かめる。

## 04. 項目名を間違えた行を渡す（成功。エラーにならない間違いが 4 種類）

- ねらい: 項目名を間違えたときに、`errors` に入るのか、別の単価で計算されるのかを見る。
- 実行した内容: `uv run python try_api.py --only 2 3 4`
- 結果:
  ```text
  [2] リージョンの接頭辞を変える（HTTP 200、totalCost 25.1120）
    AmazonEC2 BoxUsage:t3.micro 'RunInstances' × 730       7.5920 USD（Hrs）
    AmazonEC2 USW2-BoxUsage:t3.micro 'RunInstances' × 730  7.5920 USD（Hrs）
    AmazonEC2 APN1-BoxUsage:t3.micro 'RunInstances' × 730  9.9280 USD（Hrs）
    AmazonEC2 USE1-BoxUsage:t3.micro 'RunInstances' × 730  BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.

  [3] operation を間違える（HTTP 200、totalCost 14.7080）
    AmazonEC2 USW2-BoxUsage:t3.micro 'RunInstance' × 730                    BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.
    AmazonEC2 USW2-BoxUsage:t3.micro '' × 730                               BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.
    AmazonEC2 USW2-BoxUsage:t3.micro 'RunInstances:0002' × 730              14.3080 USD（Hrs）
    AWSSecretsManager USW2-AWSSecretsManager-Secrets 'NoSuchOperation' × 1  0.4000 USD（Secrets）

  [4] serviceCode と usageType を間違える（HTTP 200、totalCost 12.6500）
    AmazonEC2 USW2-BoxUsage:t3.mikro 'RunInstances' × 730  BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.
    AmazonEC2 USW2-PublicIPv4:InUseAddress '' × 730        BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.
    AmazonVPC USW2-PublicIPv4:InUseAddress '' × 730        3.6500 USD（Hrs）
    AmazonS3 USW2-DataTransfer-Out-Bytes '' × 100          0.0000 USD（GB）
    AWSDataTransfer USW2-DataTransfer-Out-Bytes '' × 100   9.0000 USD（GB）
  ```
- 分かったこと:
  - 接頭辞がない `usageType` は、エラーにならない。バージニア北部の単価で計算される。t3.micro はオレゴンと同じ単価のため、額を見ても気づけない。東京（`APN1-`）とは 1 か月で約 2.3 USD 違う。
  - バージニア北部を `USE1-` と書くと、計算できない。
  - `operation` は、綴りが違うと `errors` に入る。実在する別の `operation` を渡すと、その単価で計算される。
  - 料金表で `operation` が空の項目は、どんな `operation` を渡しても計算される。
  - パブリック IPv4 アドレスは、`AmazonEC2` ではなく `AmazonVPC` の項目だった。
  - インターネットへの転送は、`AmazonS3` と `AWSDataTransfer` の両方に同じ名前の項目がある。`AmazonS3` の単価は 0 USD で、エラーにならない。
  - どの応答も HTTP 200 だった。エラーの種類は、すべて `BAD_REQUEST` だった（boto3 の定義には `NOT_FOUND` もある）。
- 直した内容: 項目名は推測で書かず、公開の料金表で確かめてから対応表（`cost_gate/mapping.py`）に書く。接頭辞は定数にして、対応表のすべての項目に付ける。オレゴン以外のリソースは「計算できない」として止める。

## 05. 量の単位を取り違えた行を渡す（成功。エラーにならない）

- 実行した内容: `uv run python try_api.py --only 5`
- 結果:
  ```text
  [5] 時間の項目に、台数を渡す（HTTP 200、totalCost 32.8950）
    AmazonEC2 USW2-NatGateway-Hours 'NatGateway' × 1    0.0450 USD（Hrs）
    AmazonEC2 USW2-NatGateway-Hours 'NatGateway' × 730  32.8500 USD（Hrs）
  ```
- 分かったこと: NAT ゲートウェイ 1 台のつもりで 1 を渡すと、1 時間分の 0.045 USD が返る。量が正しいかどうかを、API は判断できない。
- 直した内容: 対応表に単位も書き、応答の `usageUnit` と違えば「計算できない項目」にする。この照合で見つかるのは対応表の間違いで、量そのものの間違い（730 と書くところに 1 と書くなど）は見つからない。時間の量は、使用量のファイルに直接書かせず、`hours_per_month` から計算する。

## 06. 段階で単価が変わる項目を渡す（1 行で渡すと、料金表と合わない）

- ねらい: S3 の保存量のように、量によって単価が変わる項目で、境目をまたいだときの額を見る。
- 参考にした箇所: 画面で作る見積もり（workload estimate）についてのガイド <https://docs.aws.amazon.com/cost-management/latest/userguide/pc-rates-discounts.html#pc-rates-discounts-before>
  > If you are using before discount rates, tiered pricing is only accounted for if the modeled usage crosses a tier of usage. For example, if you want to model 100TB/month of S3 standard storage use, Pricing Calculator uses tiered S3 standard rates for the first 50 TB/Month and the next tiered rate for the remaining 50 TB/Month.
- 実行した内容: `uv run python try_api.py --only 6`
- 結果:
  ```text
  [6] 段階で単価が変わる項目の、境目の前後を渡す（HTTP 200、totalCost 6,817.0770）
    AmazonS3 USW2-TimedStorage-ByteHrs '' × 51,199    1,177.5770 USD（GB-Mo）
    AmazonS3 USW2-TimedStorage-ByteHrs '' × 51,200    1,126.4000 USD（GB-Mo）
    AmazonS3 USW2-TimedStorage-ByteHrs '' × 102,400   2,252.8000 USD（GB-Mo）
    AmazonS3 TimedStorage-ByteHrs '' × 102,400        2,252.8000 USD（GB-Mo）
    AmazonDynamoDB USW2-TimedStorage-ByteHrs '' × 24  0.0000 USD（GB-Mo）
    AmazonDynamoDB USW2-TimedStorage-ByteHrs '' × 30  7.5000 USD（GB-Mo）
  ```
- 段階ごとの単価で計算すると、100 TB は 51,200 × 0.023 + 51,200 × 0.022 = 2,304.00 USD になる。実際は 2,252.80 USD で、102,400 × 0.022 と同じだった。1 GB 増やして境目に届くと（51,199 GB → 51,200 GB）、額が約 51 USD 下がる。
- 考えた原因: 全量に、到達した段階の単価を 1 つだけ掛けている。
- 調べたこと: 上のガイドは、画面で作る見積もりについての説明で、この API の説明ではない。`GetUsageLinesEstimatedCost` の API リファレンスと boto3 の説明に、段階の扱いの記載は見つからなかった。画面の見積もりで同じ量を計算した場合の額は、確かめていない。
- 確かめたこと: 料金表で段階がある 5 つの項目について、境目の前後を含む 23 点の量を渡した。23 点すべてが「到達した段階の単価 × 全量」と一致した。

  | 項目 | 渡した量 |
  | --- | --- |
  | S3 の保存 | 51,199、51,200、51,201、102,400、512,000、600,000 GB |
  | DynamoDB の保存 | 24.9、25、25.1、30、100 GB |
  | インターネットへの転送 | 10,239、10,240、20,000、60,000、200,000 GB |
  | CloudWatch Logs（VendedLog） | 10,239、10,240、40,000、60,000 GB |
  | Lambda の実行時間（ARM） | 7,499,999,999、7,500,000,000、20,000,000,000 GB 秒 |

- 影響: 高くなる項目と、安くなる項目の両方がある。最初の 25 GB が 0 USD の DynamoDB では、30 GB が 1.25 USD ではなく 7.50 USD になる。量が増えると単価が下がる S3 では、実際より安くなる。
- 同じ項目を 2 行に分けると、行ごとに段階が決まる。DynamoDB の 40 GB を 20 GB ずつ 2 行で渡すと、合計は 0 USD だった（料金表では 3.75 USD）。
- 直した内容:
  1. 同じ料金の項目は、リソースをまたいで 1 行にまとめてから計算する（`mapping.py` の `_merge`）。
  2. 段階をまたぐ量は、段階ごとに 1 行ずつ渡す。返ってきた額を単価に直し、それぞれの段階の量に掛けて足す（`estimate.py` の `_pieces`）。境目ちょうどの量は次の段階の単価になるため、段階の内側の量を渡す。
- 次に試すこと: 直したあとの額が、料金表から計算した額と合うかを確かめる（10）。

## 07. 無料枠の中の量を渡す（成功。無料枠は引かれない）

- 実行した内容: `uv run python try_api.py --only 7`
- 結果:
  ```text
  [7] 無料枠がある項目を、無料枠の中の量で渡す（HTTP 200、totalCost 17.0334）
    AWSLambda USW2-Request-ARM '' × 1,000,000                      0.2000 USD（Requests）
    AWSLambda USW2-Lambda-GB-Second-ARM '' × 400,000               5.3334 USD（Lambda-GB-Second）
    AWSDataTransfer USW2-DataTransfer-Out-Bytes '' × 100           9.0000 USD（GB）
    AmazonCloudWatch USW2-DataProcessing-Bytes 'PutLogEvents' × 5  2.5000 USD（GB）
  ```
- 分かったこと: アカウント全体の無料枠（料金表では、`Global-` で始まる別の項目）は引かれない。DynamoDB の 25 GB が 0 USD になるのは、無料枠ではなく、オレゴンの項目の 1 つ目の段階が 0 USD のため。

## 08. 要求の上限と、`key` の制約を確かめる（成功）

- 実行した内容と結果:

  | 渡した内容 | 結果（原文） |
  | --- | --- |
  | `key` に `aws_secretsmanager_secret.main` | `ValidationException`: `2 validation errors detected: Value at 'usage.1.member.key' failed to satisfy constraint: Member must have length less than or equal to 10; Value at 'usage.1.member.key' failed to satisfy constraint: Member must satisfy regular expression pattern: [a-zA-Z0-9]*` |
  | 同じ `key` の行を 2 つ | `ValidationException`: `Duplicate keys detected in the usage request. Update the key and try again.` |
  | 501 行 | `ValidationException`: `1 validation error detected: Value at 'usage' failed to satisfy constraint: Member must have length less than or equal to 500` |
  | 500 行 | 成功 |
  | すべての行が計算できない | HTTP 200、`totalCost` は `0.0` |

- 直した内容: `key` には通し番号を使い、リソースとの対応は手元に持つ。500 行を超えたら、要求を分ける。

## 09. 計画から使用量の一覧を作る処理を、試験から書く（成功）

- 実行した内容: 計画の読み取り、リソースの分類、要求と応答の処理、判定、表示の試験を書き、失敗を確かめてから実装した。
- 結果:
  ```text
  E   ModuleNotFoundError: No module named 'cost_gate'
  7 errors in 0.63s
  ```
  実装のあと:
  ```text
  64 passed in 0.22s
  ```
- API の代わりに使う試験用のクラス（`tests/test_estimate.py` の `FakeApi`）は、06 で確かめた「全量に 1 つの単価を掛ける」動きをまねる。段階で分ける処理を消すと、試験が失敗する。

## 10. API の額を、公開の料金表と行ごとに比べる（成功）

- ねらい: 確かめたいこと 1。API とは別に取得した単価で計算して、行ごとに比べる。
- 参考にした箇所: <https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/finding-prices-in-service-price-list-files.html>
- 実行した内容: `uv run python compare_price_list.py --plan .plan/over-limit.json`
- 結果:
  ```text
  項目                            1 か月の量                 API（1 行）  API（段階で分割）  料金表   1 行  分割
  ログの取り込み                  1 GB                       0.5000       0.5000             0.5000   一致  一致
  ログの保存                      1 GB-Mo                    0.0300       0.0300             0.0300   一致  一致
  RDS の時間                      730 Hrs                    11.6800      11.6800            11.6800  一致  一致
  RDS のストレージ                20 GB-Mo                   2.3000       2.3000             2.3000   一致  一致
  RDS の追加のバックアップ        0 GB-Mo                    0.0000       0.0000             0.0000   一致  一致
  RDS のパスワードのシークレット  1 Secrets                  0.4000       0.4000             0.4000   一致  一致
  DynamoDB の読み込み             200,000 ReadRequestUnits   0.0250       0.0250             0.0250   一致  一致
  DynamoDB の書き込み             100,000 WriteRequestUnits  0.0625       0.0625             0.0625   一致  一致
  DynamoDB の保存                 1 GB-Mo                    0.0000       0.0000             0.0000   一致  一致
  パブリック IPv4 アドレス        730 Hrs                    3.6500       3.6500             3.6500   一致  一致
  Lambda のリクエスト             100,000 Requests           0.0200       0.0200             0.0200   一致  一致
  Lambda の実行時間               5,000 Lambda-GB-Second     0.0667       0.0667             0.0667   一致  一致
  NAT ゲートウェイの時間          730 Hrs                    32.8500      32.8500            32.8500  一致  一致
  NAT ゲートウェイのデータ処理    10 GB                      0.4500       0.4500             0.4500   一致  一致
  S3 の保存                       10 GB-Mo                   0.2300       0.2300             0.2300   一致  一致
  S3 の PUT など                  10,000 Requests            0.0500       0.0500             0.0500   一致  一致
  S3 の GET など                  100,000 Requests           0.0400       0.0400             0.0400   一致  一致
  インターネットへの転送          5 GB                       0.4500       0.4500             0.4500   一致  一致

  対応表の段階と単位: 料金表と一致
  料金表と一致した行: 1 行で渡した場合 18/18、段階で分けた場合 18/18
  （終了コード 0）
  ```
- 実行した内容: `uv run python compare_price_list.py --plan .plan/base.json --usage usage-large.toml`
- 結果:
  ```text
  項目                    1 か月の量                 API（1 行）  API（段階で分割）  料金表      1 行  分割
  ログの取り込み          1 GB                       0.5000       0.5000             0.5000      一致  一致
  ログの保存              1 GB-Mo                    0.0300       0.0300             0.0300      一致  一致
  DynamoDB の読み込み     200,000 ReadRequestUnits   0.0250       0.0250             0.0250      一致  一致
  DynamoDB の書き込み     100,000 WriteRequestUnits  0.0625       0.0625             0.0625      一致  一致
  DynamoDB の保存         30 GB-Mo                   7.5000       1.2500             1.2500      違う  一致
  Lambda のリクエスト     100,000 Requests           0.0200       0.0200             0.0200      一致  一致
  Lambda の実行時間       5,000 Lambda-GB-Second     0.0667       0.0667             0.0667      一致  一致
  S3 の保存               102,400 GB-Mo              2,252.8000   2,304.0000         2,304.0000  違う  一致
  S3 の PUT など          10,000 Requests            0.0500       0.0500             0.0500      一致  一致
  S3 の GET など          100,000 Requests           0.0400       0.0400             0.0400      一致  一致
  インターネットへの転送  20,000 GB                  1,700.0000   1,751.2000         1,751.2000  違う  一致

  対応表の段階と単位: 料金表と一致
  料金表と一致した行: 1 行で渡した場合 8/11、段階で分けた場合 11/11
  （終了コード 0）
  ```
- 分かったこと: 段階で分けて渡すと、境目をまたぐ 3 行も料金表と一致した。
- EC2 の料金表は、オレゴンだけで約 300 MB ある。受け取りながら必要な行だけを残すと、全体で 10 秒ほどで終わった。

## 11. 3 つの計画を見積もり、上限と比べる（成功）

- ねらい: 確かめたいこと 2 と 3。
- 実行した内容: `uv run python estimate_plan.py --plan .plan/base.json --limit 10`
- 結果:
  ```text
  項目                    リソース                      1 か月の量                 月額（USD）
  --------------------------------------------------------------------------------------------
  ログの取り込み          aws_cloudwatch_log_group.api  1 GB                            0.5000
  インターネットへの転送  shared                        5 GB                            0.4500
  S3 の保存               aws_s3_bucket.files           10 GB-Mo                        0.2300
  Lambda の実行時間       aws_lambda_function.api       5,000 Lambda-GB-Second          0.0667
  DynamoDB の書き込み     aws_dynamodb_table.items      100,000 WriteRequestUnits       0.0625
  S3 の PUT など          aws_s3_bucket.files           10,000 Requests                 0.0500
  S3 の GET など          aws_s3_bucket.files           100,000 Requests                0.0400
  ログの保存              aws_cloudwatch_log_group.api  1 GB-Mo                         0.0300
  DynamoDB の読み込み     aws_dynamodb_table.items      200,000 ReadRequestUnits        0.0250
  Lambda のリクエスト     aws_lambda_function.api       100,000 Requests                0.0200
  DynamoDB の保存         aws_dynamodb_table.items      1 GB-Mo                         0.0000

  料金がかからないと決めたもの: 3 件
  計算できない項目: 0 件

  合計: 1.47 USD／月（上限 10 USD）
  判定: 通過
  （終了コード 0）
  ```
- 実行した内容: `uv run python estimate_plan.py --plan .plan/over-limit.json --limit 10`
- 結果:
  ```text
  項目                            リソース                      1 か月の量                 月額（USD）
  ----------------------------------------------------------------------------------------------------
  NAT ゲートウェイの時間          aws_nat_gateway.main[0]       730 Hrs                        32.8500
  RDS の時間                      aws_db_instance.main[0]       730 Hrs                        11.6800
  パブリック IPv4 アドレス        aws_eip.nat[0]                730 Hrs                         3.6500
  RDS のストレージ                aws_db_instance.main[0]       20 GB-Mo                        2.3000
  ログの取り込み                  aws_cloudwatch_log_group.api  1 GB                            0.5000
  NAT ゲートウェイのデータ処理    aws_nat_gateway.main[0]       10 GB                           0.4500
  インターネットへの転送          shared                        5 GB                            0.4500
  RDS のパスワードのシークレット  aws_db_instance.main[0]       1 Secrets                       0.4000
  S3 の保存                       aws_s3_bucket.files           10 GB-Mo                        0.2300
  Lambda の実行時間               aws_lambda_function.api       5,000 Lambda-GB-Second          0.0667
  DynamoDB の書き込み             aws_dynamodb_table.items      100,000 WriteRequestUnits       0.0625
  S3 の PUT など                  aws_s3_bucket.files           10,000 Requests                 0.0500
  S3 の GET など                  aws_s3_bucket.files           100,000 Requests                0.0400
  ログの保存                      aws_cloudwatch_log_group.api  1 GB-Mo                         0.0300
  DynamoDB の読み込み             aws_dynamodb_table.items      200,000 ReadRequestUnits        0.0250
  Lambda のリクエスト             aws_lambda_function.api       100,000 Requests                0.0200
  RDS の追加のバックアップ        aws_db_instance.main[0]       0 GB-Mo                         0.0000
  DynamoDB の保存                 aws_dynamodb_table.items      1 GB-Mo                         0.0000

  料金がかからないと決めたもの: 16 件
  計算できない項目: 0 件

  合計: 52.80 USD／月（上限 10 USD）
  判定: 停止
    - 月額 52.80 USD が、上限の 10 USD を超えている
  （終了コード 1）
  ```
- 実行した内容: `uv run python estimate_plan.py --plan .plan/unsupported.json --limit 10`
- 結果:
  ```text
  項目                    リソース                      1 か月の量                 月額（USD）
  --------------------------------------------------------------------------------------------
  ログの取り込み          aws_cloudwatch_log_group.api  1 GB                            0.5000
  インターネットへの転送  shared                        5 GB                            0.4500
  S3 の保存               aws_s3_bucket.files           10 GB-Mo                        0.2300
  Lambda の実行時間       aws_lambda_function.api       5,000 Lambda-GB-Second          0.0667
  DynamoDB の書き込み     aws_dynamodb_table.items      100,000 WriteRequestUnits       0.0625
  S3 の PUT など          aws_s3_bucket.files           10,000 Requests                 0.0500
  S3 の GET など          aws_s3_bucket.files           100,000 Requests                0.0400
  ログの保存              aws_cloudwatch_log_group.api  1 GB-Mo                         0.0300
  DynamoDB の読み込み     aws_dynamodb_table.items      200,000 ReadRequestUnits        0.0250
  Lambda のリクエスト     aws_lambda_function.api       100,000 Requests                0.0200
  DynamoDB の保存         aws_dynamodb_table.items      1 GB-Mo                         0.0000

  料金がかからないと決めたもの: 3 件
  計算できない項目: 1 件
    - aws_kinesis_stream.events[0]: 対応表にないリソース

  合計: 1.47 USD／月（上限 10 USD）
  判定: 停止
    - 計算できない項目が 1 件あり、合計に含まれていない
  （終了コード 1）
  ```
- 分かったこと: 3 つ目の合計は、1 つ目と同じ 1.47 USD だった。Kinesis のシャード 1 個は 1 か月 10.95 USD（0.015 USD × 730 時間）なので、合計だけを見ると、上限を超える変更が通過する。

## 12. 計算できない行が混ざったときに、2 つの判定を比べる（成功）

- 実行した内容: `uv run python try_api.py --only 8`
- 結果:
  ```text
  [8] 計算できない行を 1 つ混ぜる（NAT ゲートウェイの operation を空にする）（HTTP 200、totalCost 0.6800）
    AmazonS3 USW2-TimedStorage-ByteHrs '' × 10          0.2300 USD（GB-Mo）
    AWSDataTransfer USW2-DataTransfer-Out-Bytes '' × 5  0.4500 USD（GB）
    AmazonEC2 USW2-NatGateway-Hours '' × 730            BAD_REQUEST: No matching usage found for the provided ServiceCode, UsageType, and Operation. Check your inputs and try again.
    合計だけを見る判定（上限 10 USD）: 通過
    errors も見る判定（上限 10 USD）: 停止（計算できない項目が 1 件あり、合計に含まれていない）
  ```
- 分かったこと: 本来は 33.53 USD になる変更が、0.68 USD に見える。`errors` を見ない判定では、上限の 10 USD を下回って通過する。

## 13. 費用が抜けたまま通過する計画がないかを調べる（失敗 → 解決）

- ねらい: 合計が安く見えたまま通過する入力を、対応表の外側も含めて探す。
- 実行した内容: 計画の作り方とリソースの設定を変えて、判定がどうなるかを見た。
- 結果: 次の入力では、費用が合計に入らず、「計算できない項目」にもならなかった。

  | 入力 | 抜けていた費用 |
  | --- | --- |
  | `terraform plan -refresh-only` の計画 | すべてのリソース。この計画の JSON には `resource_changes` がなく、リソースが 0 個の環境と同じ扱いになった |
  | `removed` ブロック（`destroy = false`）で、NAT ゲートウェイを管理から外す変更 | NAT ゲートウェイ。`actions` が `["forget"]`、`after` が `null` になり、削除と同じ扱いになった |
  | `skip_destroy = true` のロググループを、コードから消す変更と、名前を変える（置き換える）変更 | 残ったログの保存。`actions` に `delete` が入り、消えるものとして扱った |
  | 標準サポートが終わった版の RDS | 延長サポートの料金 |
  | DynamoDB のローカルセカンダリインデックス、既定より大きいウォームスループット | 増えた書き込みと保存の量、ウォームスループットの料金 |
  | Lambda の `tracing_config` を `Active` にする | X-Ray の記録の料金 |

- 参考にした箇所: 延長サポートの設定を指定しない場合の扱い。<https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/extended-support-creating-db-instance.html>
  > If you use the AWS CLI or the RDS API and don't specify the RDS Extended Support setting, Amazon RDS defaults to enabling RDS Extended Support.
- 参考にした箇所: ロググループの `skip_destroy` の説明。<https://registry.terraform.io/providers/hashicorp/aws/6.75.0/docs/resources/cloudwatch_log_group>
  > Set to true if you do not wish the log group (and any logs it may contain) to be deleted at destroy time, and instead just remove the log group from the Terraform state.
- 直した内容:
  1. `resource_changes` がない計画と、`forget` がある計画は、見積もりをせずに終了コード 2 で終わる（`plan.py`）。
  2. MySQL と PostgreSQL の RDS は、`engine_lifecycle_support` で延長サポートを無効にしてあるときだけ計算する。見本の RDS にも、この設定を書いた。
  3. DynamoDB と Lambda の設定を、料金が変わる設定の一覧（`PRICE_SETTINGS`）に足した。
  4. 一覧から設定が消えたら失敗するように、止めるべき設定と値を、試験の側にも直接並べた。
  5. 削除されるリソースの、変更の前の値が `skip_destroy = true` のときは、種類を問わず「計算できない項目」に入れる。
- 再実行の結果: 上の入力は、どれも停止になった。10 と 11 の 5 つのコマンドの出力は、直す前と同じだった。
  ```text
  141 passed in 0.27s
  ```
- こうした方がよい: 「料金が変わる設定」は、リソースの種類を対応表に足すときに、プロバイダーの資料で設定の一覧を見ながら決める。後から足すと、抜けに気づきにくい。

## 14. PR のチェックとして、GitHub Actions で実行する（失敗 → 解決）

- ねらい: 確かめたいこと 2 を、PR の段階で確かめる。
- 参考にした箇所: <https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws>
- 実行した内容: GitHub の OIDC プロバイダーと、`bcm-pricing-calculator:GetUsageLinesEstimatedCost` だけを許可した IAM ロールを作り、ワークフローから `estimate_plan.py` を実行した。信頼ポリシーは、`aud`、`sub`、`repository_id` の完全一致にした。
- 結果: 計画を作るところで失敗した。`terraform init -lockfile=readonly` は警告だけで終わり、次の `terraform plan` がエラーになった。
  ```text
  Error: Required plugins are not installed

  The installed provider plugins are not consistent with the packages
  selected in the dependency lock file:
    - registry.terraform.io/hashicorp/aws: the cached package for registry.terraform.io/hashicorp/aws 6.75.0 (in .terraform/providers) does not match any of the checksums recorded in the dependency lock file
  ```
- 原因: `.terraform.lock.hcl` を macOS で作ったため、Linux 用のチェックサム（`h1:`）がなかった。
- 直した内容: 両方のチェックサムを記録した。
  ```bash
  terraform -chdir=sample providers lock -platform=linux_amd64 -platform=darwin_arm64
  ```
- 再実行の結果: ふだんの構成の PR で、チェックが成功した。
  ```text
  合計: 1.47 USD／月（上限 10 USD）
  判定: 通過
  ```
- 分かったこと:
  - `sub` の形式は、リポジトリによって違った。新しいリポジトリでは、所有者とリポジトリの ID が入る（`repo:<所有者>@<所有者の ID>/<リポジトリ>@<リポジトリの ID>:pull_request`）。`gh api repos/<所有者>/<リポジトリ>/actions/oidc/customization/sub` の `sub_claim_prefix` で確かめられる。
  - `aws-actions/configure-aws-credentials` は、ロールの固有 ID（`AROA` で始まる値）をログに出す。固有 ID からは、アカウント ID を計算できる。公開のリポジトリではログを誰でも読めるため、AWS CLI の `assume-role-with-web-identity` で、必要な 3 つの値だけを取り出す形にした。

## 15. 上限を超える変更の PR を作る（成功）

- 実行した内容: `sample/variables.tf` の `add_nat_and_rds` の既定値を `true` に変えるだけの、確認用の PR を作った。
- 結果: チェックが失敗した。
  ```text
  合計: 52.80 USD／月（上限 10 USD）
  判定: 停止
    - 月額 52.80 USD が、上限の 10 USD を超えている
  ##[error]Process completed with exit code 1.
  ```
- 分かったこと: 変更した行は `default = true` の 1 行だけで、差分からは月額の大きさがわからない。見積もりの表を見ると、何にいくらかかるのかがわかる。
