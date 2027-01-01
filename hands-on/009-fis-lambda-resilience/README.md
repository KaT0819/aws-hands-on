# 009 Fault Injection Service で、わざと障害を起こして、備えが効くかを確かめる

ネットショップの商品ページが、「おすすめ商品」を返す別の関数を呼んでいる場面を考えます。おすすめは、なくても買い物はできます。おすすめの関数が遅くなったり失敗したりしたときに、商品ページまで開けなくなるのを防ぎたいとします。

AWS Fault Injection Service（FIS）で、おすすめの関数に遅延とエラーをわざと起こし、次の 3 つを確かめるハンズオンです。

1. おすすめの関数が遅い・失敗するとき、対策のない商品ページはどうなるか
2. 待つ時間の上限、再試行、代わりの表示で、どこまで防げるか
3. 影響が大きくなりすぎたとき、実験を自動で止められるか

- 対象: AWS Fault Injection Service、AWS Lambda、Amazon CloudWatch
- 確かめた日: 2027-01-01（Terraform 1.17.3、AWS プロバイダー 6.75.0、Python 3.15、boto3 1.45.11、FIS の Lambda 拡張 1.0.6）
- 作業の記録: [log.md](log.md)

## 構成

![実行する PC から商品ページの関数を呼び、商品ページの関数がおすすめの関数を呼ぶ構成。FIS は障害の設定を S3 に書き、おすすめの関数に付けた拡張がそれを読んで、応答を遅くするか失敗させる。商品ページのエラーが増えると、CloudWatch のアラームが実験を止める](docs/architecture.svg)

- FIS は、障害の設定を S3 のバケットに書きます。おすすめの関数に付けた FIS の拡張（Lambda のレイヤー）が、その設定を定期的に読み、関数の開始を遅らせるか、結果をエラーに変えます。関数のコードには、障害のための処理を書きません。
- 実験の内容（対象、障害の種類、割合、長さ、止める条件）は、実験テンプレートに書きます。対象は、おすすめの関数の ARN で 1 つだけ指定します。
- 商品ページの関数は、おすすめの取得に失敗したときの備えを 6 種類持ち、要求の `strategy` で切り替えます。同じ障害の中で順番に呼び、条件をそろえて比べます。

### 比べる備え

| `strategy` | 待つ時間の上限 | 呼ぶ回数 | 取れなかったとき |
| --- | --- | --- | --- |
| `none`（対策なし） | SDK の既定（60 秒） | 1 回（SDK の既定の再試行は残りますが、関数のエラーと遅延には働きません） | ページも失敗する |
| `timeout`（a） | 0.5 秒 | 1 回 | ページも失敗する |
| `retry`（b） | 0.5 秒 | 最大 3 回 | ページも失敗する |
| `fallback`（c） | 0.5 秒 | 最大 3 回 | おすすめなしで表示する |
| `fallback-no-retry`（c'） | 0.5 秒 | 1 回 | おすすめなしで表示する |
| `fallback-retry-errors`（d、既定） | 0.5 秒 | エラーのときだけ最大 3 回。時間切れなら再試行しない | おすすめなしで表示する |

### 実験

| 名前 | 障害 | 割合 | 長さ | 止める条件 |
| --- | --- | --- | --- | --- |
| `delay-100` | おすすめの関数の開始を 2 秒遅らせる | 100% | 3 分 | スロットリングが 1 件以上 |
| `error-100` | おすすめの関数の結果をエラーに変える | 100% | 2 分 | スロットリングが 1 件以上 |
| `delay-50` | 2 秒の遅延 | 50% | 3 分 | スロットリングが 1 件以上 |
| `error-50` | エラー | 50% | 3 分 | スロットリングが 1 件以上 |
| `error-stop` | エラー | 100% | 最大 5 分 | 商品ページのエラーが、アラームの 1 区間に 5 件以上 |

備えを比べる実験では、対策のない商品ページをわざと失敗させます。商品ページのエラーで止めると比べられないため、Lambda の同時実行の上限に達したことを示すスロットリングを、止める条件にしています。

## 前提

- AWS アカウントと、`hands-on` という名前の AWS CLI のプロファイル
- リージョン: オレゴン（`us-west-2`）
- 実行環境: Terraform 1.17、Python 3.15、uv
- Lambda の同時実行に、4 以上の空きがあること（商品ページとおすすめの関数を、合わせて最大 4 つまで同時に動かします）
- 必要な権限（IAM のアクション）:
  - Lambda の関数の作成・読み取り・更新・削除（`lambda:CreateFunction`、`GetFunction`、`GetFunctionCodeSigningConfig`、`ListVersionsByFunction`、`UpdateFunctionCode`、`UpdateFunctionConfiguration`、`DeleteFunction`）と、拡張のレイヤーの読み取り（`lambda:GetLayerVersion`）、関数の呼び出し（`lambda:InvokeFunction`）
  - 拡張の ARN が入ったパラメータの読み取り（`ssm:GetParameter`）
  - S3 バケットの作成・読み取り・削除（`s3:CreateBucket`、`GetBucket*`、`GetEncryptionConfiguration`、`GetLifecycleConfiguration`、`GetReplicationConfiguration`、`GetAccelerateConfiguration`、`PutBucketPublicAccessBlock`、`PutBucketTagging`、`ListBucket`、`ListBucketVersions`、`DeleteObject`、`DeleteObjectVersion`、`DeleteBucket`）
  - IAM ロールとインラインポリシーの作成・読み取り・更新・削除（`iam:CreateRole`、`GetRole`、`UpdateAssumeRolePolicy`、`DeleteRole`、`PutRolePolicy`、`GetRolePolicy`、`DeleteRolePolicy`、`ListRolePolicies`、`ListAttachedRolePolicies`、`ListInstanceProfilesForRole`）と、`iam:PassRole`（Lambda 用と FIS 用のロールを、それぞれのサービスに渡す）
  - FIS の実験テンプレートの作成・読み取り・更新・削除（`fis:CreateExperimentTemplate`、`GetExperimentTemplate`、`UpdateExperimentTemplate`、`DeleteExperimentTemplate`）と、実験の開始・確認・停止（`fis:StartExperiment`、`GetExperiment`、`ListExperiments`、`StopExperiment`）
  - 片付けのあとの確認（`lambda:ListFunctions`、`s3:ListAllMyBuckets`、`iam:ListRoles`、`fis:ListExperimentTemplates`）
  - 最初の実験で作られるサービスリンクロールの作成と、片付けでの削除（`iam:CreateServiceLinkedRole`、`DeleteServiceLinkedRole`、`GetServiceLinkedRoleDeletionStatus`）
  - CloudWatch のアラームの作成・読み取り・削除（`cloudwatch:PutMetricAlarm`、`DescribeAlarms`、`DescribeAlarmHistory`、`DeleteAlarms`）
  - ロググループの作成・読み取り・更新・削除（`logs:CreateLogGroup`、`DescribeLogGroups`、`PutRetentionPolicy`、`DeleteLogGroup`）
  - タグを付ける操作と読む操作（`lambda:TagResource`、`ListTags`、`iam:TagRole`、`fis:TagResource`、`ListTagsForResource`、`cloudwatch:TagResource`、`ListTagsForResource`、`logs:TagResource`、`ListTagsForResource`）
  - アクション名は、公式の [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/reference_policies_actions-resources-contextkeys.html) で確かめられます。Terraform のプロバイダーが実際に呼ぶ操作を、1 つずつ権限を外して確かめてはいません

### 作られるリソース

`infra/` の Terraform が、次の 19 個を作ります。

- Lambda の関数 2（商品ページ、おすすめ。Python 3.15、ARM64）と、ロググループ 2（保持 1 日）
- S3 バケット 1（障害の設定の受け渡し用）と、公開を禁止する設定 1
- IAM ロール 3（商品ページ用、おすすめ用、FIS 用）と、それぞれのインラインポリシー 3
- CloudWatch のアラーム 2（スロットリング、商品ページのエラー）
- FIS の実験テンプレート 5

ほかに、最初の実験を始めたときに、FIS のサービスリンクロール `AWSServiceRoleForFIS` が自動で作られます（すでにあるアカウントでは、そのまま使われます）。

## 手順

### 1. 準備

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2

# hands-on/009-fis-lambda-resilience/ で実行する。Python 3.15 の環境と boto3 を入れる。
uv sync
```

### 2. リソースを作る

最初は、FIS の拡張が設定を読みに行く間隔を、拡張の既定と同じ 60 秒にします。

```bash
terraform -chdir=infra init
terraform -chdir=infra apply -var slow_poll_seconds=60
```

FIS の拡張を使うために、おすすめの関数には次の 3 つを設定しています（`infra/main.tf`）。

- レイヤー: AWS が公開している FIS の拡張。ARN は、公開のパラメータ `/aws/service/fis/lambda-extension/AWS-FIS-extension-arm64/1.x.x` から読みます。
- 環境変数 `AWS_FIS_CONFIGURATION_LOCATION`: 障害の設定を置く S3 の場所の ARN
- 環境変数 `AWS_LAMBDA_EXEC_WRAPPER`: `/opt/aws-fis/bootstrap`

### 3. 障害がないときの表示を測る

```bash
uv run python run_experiment.py baseline --before 40
```

`run_experiment.py` は、商品ページの関数を呼び続け、備えごとに、表示できた割合と表示の時間を集計します。表示の時間は、商品ページの関数の実行時間（ログの `REPORT` の行の `Duration`）です。PC とリージョンの間の通信の時間は含みません。

### 4. 対策のない商品ページで、おすすめの関数を遅くする

```bash
uv run python run_experiment.py delay-100 --strategies none --label 1-delay-poll-60 --after 60
```

実験を始める前に、次の 5 つを確かめます。1 つでも合わなければ始めません。

- 対象が、おすすめの関数 1 つだけで、ARN で指定されている
- アクションが、`aws:lambda:` で始まるものだけである
- 止める条件に、CloudWatch のアラームが指定されている
- これまでの実験と合わせて、アクションの合計が 30 分を超えない（使った分数は `results/action-minutes.json` に記録します）
- 止める条件のアラームが、`ALARM` の状態ではない（`ALARM` なら、`OK` に戻るのを待ってから始めます）

### 5. 障害を起こして、備えを比べる

設定を読みに行く間隔を 20 秒に縮めてから、100% の障害と 50% の障害を順に起こします。20 秒より短い値は指定できません（FIS の拡張が、既定の 60 秒に戻します）。

```bash
# 間隔を、このハンズオンの既定の 20 秒に変える。
terraform -chdir=infra apply

uv run python run_experiment.py error-100 --label 2-error-100
uv run python run_experiment.py delay-100 --label 3-delay-100
uv run python run_experiment.py error-50 --label 4-error-50
uv run python run_experiment.py delay-50 --label 5-delay-50
```

続けて、おすすめなしで表示する 3 つの備えだけを比べ、1 つあたりの件数を増やします。

```bash
STRATEGIES=fallback,fallback-no-retry,fallback-retry-errors
uv run python run_experiment.py delay-100 --strategies $STRATEGIES --label 8-delay-100-d
uv run python run_experiment.py error-50 --strategies $STRATEGIES --label 9-error-50-d
uv run python run_experiment.py delay-50 --strategies $STRATEGIES --label 10-delay-50-d
```

### 6. 商品ページのエラーが増えたら、実験を止める

Lambda の標準のメトリクスで止める場合と、10 秒単位で集計できるカスタムメトリクスで止める場合を比べます。

```bash
# 標準のメトリクス（1 分ごと）のアラームで止める。
uv run python run_experiment.py error-stop --strategies none --label 6-stop-standard --after 60

# 商品ページの関数からカスタムメトリクスを出し、アラームを 10 秒ごとの集計に変える。
terraform -chdir=infra apply -var high_resolution_stop=true
uv run python run_experiment.py error-stop --strategies none --label 7-stop-high-resolution --after 60
```

### テスト

AWS を呼ばない処理（2 つの関数、集計、同時実行の枠、実験の前の検査、分数の管理）にテストがあります。GitHub Actions が、Python 3.15 を使い、このディレクトリで pytest を実行します。

```bash
python3.15 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## 結果

表示の時間は、商品ページの関数の実行時間です。障害の間の集計には、障害が確実に効いている時間（設定を読みに行く間隔に 5 秒を足したあとから、終わりの 5 秒前まで）だけを使っています。

### 障害がないとき

どの備えでも、100% 表示でき（各 29〜35 回）、中央値は 0.12 秒、95 パーセンタイルは 0.12〜0.13 秒でした。備えを足しても、障害がないときの表示は遅くなりません。

### 1. 対策のない商品ページはどうなるか

| おすすめの関数の障害 | 表示できた割合（障害の前 → 間） | 表示の時間の中央値（障害の前 → 間） |
| --- | --- | --- |
| すべての呼び出しが 2 秒遅い | 100%（124/124） → 100%（98/98） | 0.12 秒 → 2.12 秒 |
| すべての呼び出しが失敗する | 100% → 0%（0/19） | 0.12 秒 → 0.15 秒（エラーが返るまで） |

- 遅いときは、ページは開けますが、おすすめの遅れがそのまま表示の遅れになります。SDK は応答を 60 秒まで待つため、もっと長い遅延では、関数のタイムアウト（10 秒）でページも失敗する見込みです（測っていません）。
- 失敗するときは、商品の情報が取れていても、ページを 1 回も表示できません。

### 2. 待つ時間の上限、再試行、代わりの表示で、どこまで防げるか

おすすめなしで表示する備え (c)、(c')、(d) は、4 つの障害のすべてで、ページを 100% 表示できました。違いが出たのは、表示の時間と、おすすめまで表示できた割合です。

- **上限だけ (a)**: 遅延のときは、表示できた割合が 100% から 0% に下がりました。待てば開けていたページが、0.5 秒で失敗するようになるためです。
- **再試行**: 一部だけが失敗するときは効きます（エラー 50% で、50.0% から 80.5%）。すべてが失敗するときは効かず、表示の時間と、おすすめの関数の呼び出しが増えます。
- **遅いときの再試行**: 待つのをやめた呼び出しも、おすすめの関数の側では動き続けます。再試行すると、遅いときほど、呼び出し先の同時実行が増えます。
- **(d)**: 遅いときは (c') と同じ速さで、エラーのときは (c) に近い割合でおすすめを表示できました。このハンズオンでは、(d) を商品ページの関数の既定にしています。
- **(d) の弱いところ**: 一部の呼び出しだけが遅いときは、時間切れで再試行をやめるため、おすすめを表示できる割合が (c) より低くなります（遅延 50% で、90.0% に対して 37.9%）。その代わり、表示は 0.5 秒ほどで頭打ちになります（(c) は 1.87 秒。95 パーセンタイル）。

(a)〜(c') を一緒に測った結果です。

遅延 100%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| 対策なし | 100.0%（10/10） | 100.0%（10/10） | 2.12 秒 | 2.13 秒 | 1.0 回 |
| (a) 上限 | 0.0%（0/10） | 0.0%（0/10） | 0.54 秒 | 0.55 秒 | 1.0 回 |
| (b) 上限 + 再試行 | 0.0%（0/10） | 0.0%（0/10） | 1.91 秒 | 1.92 秒 | 3.0 回 |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（10/10） | 0.0%（0/10） | 1.91 秒 | 1.92 秒 | 3.0 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（10/10） | 0.0%（0/10） | 0.54 秒 | 0.54 秒 | 1.0 回 |

![おすすめの関数を 100% 遅らせて、備えを比べた出力](images/02-compare-delay-100.png)

エラー 100%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| 対策なし | 0.0%（0/19） | 0.0%（0/19） | 0.15 秒 | 0.23 秒 | 1.0 回 |
| (a) 上限 | 0.0%（0/19） | 0.0%（0/19） | 0.15 秒 | 0.16 秒 | 1.0 回 |
| (b) 上限 + 再試行 | 0.0%（0/19） | 0.0%（0/19） | 0.76 秒 | 0.78 秒 | 3.0 回 |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（19/19） | 0.0%（0/19） | 0.75 秒 | 0.78 秒 | 3.0 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（19/19） | 0.0%（0/19） | 0.15 秒 | 0.16 秒 | 1.0 回 |

遅延 50%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| 対策なし | 100.0%（21/21） | 100.0%（21/21） | 2.12 秒 | 2.12 秒 | 1.0 回 |
| (a) 上限 | 52.4%（11/21） | 52.4%（11/21） | 0.16 秒 | 0.54 秒 | 1.0 回 |
| (b) 上限 + 再試行 | 95.2%（20/21） | 95.2%（20/21） | 0.15 秒 | 1.52 秒 | 1.7 回 |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（20/20） | 90.0%（18/20） | 0.12 秒 | 1.87 秒 | 1.6 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（21/21） | 47.6%（10/21） | 0.50 秒 | 0.51 秒 | 1.0 回 |

エラー 50%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| 対策なし | 50.0%（38/76） | 50.0%（38/76） | 0.13 秒 | 0.16 秒 | 1.0 回 |
| (a) 上限 | 57.9%（44/76） | 57.9%（44/76） | 0.14 秒 | 0.16 秒 | 1.0 回 |
| (b) 上限 + 再試行 | 80.5%（62/77） | 80.5%（62/77） | 0.37 秒 | 0.74 秒 | 2.0 回 |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（76/76） | 93.4%（71/76） | 0.36 秒 | 0.73 秒 | 1.8 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（76/76） | 46.1%（35/76） | 0.12 秒 | 0.14 秒 | 1.0 回 |

(c)、(c')、(d) だけを一緒に測り直した結果です。

遅延 100%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（19/19） | 0.0%（0/19） | 1.87 秒 | 1.92 秒 | 3.0 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（19/19） | 0.0%（0/19） | 0.53 秒 | 0.54 秒 | 1.0 回 |
| (d) 上限 + エラーだけ再試行 + おすすめなしで表示 | 100.0%（19/19） | 0.0%（0/19） | 0.53 秒 | 0.54 秒 | 1.0 回 |

エラー 100%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（44/44） | 0.0%（0/44） | 0.74 秒 | 0.76 秒 | 3.0 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（44/44） | 0.0%（0/44） | 0.15 秒 | 0.16 秒 | 1.0 回 |
| (d) 上限 + エラーだけ再試行 + おすすめなしで表示 | 100.0%（44/44） | 0.0%（0/44） | 0.74 秒 | 0.76 秒 | 3.0 回 |

遅延 50%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（30/30） | 90.0%（27/30） | 0.16 秒 | 1.87 秒 | 1.7 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（29/29） | 44.8%（13/29） | 0.50 秒 | 0.51 秒 | 1.0 回 |
| (d) 上限 + エラーだけ再試行 + おすすめなしで表示 | 100.0%（29/29） | 37.9%（11/29） | 0.50 秒 | 0.52 秒 | 1.0 回 |

エラー 50%:

| 備え | 表示できた割合 | おすすめも表示できた割合 | 中央値 | 95 パーセンタイル | おすすめを呼んだ回数 |
| --- | --- | --- | --- | --- | --- |
| (c) 上限 + 再試行 + おすすめなしで表示 | 100.0%（125/125） | 94.4%（118/125） | 0.14 秒 | 0.72 秒 | 1.7 回 |
| (c') 上限 + おすすめなしで表示 | 100.0%（126/126） | 50.0%（63/126） | 0.12 秒 | 0.14 秒 | 1.0 回 |
| (d) 上限 + エラーだけ再試行 + おすすめなしで表示 | 100.0%（125/125） | 90.4%（113/125） | 0.16 秒 | 0.75 秒 | 1.7 回 |

![おすすめの関数を 50% 失敗させて、備えを比べた出力](images/03-compare-error-50.png)

遅延の実験の件数が少ないのは、待つのをやめた実行が終わるまで、次の表示を始めないようにしているためです。50% の障害の割合は、失敗の当たり方で変わります。(b) と (c) の再試行の決まりは同じなので、同じ実験の中での差（80.5% と 93.4%）も、ばらつきによるものです。

### 3. 実験を自動で止められるか

止められました。おすすめの関数を最大 5 分、100% 失敗させる実験が、商品ページのエラーのアラームで途中で止まりました（それぞれ 1 回の測定）。

| | 標準のメトリクス（60 秒ごと） | カスタムメトリクス（10 秒ごと） |
| --- | --- | --- |
| アクションの開始から、最初のエラーまで | 15.0 秒 | 9.8 秒 |
| 最初のエラーから、アラームが鳴るまで | 53.0 秒 | 17.1 秒 |
| アラームが鳴ってから、実験が止まるまで | 0.9 秒 | 1.2 秒 |
| 実験が止まってから、障害が消えるまで | 6.2 秒 | 1.6 秒 |
| 表示できなかった回数 | 234 回 | 78 回 |

標準のメトリクスで止めた場合:

![標準のメトリクスのアラームで実験が止まった出力](images/04-stop-standard.png)

![get-experiment の出力。状態が stopped、理由が Experiment halted by stop condition.](images/06-experiment-stopped.png)

商品ページのエラーの件数です（CloudWatch の API `get-metric-widget-image` で取ったグラフ）。17:25〜17:28 の山が標準のメトリクスで止めた実験、17:30 の山が 10 秒ごとのアラームで止めた実験です。

![商品ページのエラーの件数のグラフ](images/07-page-errors-graph.png)

10 秒ごとのアラームで止めた場合:

![10 秒ごとのアラームで実験が止まった出力](images/05-stop-high-resolution.png)

- 止まるまでの時間の大部分は、アラームが鳴るまでの時間です。集計を 10 秒ごとにすると、約 3 分の 1 になりました。
- 実験が止まっても、拡張が次に設定を読みに行くまで、障害が残ります。障害の間の間隔は 20 秒なので、最大で 20 秒です。

### 評価

関数のコードを変えずに、遅延とエラーを割合を決めて起こせるため、Lambda の関数を呼び合う構成の備えを確かめる用途に使えます。効き始めまでと、止めてから消えるまでに、それぞれ最大 20 秒（既定の設定では、効き始めまで最大 60 秒）かかるため、数十秒の短い実験には向きません。本番で使う前に、次のことを決めておきます。

- 遅いときに、代わりの表示で早く開くか、取れるまで待つか
- 止める条件にするメトリクス、件数、集計の間隔
- アラームが鳴るまでと、止めてから最大 20 秒の間に、許せる失敗の件数
- 障害を起こす割合（`invocationPercentage`）の始めの値と、上げ方

### 公式の説明だけではわからなかった点

- [Understanding polling](https://docs.aws.amazon.com/fis/latest/userguide/use-lambda-actions.html#understanding-polling) は、`AWS_FIS_SLOW_POLL_INTERVAL_SECONDS` を小さくすると、設定を読む回数が増えると説明しています。20 秒より短い値にすると、拡張のログに `Validation: cold-polling interval must be greater or equal to hot-polling interval (20). Using default value: 60` が出て、60 秒に戻されました。関数の設定も実験もエラーになりません。

  ![間隔を 10 秒にした場合と、20 秒にした場合の拡張のログ](images/01-polling-interval-log.png)

- 同じ節は、障害が消えるまでに最大 20 秒かかることがあると説明しています。決めた時間どおりに終わった実験では、次の読み込みを待たずに、予定の時刻に正常に戻りました。残ったのは、途中で止めた場合だけでした。
- [Logging](https://docs.aws.amazon.com/fis/latest/userguide/use-lambda-actions.html#lambda-actions-logging) は、拡張のログが、関数に設定したログの形式で出ると説明しています。今回は、関数のログの形式がテキストでも、拡張のログは JSON で出ました。
- [ロールの例](https://docs.aws.amazon.com/fis/latest/userguide/getting-started-iam-service-role.html)の `lambda:GetFunction` は `Resource: "*"` ですが、対象の関数の ARN に絞っても動きました。対象を ARN で指定する場合、`tag:GetResources` も不要でした。

### 確かめていないこと

- 実験を繰り返したときのばらつき。自動で止める実験は、設定ごとに 1 回ずつです
- FIS の拡張を付けたことで、関数の起動と実行の時間がどれだけ延びるか
- 同時実行が多いときの動き。このハンズオンでは、2 つの関数を合わせて最大 4 つまでしか同時に動かしていません
- 応答の HTTP の状態コードを変えるアクション（`aws:lambda:invocation-http-integration-response`）
- FIS のコンソールでの操作と表示

## 費用

料金は [AWS Fault Injection Service Pricing](https://aws.amazon.com/fis/pricing/) で確かめました。

| 対象 | 課金の単位 |
| --- | --- |
| FIS | アクション 1 分あたり 0.10 USD。途中で止まった場合は、止まるまでの時間で数える |
| Lambda、S3、CloudWatch | 各サービスの料金に従う |

- FIS の実績の計算値: 27 分 × 0.10 USD = 2.70 USD（11 回の実験の合計。請求の画面では確かめていません）
- ほかのサービスは、数千回の関数の呼び出し、2 つのアラーム、1 つのカスタムメトリクス、関数のログなどで、金額は計算していません

## 片付け

**次の操作は、このハンズオンのリソースを削除します。取り消せません。**

```bash
# 動いている実験がないことを確かめる。空で返れば、削除してよい。
aws fis list-experiments --query 'experiments[?state.status==`running` || state.status==`pending` || state.status==`initiating` || state.status==`stopping`].id'

# 削除の対象を確かめてから、削除する。
terraform -chdir=infra state list
terraform -chdir=infra destroy

# 残りがないことを確かめる。どれも空で返る。
aws lambda list-functions --query 'Functions[?starts_with(FunctionName,`hands-on-009`)].FunctionName'
aws logs describe-log-groups --query 'logGroups[?contains(logGroupName,`hands-on-009`)].logGroupName'
aws s3api list-buckets --query 'Buckets[?starts_with(Name,`hands-on-009`)].Name'
aws iam list-roles --query 'Roles[?starts_with(RoleName,`hands-on-009`)].RoleName'
aws cloudwatch describe-alarms --alarm-name-prefix hands-on-009 --query 'MetricAlarms[].AlarmName'
aws fis list-experiment-templates --query 'experimentTemplates[?starts_with(description,`hands-on-009`)].id'
```

サービスリンクロール `AWSServiceRoleForFIS` は、Terraform の管理の外にあります。このハンズオンで初めて作られ、ほかに FIS を使っていない場合だけ、次のコマンドで削除します。

```bash
aws iam delete-service-linked-role --role-name AWSServiceRoleForFIS
```

## 参考資料

- [Use the AWS FIS aws:lambda:function actions](https://docs.aws.amazon.com/fis/latest/userguide/use-lambda-actions.html)
- [AWS FIS Actions reference](https://docs.aws.amazon.com/fis/latest/userguide/fis-actions-reference.html)
- [Available versions of the AWS FIS extension for Lambda](https://docs.aws.amazon.com/fis/latest/userguide/actions-lambda-extension-arns.html)
- [Stop conditions for AWS FIS](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)
- [IAM roles for AWS FIS experiments](https://docs.aws.amazon.com/fis/latest/userguide/getting-started-iam-service-role.html)
- [Use service-linked roles for AWS Fault Injection Service](https://docs.aws.amazon.com/fis/latest/userguide/using-service-linked-roles.html)
- [AWS Fault Injection Service Pricing](https://aws.amazon.com/fis/pricing/)
