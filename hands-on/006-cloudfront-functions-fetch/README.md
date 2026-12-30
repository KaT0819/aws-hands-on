# 006 CloudFront Functions の外部への問い合わせで、契約が切れた人を入り口で止める

契約した会社だけが読めるレポートを、CloudFront で配信している場面を考えます。
契約が切れた人が、CloudFront のキャッシュに残ったページを読み続けるのを防ぎたいとします。

CloudFront Functions の `cf.fetch()` を使い、ページを返す前に契約の状態を問い合わせて、次の 3 つを確かめるハンズオンです。

1. 契約を切ったら、キャッシュにあるページでも、次に開いたときに止まるか
2. 契約の確認先が止まったり遅くなったりしたときに、契約のない人へ見せずに済むか
3. 確認を足すと、表示はどのくらい遅くなるか（KeyValueStore を使う方式と比べる）

- 対象: Amazon CloudFront（CloudFront Functions、KeyValueStore）、AWS Lambda、Amazon DynamoDB、Amazon S3
- 確かめた日: 2026-12-31（Terraform 1.17.3、AWS プロバイダー 6.75.0、Python 3.15、Node.js 26、Vitest 5.1）
- 作業の記録: [log.md](log.md)

## 構成

![1 つのディストリビューションに、確認なし、cf.fetch() で確認、KeyValueStore で確認の 3 つの方式をパスで分けて置く構成。契約中ならキャッシュのページを返し、契約切れと確認できない場合は案内ページを返す。S3 と Lambda の関数 URL を直接開く要求は拒否される](docs/architecture.svg)

| パス | 契約の確認 | 付ける関数 |
| --- | --- | --- |
| `/open/*` | しない | なし |
| `/fetch/*` と、そのほかのパス（既定） | `cf.fetch()` で、表示のたびに確認先へ問い合わせる | `functions/fetch-check.js` |
| `/kvs/*` | エッジにある KeyValueStore を読む | `functions/kvs-check.js` |
| `/no-catch/*` | `cf.fetch()`。失敗への対応を書いていない（比較用） | `functions/no-catch.js` |
| `/sample/*`、`/sample-signed/*` | 公式のサンプル（比較用） | `functions/official-sample.js`、`functions/official-sample-signed.js` |

- どのパスも、同じ内容のページと、同じキャッシュの設定を使います。違うのは関数だけです。
- 関数は viewer request（閲覧者の要求が届いたとき）に動きます。キャッシュを見る前に動くため、キャッシュにあるページにも確認が入ります。
- 閲覧者は、ランダムな値を入れた Cookie（`__Host-viewer`）で見分けます。DynamoDB と KeyValueStore には、値の SHA-256 だけを置きます。
- Cookie をキャッシュのキーに入れません。許可した全員が、1 つのキャッシュを使います。
- 閲覧者には `Cache-Control: no-store` を付けて返します。CloudFront には残し、ブラウザには残しません。
- 確認先は、関数 URL を付けた Lambda です。DynamoDB を強い整合性で読み、`{"allowed": true}` か `{"allowed": false}` を返します。
- 確認先のオリジンは、どのパスにも割り当てていません。閲覧者からは届かず、関数の `cf.fetch()` だけが使います。
- S3 と関数 URL は、OAC（CloudFront がオリジンへの要求に署名する仕組み）で、このディストリビューションからだけ使えるようにしています。

### 止めるときの応答

| 状況 | 応答 |
| --- | --- |
| 契約が切れている、登録がない、Cookie がない | 403 と「ご契約を確認できませんでした」のページ |
| 確認先のエラー、時間切れ、想定しない応答 | 503 と「ただいま契約を確認できません」のページ |

確認できないときは、見せない側に倒します。どちらのページも `Cache-Control: no-store` を付けます。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: オレゴン（`us-west-2`）。CloudFront は全世界共通です。CloudFront Functions のログは、バージニア北部（`us-east-1`）に出ます。
- 実行環境: Terraform 1.17、Python 3.15、uv、Node.js 26、pnpm。ブラウザでの確認には Google Chrome
- CloudFront の無料の料金プラン、マルチテナントのディストリビューション、継続的デプロイでは、`cf.fetch()` を使えません。
- 必要な権限（IAM のアクション）。Terraform は `apply` のたびに現在の状態を読むため、読み取りと更新の権限も必要です。
  - CloudFront: ディストリビューション、関数、KeyValueStore、OAC、キャッシュポリシー、レスポンスヘッダーポリシーの作成・読み取り・更新・削除（`cloudfront:` の `CreateDistributionWithTags`、`CreateDistribution`、`GetDistribution`、`UpdateDistribution`、`DeleteDistribution`、`CreateFunction`、`DescribeFunction`、`GetFunction`、`UpdateFunction`、`PublishFunction`、`DeleteFunction`、`CreateKeyValueStore`、`DescribeKeyValueStore`、`DeleteKeyValueStore`、`CreateOriginAccessControl`、`GetOriginAccessControl`、`DeleteOriginAccessControl`、`CreateCachePolicy`、`GetCachePolicy`、`DeleteCachePolicy`、`CreateResponseHeadersPolicy`、`GetResponseHeadersPolicy`、`DeleteResponseHeadersPolicy`、`TagResource`、`ListTagsForResource`）
  - KeyValueStore の中身: `cloudfront-keyvaluestore:DescribeKeyValueStore`、`PutKey`、`UpdateKeys`
  - S3: `s3:CreateBucket`、`DeleteBucket`、`ListBucket`、`GetBucket*`、`PutBucketPolicy`、`DeleteBucketPolicy`、`PutBucketPublicAccessBlock`、`PutBucketTagging`、`PutObject`、`GetObject`、`GetObjectTagging`、`PutObjectTagging`、`DeleteObject`、`ListBucketVersions`、`DeleteObjectVersion`、`GetAccelerateConfiguration`、`GetLifecycleConfiguration`、`GetReplicationConfiguration`、`GetEncryptionConfiguration`
  - Lambda: `lambda:CreateFunction`、`GetFunction`、`GetFunctionConfiguration`、`GetFunctionCodeSigningConfig`、`ListVersionsByFunction`、`UpdateFunctionCode`、`UpdateFunctionConfiguration`、`DeleteFunction`、`CreateFunctionUrlConfig`、`GetFunctionUrlConfig`、`DeleteFunctionUrlConfig`、`AddPermission`、`GetPolicy`、`RemovePermission`、`TagResource`、`ListTags`
  - DynamoDB: `dynamodb:CreateTable`、`DescribeTable`、`DescribeContinuousBackups`、`DescribeTimeToLive`、`DeleteTable`、`TagResource`、`ListTagsOfResource`、`PutItem`、`UpdateItem`
  - IAM: `iam:CreateRole`、`GetRole`、`DeleteRole`、`PutRolePolicy`、`GetRolePolicy`、`DeleteRolePolicy`、`ListRolePolicies`、`ListAttachedRolePolicies`、`ListInstanceProfilesForRole`、`TagRole`、`PassRole`
  - CloudWatch Logs: `logs:CreateLogGroup`、`DescribeLogGroups`、`PutRetentionPolicy`、`DeleteLogGroup`、`TagResource`、`ListTagsForResource`、`FilterLogEvents`
  - アクション名は、公式の [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/reference_policies_actions-resources-contextkeys.html) を参照。1 つずつ権限を外して確かめてはいません。

## 手順と結果

### 1. 準備

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/006-cloudfront-functions-fetch/ で実行する。
uv sync --group browser
pnpm install
```

### 2. リソースを作る

```bash
terraform -chdir=infra init
# 28 個のリソースが作られる。約 5 分かかる。
terraform -chdir=infra apply

# スクリプトに渡す値を、環境変数に入れる。
export SITE_DOMAIN=$(terraform -chdir=infra output -raw domain_name)
export TABLE_NAME=$(terraform -chdir=infra output -raw table_name)
export KVS_ARN=$(terraform -chdir=infra output -raw kvs_arn)
export CHECK_FUNCTION=$(terraform -chdir=infra output -raw check_function_name)

# 閲覧者 14 人の Cookie の値を作り、契約の状態を入れる。値は .viewers.json にだけ置く。
uv run python seed.py
```

`.viewers.json` には、ページを開ける値が入ります。`.gitignore` でコミットの対象から外しています。

### 3. 確認なしでは、契約のない人にも表示される

```bash
uv run python view.py /open/report.html --viewer active none expired
```

契約中の人が 1 回開くと、ページがキャッシュに残ります。そのあとは、Cookie のない人にも、契約が切れた人にも、キャッシュから表示されました。

### 4. 公式のサンプルを、オリジンの ID だけ変えて入れる

[公式のサンプル](https://github.com/aws-samples/amazon-cloudfront-functions/tree/main/network-call-agent-authz)の `index.js` で、`AUTHZ_ORIGIN_ID` だけを変えたものが `/sample/*` に付いています。

```bash
curl -i -H 'Authorization: Bearer demo-token' "https://$SITE_DOMAIN/sample/report.html"
curl -i -H 'Authorization: Bearer demo-token' "https://$SITE_DOMAIN/sample-signed/report.html"
```

![公式のサンプルを開いた結果。/sample/ は authz returned 403 で 503 になり、本文のハッシュ値を足した /sample-signed/ は確認先まで届いて 403 forbidden になった](images/04-official-sample.png)

- `/sample/*` は、確認先が署名の不一致で拒否したため、503 になりました。
- Lambda の関数 URL に本文つきの POST を送るときは、本文の SHA-256 を `x-amz-content-sha256` ヘッダーに入れる必要があります。CloudFront は、この値を計算しません。
- ヘッダーを足した `/sample-signed/*` は、確認先まで届きました。403 は、確認先が「契約中ではない」と答えた結果です（サンプルが送る本文に、このハンズオンの閲覧者の値がないため）。

足した箇所は次のとおりです。

```js
import crypto from 'crypto';

headers: {
    'content-type': 'application/json',
    // Lambda の関数 URL は、本文のハッシュ値がない POST を受け付けない。
    'x-amz-content-sha256': crypto.createHash('sha256').update(body).digest('hex'),
},
```

### 5. 契約を切ると、キャッシュにあるページも次の表示で止まる

```bash
uv run python view.py /fetch/report.html --viewer active --repeat 2
uv run python contract.py expired --viewer active
uv run python view.py /fetch/report.html --viewer active
# 元に戻す。
uv run python contract.py active --viewer active

# ブラウザで、ページを開いたまま契約を切る。
uv run python check_browser.py
```

| 開き方 | 契約中 | 契約を切ったあと |
| --- | --- | --- |
| スクリプト（`view.py`） | 200（`Hit from cloudfront`） | 403 |
| Chrome の再読み込み、別のタブ、「戻る」 | 200（`Hit from cloudfront`） | 403 |

![契約中にブラウザで開いたレポートのページ](images/01-browser-active.png)

![契約を切ったあとに再読み込みした画面。「ご契約を確認できませんでした」と表示されている](images/02-browser-expired.png)

`check_browser.py` が使う Playwright は、ブラウザの「戻る／進む」用の一時保存（bfcache）を無効にして起動します。有効なブラウザで「戻る」を押した場合は、確かめていません。

### 6. 確認先が止まる、遅くなる、拒否する

契約中の閲覧者で、確認先に 3 つの失敗を起こします。

```bash
# (a) エラーを返す、(b) 2 秒かかる
terraform -chdir=infra apply -var allow_faults=true
uv run python view.py /no-catch/report.html /fetch/report.html --viewer fault-error fault-slow
# 確認できないときの案内の画面も保存する。
uv run python check_browser.py

# (c) 呼び出しを拒否する
terraform -chdir=infra apply -var allow_cloudfront_invoke=false
uv run python view.py /no-catch/report.html /fetch/report.html --viewer active

# 元に戻す。
terraform -chdir=infra apply
```

| 確認先の失敗 | 失敗への対応なし（`/no-catch/*`） | 対応あり（`/fetch/*`） |
| --- | --- | --- |
| (a) エラーを返す | 503。CloudFront のエラー画面 | 503。「ただいま契約を確認できません」 |
| (b) 2 秒かかる | 約 1 秒後に 503。CloudFront のエラー画面 | 約 1 秒後に 503。「ただいま契約を確認できません」 |
| (c) 呼び出しを拒否する | **403。契約中の人に「ご契約を確認できませんでした」** | 503。「ただいま契約を確認できません」 |

![確認先の失敗ごとに、閲覧者に返った応答。対応なしの関数では、呼び出しの拒否が契約切れの案内になった](images/05-check-failures.png)

![確認先がエラーのときの画面。「ただいま契約を確認できません」と表示されている](images/03-browser-unavailable.png)

- どの失敗でも、レポートは表示されませんでした。
- (c) は `try`／`catch` だけでは防げません。`cf.fetch()` は、403 の応答を例外にしないためです。`fetch-check.js` は、`response.ok` と、`allowed` が真偽値であることも確かめています。

### 7. Lambda の初回の起動が、1 秒に間に合うか

`cf.fetch()` は 1 秒で時間切れになります。Lambda が新しい実行環境を起動する回（コールドスタート）が間に合わないと、契約中の人まで止まります。

```bash
# 毎回、初回の起動にして 10 回測る。約 1 分かかる。
uv run python measure_coldstart.py
```

| 構成 | 契約中の人に表示された回数 | 表示までの時間（中央値／最大） |
| --- | --- | --- |
| boto3、128 MB | 2/10 | 約 1,030 ms／約 1,160 ms |
| boto3、1,024 MB | 3/10 | 約 1,020 ms／約 1,110 ms |
| 標準ライブラリだけ、128 MB | 10/10 | 約 620 ms／約 890 ms |
| **標準ライブラリだけ、512 MB（採用。2 回測定）** | **20/20** | **約 430〜510 ms／約 840 ms** |
| 上に加え、起動中に DynamoDB へ接続 | 10/10 | 約 520 ms／約 800 ms |

![初回の起動に当たったときの表示。boto3 と 128 MB では 10 回中 8 回が 503 になり、標準ライブラリだけと 512 MB では 10 回とも表示された](images/06-cold-start.png)

- 効いたのは、boto3 の読み込みをなくすことでした。`infra/lambda/dynamo.py` は、標準ライブラリだけで署名と読み取りを行います。署名が botocore の計算結果と一致することを、試験で確かめています。
- メモリだけを増やしても、boto3 の読み込みの時間は短くなりませんでした。

### 8. 表示時間を比べる

```bash
uv run python measure_latency.py
```

3 つの方式を、同じ接続で 1 回ずつ交互に、100 回ずつ開きました。どれもキャッシュから返った表示です。

![3 つの方式の表示時間。中央値は、確認なしが 13.7 ミリ秒、KeyValueStore が 14.6 ミリ秒、cf.fetch() が 137.8 ミリ秒](images/07-latency.png)

- `cf.fetch()` を足すと、中央値で約 125 ミリ秒遅くなりました。KeyValueStore の差は約 1 ミリ秒です。
- 日本からの測定で、応答したエッジは東京です。確認先はオレゴンにあるため、表示のたびに太平洋を往復しています。
- 起動済みの Lambda の実行時間は、中央値で約 4 ミリ秒でした。遅くなった分のほとんどは、Lambda の外の時間です。

### 9. 契約を切ってから止まるまでの時間を比べる

```bash
# 約 2 分かかる。KeyValueStore の API を 12 回呼ぶ。
uv run python measure_revoke.py
```

![契約を切ってから表示が止まるまでの時間。cf.fetch() は 10 回とも次の表示で止まり、KeyValueStore は 31.9 秒から 58.4 秒かかった](images/08-revoke.png)

| 方式 | 最小 | 中央値 | 最大 |
| --- | --- | --- | --- |
| `cf.fetch()` | 次の表示で停止 | 次の表示で停止 | 次の表示で停止 |
| KeyValueStore | 約 30 秒 | 約 45 秒 | 約 60 秒 |

- 3 秒ずつずらして契約を切った 10 人が、ほぼ同時に止まりました。KeyValueStore の変更は、今回の環境では約 30 秒の区切りで反映されていました。
- 1 人が止まるのを待って次の人を切る測り方では、区切りの直後に切ることになり、いつも約 30 秒になります。そのため、ずらして切っています（log.md の 11）。

### 試験

AWS を呼ばない処理に試験があります。CloudFront の関数は、`cf.fetch()` と KeyValueStore を差し替えて、許可、拒否、エラー、時間切れを確かめます。GitHub Actions は pytest だけを実行するため、Vitest は手元で実行してください。

```bash
pnpm test
uv run python -m pytest
```

## 結果のまとめ

| 確かめたいこと | 結果 |
| --- | --- |
| 1. 契約を切ったら、キャッシュにあるページも次に開いたときに止まるか | 止まる。10 回とも、次の 1 回目の表示で 403 になった |
| 2. 確認先が止まったり遅くなったりしたときに、見せずに済むか | 見せずに済む。ただし、契約中の人も見られなくなる。案内を正しく出し分けるには、応答の状態と `allowed` の型の確認が必要 |
| 3. 表示はどのくらい遅くなるか | 中央値で約 125 ミリ秒。KeyValueStore は約 1 ミリ秒 |

### 実用に耐えるか

契約の確認のように、止めるまでの遅れを許せない用途では、実用に耐えると判断しました。条件は 3 つです。

- 確認先の初回の起動を含めて、1 秒に収める。
- 確認できない場合の扱いを決め、応答の状態と本文の形まで確かめる。
- 確認先が止まると、対象のページは全員が見られなくなる。確認が必要なパスにだけ付ける。

| | `cf.fetch()` | KeyValueStore |
| --- | --- | --- |
| 向いている場面 | 契約や権限の取り消しを、次の表示から効かせたい | 1 分ほどの遅れを許せる。表示の速さを優先したい |
| 契約の状態の置き場所 | 今あるデータベースをそのまま使える | KeyValueStore にも書き写す処理が必要 |
| 確認先の停止の影響 | 契約中の人も見られなくなる | 確認先がないため、影響を受けない |
| 関数の実行以外の料金 | 問い合わせ 100 万回で 0.10 USD と、確認先の料金 | 読み取り 100 万回で 0.03 USD と、書き込みなどの API 1,000 回で 1 USD |

### 公式の説明と違った点

- KeyValueStore の変更の反映: [公式のブログ](https://aws.amazon.com/blogs/aws/introducing-amazon-cloudfront-keyvaluestore-a-low-latency-datastore-for-cloudfront-functions/)は、数秒で全エッジに反映されると説明しています。今回の環境では、約 30〜60 秒かかりました。

### 確かめていないこと

- ほかの地域のエッジロケーションでの、表示時間と KeyValueStore の反映の時間
- 確認先を日本に近いリージョンに置いた場合の表示時間
- 多数の閲覧者が同時に開いた場合の、Lambda の同時実行数の上限による停止
- bfcache が有効なブラウザで「戻る」を押した場合の表示

## 費用

料金は [Amazon CloudFront の従量課金の料金](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/)で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| CloudFront Functions の実行 | 100 万回あたり 0.10 USD（月 200 万回まで無料） |
| `cf.fetch()` | 100 万回あたり 0.10 USD |
| KeyValueStore の読み取り（関数の中） | 100 万回あたり 0.03 USD（月 200 万回まで無料） |
| KeyValueStore の API（関数の外） | 1,000 回あたり 1 USD |
| Lambda、DynamoDB、S3、CloudWatch Logs | 各サービスの料金に従う |

- 実績の計算値: 約 0.1 USD。ほとんどが、KeyValueStore の API の呼び出し（約 80 回、0.08 USD）です。Terraform の `plan` と `apply` も、KeyValueStore の状態を読むたびに 1 回呼びます。
- 作ったリソースに、時間で課金されるものはありません。

## 片付け

**次の操作は、このハンズオンのリソースを削除します。取り消せません。**

```bash
# 削除の対象を確かめる。
terraform -chdir=infra state list
# 28 個のリソースを削除する。約 5 分かかる。
terraform -chdir=infra destroy

# CloudFront Functions のロググループは Terraform の管理の外にある。名前を確かめる。
aws logs describe-log-groups --region us-east-1 \
  --log-group-name-prefix /aws/cloudfront/function/handson006- --query 'logGroups[].logGroupName'
# 表示された名前を、1 つずつ削除する（契約を確認できなかった回があると作られる）。
aws logs delete-log-group --region us-east-1 --log-group-name /aws/cloudfront/function/handson006-fetch

# 閲覧者の Cookie の値を消す。
rm .viewers.json

# 残りがないことを確かめる。どれも空で返る。
aws cloudfront list-functions --query 'FunctionList.Items[?contains(Name,`handson006`)].Name'
aws cloudfront list-key-value-stores --query 'KeyValueStoreList.Items[?contains(Name,`handson006`)].Name'
aws lambda list-functions --query 'Functions[?contains(FunctionName,`handson006`)].FunctionName'
aws dynamodb list-tables --query 'TableNames[?contains(@,`handson006`)]'
aws s3api list-buckets --query 'Buckets[?contains(Name,`handson006`)].Name'
```

- 確認の一覧の取得には、`cloudfront:ListFunctions`、`cloudfront:ListKeyValueStores`、`lambda:ListFunctions`、`dynamodb:ListTables`、`s3:ListAllMyBuckets` の権限を使います。
- 今回の実行での削除の結果は、log.md の 12 にあります。

## 参考資料

- [Make network calls from CloudFront Functions](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/helper-functions-network-calls.html)
- [CloudFront Functions のサンプル（network-call-agent-authz）](https://github.com/aws-samples/amazon-cloudfront-functions/tree/main/network-call-agent-authz)
- [Quotas](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html)
- [Restrict access to an AWS Lambda function URL origin](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-lambda.html)
- [Helper methods for key value stores](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/functions-custom-methods.html)
- [Edge function logs](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/edge-functions-logs.html)
