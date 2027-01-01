# 007 Pricing Calculator の API で、Terraform の変更の月額を作る前に計算する

検証用の AWS の環境を、Terraform で作っている場面を考えます。
NAT ゲートウェイや RDS を足した変更がそのまま通り、月末の請求で初めて気づく、ということを防ぎたいとします。

そこで、次の 3 つを確かめます。

1. Terraform の計画から出した月額は、公開されている単価で計算した額と合うか
2. 上限を超える変更を、作る前に止められるか
3. 計算できない項目があるときに、安く見えたまま通らないか

見積もりには、AWS Pricing Calculator に加わった API（`GetUsageLinesEstimatedCost`）を使います。使用量の一覧を渡すと、その場で費用の見積もりを返す API です（[発表](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-pricing-calculator-api/)）。

- 対象: AWS Pricing Calculator（`GetUsageLinesEstimatedCost`）、AWS Price List（公開の料金表）、Terraform
- 確かめた日: 2027-01-01（Terraform 1.17.3、AWS プロバイダー 6.75.0、boto3 1.45.11）
- 作業の記録: [log.md](log.md)

## 構成

![見本の Terraform から計画の JSON を作り、使用量のファイルと合わせて estimate_plan.py が料金の項目の一覧にして、Pricing Calculator の API に渡す構成。上限以下で計算できない項目がなければ通過し、上限を超えるか計算できない項目があれば停止する](docs/architecture.svg)

- **見本のリソースは作りません。** 見本の Terraform（`sample/`）は計画（`terraform plan`）までで使い、`terraform apply` は実行しません。計画は、これから何を作り、何を変えるかを Terraform が一覧にしたものです。
- 見本には 3 つの状態があります。
  - (a) ふだんの構成: Lambda、DynamoDB（オンデマンド）、S3、CloudWatch Logs。使った分だけ料金がかかる
  - (b) 上限を超える変更: (a) に、NAT ゲートウェイと RDS を足したもの。使わなくても時間で料金がかかる
  - (c) 対応表にないリソースを足した変更: (a) に、Kinesis のストリームを足したもの
- リクエスト数や保存量は、計画には入っていません。`usage.toml` に、人間が決めて書きます。
- 料金の項目は、`serviceCode`（サービス）、`usageType`（何の使用量か）、`operation`（どの操作か）の組で決まります。例えば、オレゴンの NAT ゲートウェイの時間は、`AmazonEC2`・`USW2-NatGateway-Hours`・`NatGateway` です。リソースと項目の対応は `cost_gate/mapping.py` にあります。

| ファイル | 役割 |
| --- | --- |
| `estimate_plan.py` | 計画の月額を見積もり、上限を超える変更と、計算できない項目がある変更を止める |
| `compare_price_list.py` | API の額を、公開の料金表から計算した額と、行ごとに比べる |
| `lookup_price.py` | 公開の料金表から、項目名と単価を調べる（AWS の認証は不要） |
| `try_api.py` | API に、正しい行と間違えた行を渡して、何が返るかを見る |
| [`.github/workflows/007-cost-gate.yml`](../../.github/workflows/007-cost-gate.yml) | PR のチェックとして `estimate_plan.py` を実行する |
| `usage.toml`、`usage-large.toml` | 1 か月の使用量。後者は、単価の段階をまたぐ量の例 |

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: 見積もりの対象は、オレゴン（`us-west-2`）です。API の送信先は `us-east-1` の 1 か所で、対象のリージョンは `usageType` の接頭辞（オレゴンは `USW2-`）で決まります。
- 必要な権限（IAM のアクション）:
  - `bcm-pricing-calculator:GetUsageLinesEstimatedCost`（[Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_bcm-pricing-calculator.html)）
  - PR のチェックの準備と片付け（手順 7）では、ほかに `iam:CreateOpenIDConnectProvider`、`iam:ListOpenIDConnectProviders`、`iam:DeleteOpenIDConnectProvider`、`iam:CreateRole`、`iam:GetRole`、`iam:PutRolePolicy`、`iam:DeleteRolePolicy`、`iam:DeleteRole`
- 実行環境: Terraform 1.17、Python 3.15、uv。手順 7 では、ほかに GitHub CLI（`gh`）

## 手順と結果

### 1. 準備

```bash
export AWS_PROFILE=hands-on

# hands-on/007-pricing-calculator-api/ で実行する。Python 3.15 の環境と boto3 を入れる。
uv sync
```

### 2. 計画の JSON を作る

```bash
mkdir -p .plan
terraform -chdir=sample init

# (a) ふだんの構成
terraform -chdir=sample plan -out=../.plan/base.tfplan
# (b) NAT ゲートウェイと RDS を足した変更
terraform -chdir=sample plan -var add_nat_and_rds=true -out=../.plan/over-limit.tfplan
# (c) 対応表にない Kinesis を足した変更
terraform -chdir=sample plan -var add_kinesis=true -out=../.plan/unsupported.tfplan

# 計画を JSON にする。
for name in base over-limit unsupported; do
  terraform -chdir=sample show -json ../.plan/$name.tfplan > .plan/$name.json
done
```

この計画は、AWS の認証情報がなくても作れます。新しく作るリソースだけの計画は AWS に問い合わせないためです。`sample/versions.tf` で、ダミーの認証情報を渡し、認証情報の確認を省いています。

### 3. API の返し方を見る

```bash
uv run python try_api.py
```

| 渡した内容 | 結果 |
| --- | --- |
| `usageType` にリージョンの接頭辞を付けない | エラーにならず、バージニア北部の単価で計算される |
| `operation` の綴りを間違える | その行だけが `errors` に入る（`BAD_REQUEST`） |
| 実在する別の `operation`（Windows）を渡す | エラーにならず、Windows の単価で計算される |
| 料金表で `operation` が空の項目に、でたらめな `operation` を渡す | エラーにならず、計算される |
| `serviceCode` を `AmazonEC2` にして、パブリック IPv4 アドレスを渡す | `errors` に入る。正しくは `AmazonVPC` |
| `serviceCode` を `AmazonS3` にして、インターネットへの転送を渡す | エラーにならず、0 USD で返る。`AWSDataTransfer` では 100 GB で 9 USD |
| 時間の項目に、台数（1）を渡す | エラーにならず、1 時間分（0.045 USD）で返る。1 か月分は 32.85 USD |
| 無料枠の中の量（Lambda の 100 万リクエストなど）を渡す | 無料枠は引かれず、0.2 USD で返る |

どの場合も HTTP の状態コードは 200 です。計算できなかった行は `errors` に入り、`totalCost`（合計）には含まれません。

### 4. 確かめたいこと 1: 月額は、公開されている単価で計算した額と合うか

```bash
# (b) の 18 項目を、公開の料金表と比べる。料金表の取得に、10 秒ほどかかる。
uv run python compare_price_list.py --plan .plan/over-limit.json
# 単価の段階をまたぐ量で比べる。
uv run python compare_price_list.py --plan .plan/base.json --usage usage-large.toml
```

| 使用量 | API に 1 行で渡した額 | 段階で分けて渡した額 |
| --- | --- | --- |
| ふだんの量（`usage.toml`） | 18 行中 18 行が一致 | 18 行中 18 行が一致 |
| 段階をまたぐ量（`usage-large.toml`） | 11 行中 8 行が一致 | 11 行中 11 行が一致 |

![段階をまたぐ量での比較。S3 の保存、DynamoDB の保存、インターネットへの転送の 3 行は、API に 1 行で渡すと料金表と違い、段階で分けて渡すと一致した](images/02-compare-tiers.png)

段階をまたぐ量では、API は、全量に「到達した段階の単価」を 1 つだけ掛けた額を返しました。

| 項目 | 量 | API に 1 行で渡した額 | 料金表で計算した額 |
| --- | --- | --- | --- |
| S3 の保存 | 51,199 GB | 1,177.58 USD | 1,177.58 USD |
| S3 の保存 | 51,200 GB | 1,126.40 USD | 1,177.60 USD |
| S3 の保存 | 102,400 GB（100 TB） | 2,252.80 USD | 2,304.00 USD |
| DynamoDB の保存 | 30 GB（25 GB まで 0 USD） | 7.50 USD | 1.25 USD |
| インターネットへの転送 | 20,000 GB | 1,700.00 USD | 1,751.20 USD |

画面で作る見積もり（workload estimate）についての[ユーザーガイド](https://docs.aws.amazon.com/cost-management/latest/userguide/pc-rates-discounts.html#pc-rates-discounts-before)には、S3 の 100 TB なら、最初の 50 TB と残りの 50 TB に、それぞれの段階の単価を使うと書かれています。API に 1 行で渡した場合は、この計算になりませんでした。

そのため `estimate_plan.py` は、段階をまたぐ量を段階ごとに 1 行ずつ渡し、返ってきた額を単価に直してから、それぞれの段階の量に掛けます（`cost_gate/estimate.py` の `_pieces`）。

### 5. 確かめたいこと 2: 上限を超える変更を、作る前に止められるか

```bash
# (a) は通る（終了コード 0）。
uv run python estimate_plan.py --plan .plan/base.json --limit 10
# (b) は止まる（終了コード 1）。
uv run python estimate_plan.py --plan .plan/over-limit.json --limit 10
```

| 状態 | 見積もり | 判定 | 終了コード |
| --- | --- | --- | --- |
| (a) ふだんの構成 | 1.47 USD／月 | 通過 | 0 |
| (b) NAT ゲートウェイと RDS を足した変更 | 52.80 USD／月 | 停止 | 1 |

![ふだんの構成の見積もり。11 項目の合計は 1 か月 1.47 USD で、上限の 10 USD 以下のため通過した](images/01-base-pass.png)

![NAT ゲートウェイと RDS を足した変更の見積もり。合計は 1 か月 52.80 USD で、上限の 10 USD を超えたため停止した。最も高い項目は NAT ゲートウェイの時間の 32.85 USD](images/03-over-limit-stop.png)

NAT ゲートウェイと RDS から出る料金は、計画の 3 つのリソース（NAT ゲートウェイ、Elastic IP、RDS）に対して、7 項目ありました。

- `aws_nat_gateway`: 置いている時間、処理したデータ量
- `aws_eip`: パブリック IPv4 アドレスの時間
- `aws_db_instance`: インスタンスの時間、ストレージ、追加のバックアップ、パスワードを保存するシークレット

シークレットは、`manage_master_user_password` を有効にすると RDS が Secrets Manager に作るもので、計画にはリソースとして出てきません。[RDS のユーザーガイド](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html)に、料金がかかることが書かれています。

インターネットへの転送は、リソースごとではなく、アカウント全体の量で段階が決まります。そのため、使用量のファイルの `shared` に 1 行だけ書きます。この 1 行は、(a) にも (b) にも入っています。

### 6. 確かめたいこと 3: 計算できない項目があるときに、安く見えたまま通らないか

```bash
# (c) は、合計が上限以下でも止まる（終了コード 1）。
uv run python estimate_plan.py --plan .plan/unsupported.json --limit 10
```

![対応表にない Kinesis を足した変更の見積もり。合計は 1 か月 1.47 USD で上限以下だが、計算できない項目が 1 件あるため停止した](images/04-uncounted-stop.png)

合計は (a) と同じ 1.47 USD です。Kinesis のシャード 1 個は、オレゴンでは 1 時間 0.015 USD、1 か月（730 時間）で 10.95 USD かかるため、合計だけを見ると、上限を超える変更が通ります。

API が計算できなかった場合も同じです。`try_api.py` の試行 8 では、NAT ゲートウェイの `operation` を空にした行を混ぜました。

![NAT ゲートウェイの operation を空にした行を混ぜた結果。totalCost は 0.68 USD で、合計だけを見る判定は通過し、errors も見る判定は停止した](images/05-errors-in-response.png)

`estimate_plan.py` は、次のどれかに当てはまるものを「計算できない項目」として名前を出し、判定を失敗にします。

- `mapping.py` の対応表にも、「料金がかからないと決めたもの」の一覧にもないリソース
- 対応しているリソースの、料金が変わる設定（RDS のマルチ AZ など）に、対応表にない値が入っている
- 料金が変わる設定の値が、計画の時点で決まっていない
- オレゴン以外のリージョンのリソース
- `usage.toml` に使用量が書かれていない
- API の `errors` に入った行、応答に結果がない行、想定と違う単位で返った行
- `skip_destroy = true` のため、計画では削除になっても AWS に残るリソース（置き換えで残る、古いほうのリソースも含む）

次の計画は、残りの費用を見落とすため、見積もりをせずに終了コード 2 で終わります。

- `-target` を付けた計画のように、一部のリソースだけを計画したもの
- `-refresh-only` を付けた計画のように、リソースの一覧がないもの
- `removed` ブロックなどで、AWS に残したまま Terraform の管理から外すリソースがあるもの

### 7. 上限を超える変更を、PR の段階で止める

GitHub Actions で `estimate_plan.py` を実行し、PR のチェックにします。AWS のアクセスキーは登録しません。GitHub が実行ごとに発行するトークン（OIDC）を、AWS の一時的な認証情報と交換します。

自分のリポジトリで試す場合は、次のように準備します。

```bash
export AWS_PROFILE=hands-on
# 自分のリポジトリに置き換える。
export REPO=<所有者>/<リポジトリ>

ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REPO_ID=$(gh api "repos/$REPO" -q .id)
# PR で動くワークフローのトークンに入る、sub の値。リポジトリを作った時期で形式が違うため、GitHub に問い合わせる。
SUB="$(gh api "repos/$REPO/actions/oidc/customization/sub" -q .sub_claim_prefix):pull_request"

# 信頼ポリシー。このリポジトリの PR で動くワークフローだけが、ロールを使えるようにする。
cat > .plan/trust.json <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "Federated": "arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com" },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "${SUB}",
          "token.actions.githubusercontent.com:repository_id": "${REPO_ID}"
        }
      }
    }
  ]
}
JSON

# 権限。見積もりの API だけを許可する。
cat > .plan/permission.json <<'JSON'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "bcm-pricing-calculator:GetUsageLinesEstimatedCost",
      "Resource": "*"
    }
  ]
}
JSON

# GitHub の OIDC プロバイダーは、アカウントに 1 つだけ作れる。一覧に token.actions.githubusercontent.com があれば、次の create は省く。
aws iam list-open-id-connect-providers
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com

aws iam create-role --role-name pricing-calculator-cost-gate \
  --assume-role-policy-document file://.plan/trust.json
aws iam put-role-policy --role-name pricing-calculator-cost-gate \
  --policy-name estimate-only --policy-document file://.plan/permission.json

# ロールの ARN を、リポジトリのシークレットに登録する。
aws iam get-role --role-name pricing-calculator-cost-gate --query Role.Arn --output text \
  | tr -d '\n' | gh secret set COST_GATE_ROLE_ARN -R "$REPO"
```

ワークフローは、次の順に実行します。

1. `COST_GATE_ROLE_ARN` があるかを確かめる。なければ、見積もりをしていないことを警告で表示して終わる
2. 認証情報を受け取る前に、`sample/` の計画を作る
3. ロールの一時的な認証情報（15 分）を受け取り、`estimate_plan.py --limit 10` を実行する

終了コードが 0 以外なら、PR のチェックが失敗になります。見積もりの表は、ログと、実行の概要のページ（Summary）に出ます。

| PR の内容 | 見積もり | チェック |
| --- | --- | --- |
| (a) ふだんの構成 | 1.47 USD／月 | 成功 |
| (b) `add_nat_and_rds` の既定値を `true` に変える | 52.80 USD／月 | 失敗 |

![ふだんの構成の PR のチェック。見積もりのジョブが成功した](images/06-pr-check-pass.png)

![NAT ゲートウェイと RDS を足した PR のチェック。見積もりのジョブが終了コード 1 で失敗した](images/07-pr-check-stop.png)

失敗した実行のログの終わりは、次のとおりです。

```text
合計: 52.80 USD／月（上限 10 USD）
判定: 停止
  - 月額 52.80 USD が、上限の 10 USD を超えている
##[error]Process completed with exit code 1.
```

チェックの失敗だけでは、マージはできます。マージも止める場合は、ブランチの保護の設定で、このチェックを必須にします。このワークフローは `paths` で対象を絞っているため、ほかの変更の PR では動かず、必須にすると待ち続けます。必須にするときは `paths` を外してください。

※シークレットがない場合、チェックの結果は成功になります。フォークからの PR にはシークレットが渡らないため、この場合に当たります。見積もったかどうかは、警告の有無で確かめてください。

### テスト

AWS を呼ばない試験です。API の応答は差し替えています。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
uv run pytest
```

## 結果のまとめ

| 確かめたいこと | 結果 |
| --- | --- |
| 1. 公開されている単価で計算した額と合うか | 単価が 1 つの項目は合う。段階で単価が変わる項目は、境目をまたぐ量を 1 行で渡すと合わない。段階ごとに分けて渡すと合う |
| 2. 上限を超える変更を、作る前に止められるか | 止められる。PR のチェックが失敗になり、どの項目がいくらかを表で見られる |
| 3. 計算できない項目があるときに、安く見えたまま通らないか | 合計だけを見ると通る。`errors` と、対応表にないリソースも見て判定すると止まる |

### 実用に耐えるか

検証用の環境で「時間で料金がかかるものが足された」ことに気づく用途には使えます。請求額の予測には使えません。

任せられること:

- 単価の取得と、項目ごとの費用の計算
- 上限との比較と、計算できない項目がある変更の停止

人間が決めること:

- 1 か月の使用量（`usage.toml`）と、上限の額
- リソースと料金の項目の対応（`mapping.py`）。1 つのリソースから何種類の料金が出るかは、API も計画も教えない
- 料金がかからないとみなすリソースの一覧と、料金が変わる設定の一覧

### この見積もりに入っていないもの

- 税と、契約の割引。`rateType` は、割引の前の公開の料金を使う `BEFORE_DISCOUNTS` だけを使っています。API には、ほかに `AFTER_DISCOUNTS` と `AFTER_DISCOUNTS_AND_COMMITMENTS` があります。
- アカウント全体の無料枠（Lambda の 100 万リクエスト、転送の 100 GB など）。実際の請求より高く出ます。
- RDS の T クラスの CPU クレジット
- 計画に書いていないロググループの料金。Lambda の実行ロールにロググループを作る権限があると、自動で作られて料金がかかる
- アベイラビリティーゾーンをまたぐ転送、Secrets Manager と KMS の API の呼び出し

RDS の延長サポート（標準サポートが終わった版を使い続けるときの料金）は、`engine_lifecycle_support` を書かないと有効になります（[RDS のユーザーガイド](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/extended-support-creating-db-instance.html)）。そのため、MySQL と PostgreSQL は、この設定で無効にしてあるときだけ計算し、それ以外は「計算できない項目」として止めます。

### 確かめていないこと

- `dynamic` ブロックの数が、計画の時点で決まっていない場合。計画の JSON からは、書いていない設定と見分けられない
- 作成済みのリソースがある環境の計画（今回の計画は、すべて新しく作るリソース）。作成済みの場合に入る既定の値は、試験でだけ確かめた
- 実際の請求額との比較
- オレゴン以外のリージョンの対応表
- 1 秒あたりの API の呼び出しの上限

## 費用

0 USD です。見本のリソースは作っていません。手順 7 の IAM ロールと OIDC プロバイダーに料金はかかりません。見積もりの API は追加の料金なしで使え（[発表](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-pricing-calculator-api/)）、公開の料金表は認証なしで取得できます。

## 片付け

手順 7 で作ったものを削除します。

```bash
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
gh secret delete COST_GATE_ROLE_ARN -R "$REPO"
aws iam delete-role-policy --role-name pricing-calculator-cost-gate --policy-name estimate-only
aws iam delete-role --role-name pricing-calculator-cost-gate
# ほかのワークフローが使っている場合は、プロバイダーを削除しない。
aws iam delete-open-id-connect-provider \
  --open-id-connect-provider-arn "arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com"
```

手元のファイルは、次のコマンドで消せます。

```bash
rm -r .plan sample/.build sample/.terraform .venv
```

## 参考資料

- [AWS Pricing Calculator now estimates workload costs through a new API（発表）](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-pricing-calculator-api/)
- [GetUsageLinesEstimatedCost（API リファレンス）](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_AWSBCMPricingCalculator_GetUsageLinesEstimatedCost.html)
- [get_usage_lines_estimated_cost（boto3）](https://docs.aws.amazon.com/boto3/latest/reference/services/bcm-pricing-calculator/client/get_usage_lines_estimated_cost.html)
- [Understanding rates, discounts, and purchase commitments](https://docs.aws.amazon.com/cost-management/latest/userguide/pc-rates-discounts.html)
- [Getting price list files manually](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-the-aws-price-list-bulk-api-fetching-price-list-files-manually.html)
- [Finding prices in the service price list file](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/finding-prices-in-service-price-list-files.html)
- [Configuring OpenID Connect in Amazon Web Services（GitHub Docs）](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- [Terraform: JSON Output Format](https://developer.hashicorp.com/terraform/internals/json-format)
