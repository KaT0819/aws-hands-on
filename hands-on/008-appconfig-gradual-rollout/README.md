# 008 AppConfig で、新機能を少しずつ公開し、エラーが増えたら自動で戻す

ネットショップの注文処理に、会員ランクごとの新しい割引の計算を公開したい場面を考えます。
試験は通りましたが、一部の注文（ゲストの注文）でだけエラーになる不具合が残っています。全員に影響が広がる前に止めたいとします。

AWS AppConfig のフィーチャーフラグで、割合を決めて少しずつ公開し、CloudWatch のアラームで自動的に前の設定へ戻します。100 人分の注文を流しながら公開し、次の 3 つを測ります。

1. 不具合のある機能を公開したとき、何分で自動で前の状態に戻るか
2. 影響を受ける人は、一度に全員へ公開した場合と比べてどのくらい減るか
3. 公開の途中で、同じ人に新しい計算と古い計算が入れ替わって出ないか

- 対象: AWS AppConfig（フィーチャーフラグ、公開の戦略、自動の切り戻し、AppConfig Agent の Lambda 拡張）、AWS Lambda、Amazon CloudWatch
- 確かめた日: 2027-01-01（Terraform 1.17.3、AWS プロバイダー 6.75.0、boto3 1.45.11、AppConfig Agent の Lambda 拡張 2.0.31930）
- 作業の記録: [log.md](log.md)

## 構成

![実行する PC から、AppConfig の公開を始め、100 人分の注文を Lambda の関数に送る構成。関数は、同じ実行環境で動く AppConfig Agent から、人の ID ごとに新旧どちらかの設定を受け取る。ゲストの注文のエラーで CloudWatch のアラームが ALARM になると、AppConfig が設定を前の版に戻す](docs/architecture.svg)

- **フィーチャーフラグ**: コードを配り直さずに、機能のオンとオフや、機能が使う値を変えるための設定です。ここでは `new_discount` という 1 つのフラグに、会員ランクごとの割引率を属性として持たせています。
- **公開の戦略（deployment strategy）**: 新しい設定を、どのくらいの割合に、どのくらいの時間をかけて配るかの決まりです。
- **AppConfig Agent の Lambda 拡張**: 関数と同じ実行環境で動き、設定の問い合わせと保存を受け持つプログラムです。関数は `localhost:2772` に問い合わせます。実行環境ごとに 1 つずつ動きます。
- 公開の URL（API Gateway、関数 URL）は作りません。注文は、PC のスクリプトから SDK で関数を呼んで流します。

### フラグの 3 つの版

| 版 | 内容 | ゴールド（20 人） | シルバー（50 人） | ゲスト（30 人） |
| --- | --- | --- | --- | --- |
| `off` | 新しい計算はオフ。全員一律 | 3% | 3% | 3% |
| `buggy` | 新しい計算はオン。ゲストの割引率が入っていない | 15% | 10% | エラー |
| `fixed` | 新しい計算はオン。ゲストの割引率を足した | 15% | 10% | 5% |

![buggy の版の中身を CLI で表示した出力。new_discount の値は enabled、gold_percent、silver_percent の 3 つで、guest_percent がない](images/10-buggy-flag-values.png)

割引率の入れ忘れは、属性に `required` を付ければ、設定を作る時点で見つけられます（確かめた結果は [log.md](log.md) の 20）。ここでは、検証で見つけられなかった不具合の代わりとして使うため、`required` を付けていません。

## 結果のまとめ

| 公開のしかた | アラームの条件 | エラーになった人 | エラーの注文 | 最初のエラーから戻るまで |
| --- | --- | --- | --- | --- |
| 一度に全員（1 回） | 3 分続けてエラー | 30%（30 人） | 531 件 | 158 秒 |
| 一度に全員（3 回） | 1 分でもエラー | 30%（30 人） | 131〜271 件 | 32〜79 秒 |
| 少しずつ、`Entity-Id` あり（1 回） | 3 分続けてエラー | 5%（5 人） | 49 件 | 164 秒 |
| **少しずつ、`Entity-Id` あり（6 回）** | 1 分でもエラー | **2%（2 人）** | 8〜15 件 | 26〜68 秒 |
| 少しずつ、`Entity-Id` なし（3 回） | 1 分でもエラー | 28〜30%（28〜30 人） | 46〜141 件 | 26〜88 秒 |

1. **何分で戻るか**: 1 分でもエラーが出たら ALARM になる条件で、最初のエラーから 26〜88 秒でした。
2. **影響を受ける人はどのくらい減るか**: 30% から 2% に減りました。ただし、`Entity-Id` を付けない場合は 28〜30% で、ほとんど減りません。
3. **新旧が入れ替わって出ないか**: `Entity-Id` を付けると 0%、付けないと 100%（全員）に、新しい計算のあとで古い計算が出ました。

実際に使う場合に、人間が決めることは次のとおりです。

- **何を単位に割合を掛けるか**: 人ごとに割合を掛けるには、`Entity-Id` に人の ID を渡す。渡さない場合は、AppConfig Agent の数（Lambda では実行環境の数）に対する割合になる。
- **次の割合へ進む間隔**: 戻るまでにかかる最長の時間より長くする。今回は 2 分間隔に対して最長 88 秒で、最初の 10% の人だけに影響が収まった。
- **アラームの条件**: 1 件のエラーで戻る条件は、もともとエラーが 0 件の処理でしか使えない。普段からエラーが出る処理では、件数や割合のしきい値を決める。
- **公開する時間帯**: 注文がない時間に公開すると、不具合があっても見つからない（`notBreaching`）か、不具合がなくても戻される（`missing`）。

今回は結果を早く見るために、100% になるまでを 10 分、そのあとの見張りを 5 分にしています。AWS が推奨する戦略は、20 分と 10 分（`AppConfig.Canary10Percent20Minutes`）です。本番では、これより短くしないほうが安全です。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: `us-west-2`（オレゴン）
- 実行環境: Terraform 1.17、Python 3.15、uv
- 必要な権限（IAM のアクション）
  - AppConfig（`appconfig:`）: アプリケーション、環境、設定プロファイル、設定の版、公開の戦略の作成・読み取り・更新・削除（`CreateApplication`、`GetApplication`、`UpdateApplication`、`DeleteApplication`、`CreateEnvironment`、`GetEnvironment`、`UpdateEnvironment`、`DeleteEnvironment`、`CreateConfigurationProfile`、`GetConfigurationProfile`、`UpdateConfigurationProfile`、`DeleteConfigurationProfile`、`CreateHostedConfigurationVersion`、`GetHostedConfigurationVersion`、`DeleteHostedConfigurationVersion`、`CreateDeploymentStrategy`、`GetDeploymentStrategy`、`UpdateDeploymentStrategy`、`DeleteDeploymentStrategy`）、公開の開始・読み取り・停止（`StartDeployment`、`GetDeployment`、`ListDeployments`、`StopDeployment`）、タグ（`TagResource`、`ListTagsForResource`）
  - CloudWatch（`cloudwatch:`）: `PutMetricAlarm`、`DescribeAlarms`、`DescribeAlarmHistory`、`DeleteAlarms`、`TagResource`、`ListTagsForResource`
  - Lambda（`lambda:`）: `CreateFunction`、`GetFunction`、`GetFunctionCodeSigningConfig`、`ListVersionsByFunction`、`UpdateFunctionCode`、`UpdateFunctionConfiguration`、`DeleteFunction`、`InvokeFunction`、`TagResource`、`ListTags`、`GetLayerVersion`（AWS が公開しているレイヤーを付けるため）
  - IAM（`iam:`）: `CreateRole`、`GetRole`、`UpdateAssumeRolePolicy`、`DeleteRole`、`PutRolePolicy`、`GetRolePolicy`、`DeleteRolePolicy`、`ListRolePolicies`、`ListAttachedRolePolicies`、`ListInstanceProfilesForRole`、`TagRole`、`PassRole`（関数用のロールと、AppConfig 用のロールを渡すため）
  - CloudWatch Logs（`logs:`）: `CreateLogGroup`、`DescribeLogGroups`、`PutRetentionPolicy`、`DeleteLogGroup`、`TagResource`、`ListTagsForResource`
  - Systems Manager（`ssm:`）: `GetParameter`（Lambda 拡張の最新の ARN を読むため）
  - アクション名は、公式の [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/reference_policies_actions-resources-contextkeys.html) で確かめた。1 つずつ権限を外して確かめてはいない

### 作られるリソース

`infra/` の Terraform が、次の 15 個を作ります。

- AppConfig: アプリケーション 1、環境 1、設定プロファイル 1、設定の版 3、公開の戦略 2
- Lambda の関数 1（Python 3.15、ARM64）、ロググループ 1（保持 1 日）
- CloudWatch のアラーム 1（関数の `Errors`）
- IAM ロール 2（関数用、AppConfig がアラームを読むためのもの）と、それぞれのインラインポリシー

`plan` には、ほかに `terraform_data` が 3 つ出ます。設定の版の中身を比べるための、Terraform の中だけのデータです（理由は [log.md](log.md) の 11）。

## 手順と結果

### 1. 準備

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/008-appconfig-gradual-rollout/ で実行する。Python 3.15 の環境と boto3 を入れる。
uv sync
terraform -chdir=infra init
```

### 2. リソースを作り、機能がオフの状態で注文を流す

最初は、アラームの条件を CloudWatch の推奨（3 分続けてエラーが出たら ALARM）に、データがない区間の扱いと問い合わせの間隔を既定の値にします。

```bash
terraform -chdir=infra apply \
  -var alarm_periods=3 -var alarm_missing_data=missing -var poll_interval_seconds=45

# 版 1（機能はオフ）を公開する。
uv run python run_rollout.py deploy --to off --strategy instant --no-orders
# 100 人分の注文を 1 回ずつ流す。
uv run python run_rollout.py orders
```

```text
流した注文: 100 件（エラー 0 件）
新しい計算が出た人: 0%（100 人中 0 人）
エラーになった人: 0%（100 人中 0 人）
```

全員の注文が、これまでの計算（3% 引き）で成功しました。

### 3. 不具合のある設定を、一度に全員へ公開する

```bash
# 公開の 3 分前から注文を流し始め、いつもの注文がある状態を作る。
uv run python run_rollout.py deploy --to buggy --strategy all-at-once --warmup 180
```

![一度に全員へ公開した実行結果。公開の開始から 2 分 49 秒でアラームが ALARM になり、2 分 52 秒に設定が戻った。ゲスト 30 人の全員がエラーになった](images/01-all-at-once-before.png)

- ゲスト 30 人の全員（全体の 30%）がエラーになりました。
- 設定が戻ったのは 2 分 52 秒後です。アラームが `ALARM` になってから 3 秒で戻っていて、時間の大半は、アラームが `ALARM` になるまでの待ち時間でした。
- 設定が戻ってから、最後のエラーまでに 22 秒かかりました。AppConfig Agent は、次に問い合わせるまで、前に受け取った設定を使い続けます。

### 4. 不具合のある設定を、少しずつ公開する（調整の前）

#### 注文がない時間に公開すると、エラーが 0 件でも戻される

注文を止めて約 10 分待ってから、注文を流さずに公開しました。

```bash
uv run python run_rollout.py deploy --to buggy --strategy gradual --no-orders
```

![注文がない時間の公開の実行結果。アラームが INSUFFICIENT_DATA の状態で公開を始めると、7 秒後に設定が戻された](images/02-no-orders-insufficient-data.png)

関数が 1 回も呼ばれていないのに、7 秒で戻されました。公開の記録は `in alarm` と書いていますが、アラームの状態は `INSUFFICIENT_DATA`（データ不足）です。

- Lambda の `Errors` は、関数が呼ばれた時間にだけ記録されます。注文がない時間はデータが欠け、CloudWatch の既定（`missing`）では、アラームがデータ不足になります。
- AppConfig は、アラームが `ALARM` のときだけでなく、`INSUFFICIENT_DATA` のときも設定を戻します（[公式の説明](https://docs.aws.amazon.com/appconfig/latest/userguide/monitoring-deployments.html)）。

データがない区間を「正常」と数える設定（`notBreaching`）に変えます。

```bash
terraform -chdir=infra apply \
  -var alarm_periods=3 -var alarm_missing_data=notBreaching -var poll_interval_seconds=45
uv run python run_rollout.py deploy --to buggy --strategy gradual --no-orders
```

![データがない区間を正常と数える設定に変えたあとの実行結果。戻されずに、10%、20%、40%、80%、100% と進み、15 分 7 秒で完了した](images/03-no-orders-not-breaching.png)

戻されずに完了しました。ただし、**不具合のある設定が、1 件の注文でも確かめられないまま、全員に公開されています。** 公開は、注文が十分にある時間に始める必要があります。

#### 注文がある時間に公開する

```bash
# 機能をオフに戻してから、注文を流しながら公開する。
uv run python run_rollout.py deploy --to off --strategy instant --no-orders
uv run python run_rollout.py deploy --to buggy --strategy gradual
```

![注文を流しながら少しずつ公開した実行結果。20% まで進んだところでアラームが ALARM になり、5 分 2 秒に設定が戻った。エラーになった人は 100 人中 5 人](images/04-gradual-before.png)

- エラーになった人は 5%（5 人）で、一度に全員へ公開した場合の 30%（30 人）から減りました。
- 最初のエラーから設定が戻るまでに 2 分 44 秒かかり、その間に公開の割合が 10% から 20% へ進みました。3 分続けてエラーが出るのを待つ間に、影響を受ける人が増えています。

### 5. アラームの条件と問い合わせの間隔を調整して、もう一度公開する

```bash
# 既定の変数の値（1 分でもエラーが出たら ALARM、データがない区間は正常、15 秒ごとに問い合わせ）にする。
terraform -chdir=infra apply
uv run python run_rollout.py deploy --to buggy --strategy gradual
```

![調整したあとの実行結果。10% の段階でアラームが ALARM になり、2 分 32 秒に設定が戻った。エラーになった人は 100 人中 2 人](images/05-gradual-after.png)

10% の段階で戻り、エラーになった人は 2%（2 人）でした。開始の時刻などを変えて 6 回くり返しましたが、どれも 2 人です。

![公開の開始からの時間ごとに、新しい計算が出た注文とエラーになった注文の割合を描いた図。一度に全員へ公開すると、新しい計算が 100%、エラーが約 30% になり、2 分 52 秒に戻った。少しずつ公開し、1 分でもエラーが出たら ALARM にすると、約 10% で止まり、2 分 32 秒に戻った](images/06-impact-over-time.png)

同じ条件で一度に全員へ公開した場合は、戻るのが速くなっても、ゲスト 30 人の全員がエラーになりました。

#### 戻るまでの時間が 26〜88 秒とばらつく理由

アラームの評価は 1 分に 1 回で（[公式の説明](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-evaluation.html)）、そのとき見るのは、直前に終わった 1 分間のエラーの数です。今回のアラームは、毎分 12 秒に評価されていました。

![CloudWatch が描いた、関数の 1 分ごとのエラーの数のグラフ。一度に全員へ公開した 3 回は 100 件以上、少しずつ公開した 3 回は数件のエラーが出ている。ALARM の区間（赤い帯）は、どれも毎分 12 秒に始まっている](images/09-alarm-graph.png)

| 内訳 | 時間 |
| --- | --- |
| 最初のエラーから、アラームが `ALARM` になるまで | 17〜73 秒 |
| `ALARM` から、AppConfig が設定を戻すまで | 1〜14 秒 |
| 設定が戻ってから、最後のエラーまで（Agent が次に問い合わせるまで） | 最長 14 秒 |

### 6. 同じ人に新旧が入れ替わって出ないかを、`Entity-Id` の有無で比べる

```bash
# 付けない場合（不具合のある設定と、直した設定）
uv run python run_rollout.py deploy --to buggy --strategy gradual --entity-id off
uv run python run_rollout.py deploy --to fixed --strategy gradual --entity-id off
# 元に戻す
uv run python run_rollout.py deploy --to off --strategy instant --no-orders
# 付ける場合
uv run python run_rollout.py deploy --to fixed --strategy gradual --entity-id on
```

![10 人の注文ごとに、古い計算と新しい計算のどちらが出たかを点で並べた図。Entity-Id を付けない場合は、40% から 100% になるまでの間、同じ人に新旧が入れ替わって出る。付ける場合は、1 人につき 1 回だけ切り替わる](images/08-switching-with-and-without-entity-id.png)

どちらも 15 分で 100% まで進み、エラーは 0 件で完了しました。

- **付けない場合**: 公開の記録は 10%、20% と進みますが、40% になるまで、新しい計算は誰にも出ませんでした。40% になると、4 つの実行環境のうち 2 つが新しい計算を返し始めます。注文のたびに違う実行環境で処理されるため、全員に新旧が入れ替わって出ました（1 人で最大 17 回）。
- **付ける場合**: 新しい計算が出た人は、10%、20%、40%、80% の段階で 8 人、17 人、37 人、80 人でした。入れ替わりは 0 人です。

割合の単位は、[公式の説明](https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-creating-deployment-strategy.html)では「セッションごと、または、自分で決めた対象ごと（entity-based deployments）」とされています。Lambda では、実行環境ごとに動く AppConfig Agent がセッションに当たります。

#### 最初の 10% に選ばれる人は、`Entity-Id` で決まる

`Entity-Id` に人の ID だけを使うと、最初の 10% は、7 回の公開すべてで同じ 8 人でした。毎回同じ人が、先に影響を受けます。公開の名前を前に足すと、別の 11 人になりました（前の 8 人との重なりは 0 人）。

```bash
# Entity-Id を「discount-2:user-001」のような形にする。
uv run python run_rollout.py deploy --to off --strategy instant --no-orders
uv run python run_rollout.py deploy --to buggy --strategy gradual --rollout-name discount-2
```

名前は、1 回の公開の途中で変えないでください。同じ人に新旧が入れ替わって出るおそれがあります。

### テスト

AWS を呼ばない処理（割引の計算、注文の送り方、結果の数え方、費用の計算）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
python3.15 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## 結果の補足

### 公開の記録を CLI で見る

公開ごとの状態と、割合が変わった時刻は、AppConfig に残ります。

```bash
export APP_ID=$(terraform -chdir=infra output -raw application_id)
export ENV_ID=$(terraform -chdir=infra output -raw environment_id)
aws appconfig list-deployments --application-id $APP_ID --environment-id $ENV_ID
aws appconfig get-deployment --application-id $APP_ID --environment-id $ENV_ID --deployment-number 10
```

![公開 1〜22 の一覧。不具合のある設定の公開は、注文を流さなかった公開 4 を除いて ROLLED_BACK になり、直した設定の公開 16 と 20 は COMPLETE になっている](images/11-deployments.png)

![公開 10 の記録。10% に達した 30 秒後に、アラームをきっかけに ROLLBACK_COMPLETED になっている](images/12-deployment-rolled-back.png)

![公開 20 の記録。10% から 100% まで進み、5 分間の見張りのあとに DEPLOYMENT_COMPLETED になっている](images/13-deployment-complete.png)

### この測り方の範囲

- 100 人が、それぞれ約 10 秒ごとに注文し続ける条件です。注文の間隔が長ければ、戻るまでにエラーになる人の数は変わります。
- 一度に動く実行環境は 4 つです。実行環境が増えれば、`Entity-Id` を付けない場合の割合は、公開の記録の割合に近づくと考えられます（確かめていません）。
- 切り戻しのあと、応答の `Configuration-Version` ヘッダーは前の番号に戻りませんでした。新旧の判定には、フラグの `enabled` の値を使っています（[log.md](log.md) の 9）。

## 費用

| 対象 | 課金の単位 |
| --- | --- |
| AppConfig | 設定の問い合わせ 1 回あたり 0.0000002 USD、設定の受け取り 1 回あたり 0.0008 USD（[料金](https://aws.amazon.com/systems-manager/pricing/)） |
| Lambda | 要求 100 万件あたり 0.20 USD、1 GB 秒あたり 0.0000133334 USD（ARM64。[料金](https://aws.amazon.com/lambda/pricing/)） |
| CloudWatch | アラーム、ログの量に従う（[料金](https://aws.amazon.com/cloudwatch/pricing/)） |

注文を合計 76,236 件流して、全体で 0.3 USD 未満でした。次の値からの計算で、請求の画面では確かめていません。

- Lambda: 76,236 件 × 0.3 秒 × 256 MB で、約 0.09 USD（平均の実行時間は 0.25 秒）
- AppConfig: 設定の受け取りを 176 回と多めに数えて、約 0.14 USD（実行環境 4 つ × 公開 22 回 × 2）。問い合わせは約 5,000 回で、0.01 USD 未満
- CloudWatch: アラーム 1 つを半日分と、ログ約 30 MB で、0.03 USD 未満

## 片付け

AppConfig の削除保護が有効なアカウントでは、直近に設定を取得した環境と設定プロファイルの削除がエラーになります（既定では 60 分以内）。最後に注文を流してから 60 分以上あけて実行します。

**次の操作は、このハンズオンのリソースを削除します。取り消せません。**

```bash
# 削除の対象を確かめる。
terraform -chdir=infra state list
terraform -chdir=infra destroy

# 残りがないことを確かめる。どれも空で返る。
aws appconfig list-applications --query 'Items[?contains(Name,`hands-on-008`)].Name'
aws appconfig list-deployment-strategies --query 'Items[?contains(Name,`hands-on-008`)].Name'
aws lambda list-functions --query 'Functions[?contains(FunctionName,`hands-on-008`)].FunctionName'
aws cloudwatch describe-alarms --alarm-name-prefix hands-on-008 --query 'MetricAlarms[].AlarmName'
aws logs describe-log-groups --query 'logGroups[?contains(logGroupName,`hands-on-008`)].logGroupName'
aws iam list-roles --query 'Roles[?contains(RoleName,`hands-on-008`)].RoleName'
```

## 参考資料

- [Working with deployment strategies](https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-creating-deployment-strategy.html)
- [Monitoring deployments for automatic rollback](https://docs.aws.amazon.com/appconfig/latest/userguide/monitoring-deployments.html)
- [Using AWS AppConfig Agent for user- or entity-based gradual deployments](https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-agent-how-to-use.html#appconfig-entity-based-gradual-deployments)
- [Using AWS AppConfig Agent with AWS Lambda](https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-integration-lambda-extensions.html)
- [Recommended alarms（Lambda）](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Best_Practice_Recommended_Alarms_AWS_Services.html#Lambda)
- [Configuring how CloudWatch alarms treat missing data](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html)
