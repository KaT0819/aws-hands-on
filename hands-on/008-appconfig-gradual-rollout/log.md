# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on AWS_REGION=us-west-2` を済ませた端末で、`hands-on/008-appconfig-gradual-rollout/` の中から実行しています。
- 「0:45」のような時間は、公開を始めてからの 分:秒 です。

## 01. 公式ドキュメントを読む（成功）

- ねらい: 公開の戦略、自動の切り戻し、人ごとに同じ設定を返す方法、Lambda 拡張の動きを確かめ、構成を決める。
- 参考にした箇所と、構成に反映した点:
  - 公開の戦略（<https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-creating-deployment-strategy.html>、<https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-creating-deployment-strategy-predefined.html>）。AWS が本番に推奨する戦略は、`AppConfig.Canary10Percent20Minutes`（20 分 + 見張り 10 分）と `AppConfig.Linear20PercentEvery6Minutes`（30 分 + 見張り 30 分）の 2 つ。前者と同じ増やし方（10% から倍ずつ）で、時間だけを 10 分 + 5 分に短くした戦略を作ることにした。
  - 自動の切り戻し（<https://docs.aws.amazon.com/appconfig/latest/userguide/monitoring-deployments.html>）。アラームがデータ不足になったときも戻る。
    > if one or more CloudWatch alarms go into the `ALARM` or `INSUFFICIENT_DATA`state during a deployment, AWS AppConfig automatically rolls back your configuration data to the previous version
  - Lambda の Errors のアラームの推奨（<https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Best_Practice_Recommended_Alarms_AWS_Services.html#Lambda>）。`Statistic: Sum`、`Period: 60`、`Datapoints to alarm: 3`、`Evaluation periods: 3`。3 分続けてエラーが出るまで ALARM にならない。最初はこの値で試す。
  - データがない区間の扱い（<https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html>）。既定は `missing` で、区間がすべて欠けると `INSUFFICIENT_DATA` になる。
  - 人ごとに同じ設定を返す方法（<https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-agent-how-to-use.html>）。Agent への要求に `Entity-Id` ヘッダーを付ける。Agent ごとに問い合わせの時刻が違うため、短い間だけ、同じ人に違う版が返ることがある。
    > agents may briefly serve different versions of the same entity as the deployment percentage changes. This window is determined by the poll interval and a short synchronization period.
  - Lambda 拡張（<https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-integration-lambda-extensions-config.html>）。問い合わせの間隔は、環境変数 `AWS_APPCONFIG_EXTENSION_POLL_INTERVAL_SECONDS` で変える。既定は 45 秒。

## 02. Lambda 拡張が `Entity-Id` に対応する版かどうかを調べる（未解決。実際に動かして確かめる）

- ねらい: `Entity-Id` には Agent 2.0.136060 以降が必要とある。使う予定の Lambda 拡張が、この条件を満たすかを先に知りたい。
- 参考にした箇所: Lambda 拡張のリリースノート（<https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-integration-lambda-extensions-versions.html>）。
- 結果: 最新の版は 2.0.27899 で、2.0.136060 より小さい番号だった。リリースノートには、`Entity-Id` への対応の記述がない。
- 調べたこと:
  - コンテナ版の Agent のタグ（`public.ecr.aws/aws-appconfig/aws-appconfig-agent`）には、2.0.136060 も、それより大きい番号もある。`2.x` のタグを PC で動かすと、`/ping` が `2.0.270223` を返した。
  - Lambda 拡張とコンテナ版では、番号の付け方が別に見える。番号の大小だけでは、対応しているかを判断できない。
- 次に試すこと: 関数に拡張を付けて、`/ping` の版と、`Entity-Id` を付けたときの応答を見る。

## 03. Agent をローカル開発モードで動かし、応答の形を確かめる（失敗 → 解決）

- ねらい: AWS のリソースを作る前に、フラグの応答の形と、返された設定の版の読み方を確かめる。
- 参考にした箇所: <https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-agent-how-to-use-local-development.html>
- 実行した内容: 設定の原本（`flags` と `values` を持つ JSON）をファイルに置き、コンテナ版の Agent に `?flag=new_discount` を付けて問い合わせた。
- 結果:
  ```text
  HTTP/1.1 400 Bad Request
  {"Details":{"Value":{"new_discount":{"Problem":"NoSuchFlag"}}},"Message":"Configuration data missing one or more flag values","Reason":"InvalidParameters"}
  ```
- 原因: ローカル開発モードのファイルは、原本ではなく、取得したあとの形で書く。
  > Local development mode expects feature flag data in the data's retrieval-time format.
- 出典: <https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-agent-how-to-use-local-development-samples.html>
- 直した内容: `{"new_discount":{"enabled":true,"gold_percent":15,"silver_percent":10}}` だけを書いた。
- 再実行の結果:
  ```text
  HTTP/1.1 200 OK
  Configuration-Version: 1
  Content-Type: application/json

  {"enabled":true,"gold_percent":15,"silver_percent":10}
  ```
- 分かったこと: 返された設定の版は、応答の `Configuration-Version` ヘッダーで読める。どの注文がどの版で計算されたかを、この値で記録する。

## 04. AWS を呼ばない処理のテストを先に書く（成功）

- ねらい: 割引の計算、注文の送り方、結果の数え方を、AWS を呼ばずに確かめられる形にする。
- 実行した内容: テストを書き、失敗を確かめてから実装した。
  ```text
  ERROR tests/test_analyze.py
  ERROR tests/test_cost.py
  ERROR tests/test_handler.py
  ERROR tests/test_orders.py
  ERROR tests/test_report.py
  ERROR tests/test_sender.py
  6 errors in 0.10s
  ```
- 実装のあと、1 件が実装の誤りで失敗した。
  ```text
  >                   clock.sleep(next_at - clock.time())
  E                   ValueError: sleep length must be non-negative
  ```
- 原因: 待つ秒数を計算する間にも時計が進み、値が負になった。
- 直した内容: 0 より小さくならないようにした。続けて、AWS を呼ぶ部分（`rollout/shop.py`）と、公開の見張り（`rollout/watch.py`）も、同じ順で作った。
- 再実行の結果: `50 passed in 0.20s`
- 関数のコードは、03 の Agent にもつないで確かめた。版 2 の内容（ゲストの割引率がない）では、ゲストの注文だけが `KeyError: 'guest_percent'` になった。

## 05. 作成の前の状態と、自動で作られるリソースを確かめる（成功）

- 実行した内容: 次の一覧を取った。
  ```bash
  aws appconfig list-applications --query 'Items[].Name'
  aws cloudwatch describe-alarms --alarm-name-prefix hands-on-008 --query 'MetricAlarms[].AlarmName'
  aws logs describe-log-groups --query 'logGroups[?contains(logGroupName,`hands-on-008`)].logGroupName'
  aws appconfig get-account-settings
  ```
- 結果: `hands-on-008` で始まるリソースは、どれにもなかった。
- 自動で作られるリソースの見込み:

  | リソース | 作るもの | 対応 |
  | --- | --- | --- |
  | Lambda のロググループ | 関数の最初の実行 | 自動で作らせず、Terraform で先に作る（保持 1 日）。`destroy` で削除される |
  | 公開の記録（deployment） | 公開の開始 | AppConfig の環境に属する。環境の削除で一緒に消える見込み |

  時間で課金されるリソースは作らない。アラームだけが月額（標準の解像度のメトリクス 1 つ）で、削除すると止まる。
- 片付けで気をつける点: AppConfig には削除保護があり、有効な場合は、直近に設定を取得された環境と設定プロファイルの削除がエラーになる（<https://docs.aws.amazon.com/appconfig/latest/userguide/deletion-protection.html>）。既定の判定の時間は 60 分。最後の注文から 60 分以上あけて `terraform destroy` を実行する。

## 06. `terraform validate` と `terraform plan`（成功）

- 実行した内容: `terraform -chdir=infra init`、`fmt -check`、`validate`、`plan`
- 結果:
  ```text
  Success! The configuration is valid.
  Plan: 15 to add, 0 to change, 0 to destroy.
  ```
- 次に試すこと: 最初の適用では、アラームと問い合わせの間隔を、公式の推奨と既定の値にする（`alarm_periods=3`、`alarm_missing_data=missing`、`poll_interval_seconds=45`）。

## 07. リソースを作り、機能がオフの状態で注文を流す（成功）

- ねらい: 公開の前の状態を作り、100 人全員の注文が成功することを見る。
- 参考にした箇所: 01 の Errors のアラームの推奨（3 分続けて異常）と、各サービスの既定の値。
- 実行した内容:
  ```bash
  terraform -chdir=infra apply -var alarm_periods=3 -var alarm_missing_data=missing -var poll_interval_seconds=45
  uv run python run_rollout.py deploy --to off --strategy instant --no-orders
  uv run python run_rollout.py orders
  ```
- 結果:
  ```text
  Apply complete! Resources: 15 added, 0 changed, 0 destroyed.
  ```
  ```text
  公開 1 を開始: off / instant
    0:02  COMPLETE 100%  アラーム: INSUFFICIENT_DATA

  公開の記録（公開の開始からの 分:秒）
    0:02  DEPLOYMENT_STARTED（USER） Deployment started
    0:02  DEPLOYMENT_COMPLETED（APPCONFIG） Deployment completed instantly
  ```
  ```text
  流した注文: 100 件（エラー 0 件）
  新しい計算が出た人: 0%（100 人中 0 人）
  エラーになった人: 0%（100 人中 0 人）
  ```
- 分かったこと:
  - 作ったばかりのアラームは `INSUFFICIENT_DATA` だった（理由は `Unchecked: Initial alarm creation`）。それでも、時間も見張りも 0 分の戦略では、公開は戻らずに完了した。
  - 4 件ずつ同時に送ると、4 つの実行環境に 25 件ずつ分かれた。
  - ログに出た Lambda 拡張の版は `AppConfig Lambda Extension 2.0.31930`。公式の一覧の最新（2.0.27899）より新しい版が、SSM の公開パラメーターから取れた。

## 08. 不具合のある設定を、一度に全員へ公開する（成功）

- ねらい: 少しずつ公開した場合と比べる元にする。
- 参考にした箇所: AWS が用意している戦略 `AppConfig.AllAtOnce`（すぐに全体へ配り、10 分間アラームを見張る）。
- 実行した内容: `uv run python run_rollout.py deploy --to buggy --strategy all-at-once --warmup 180 --label "一度に全員（調整の前）" --save results/raw/03-all-at-once-before.json`（公開の 3 分前から、終わったあと 90 秒まで、注文を流し続ける）
- 結果:
  ```text
    0:01  DEPLOYING 0%  アラーム: OK
    0:07  BAKING 100%  アラーム: OK
    2:53  ROLLED_BACK 0%  アラーム: ALARM

  公開の記録（公開の開始からの 分:秒）
    0:01  DEPLOYMENT_STARTED（USER） Deployment started
    0:06  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 100.00% of clients
    0:06  BAKE_TIME_STARTED（APPCONFIG） Deployment bake time started
    2:52  ROLLBACK_COMPLETED（CLOUDWATCH_ALARM） The following CloudWatch monitors are in alarm: [arn:aws:cloudwatch:us-west-2:123456789012:alarm:hands-on-008-order-errors]

  アラームの状態の変化
    2:49  Alarm updated from OK to ALARM

  流した注文: 2568 件（エラー 531 件）
  新しい計算が出た人: 100%（100 人中 100 人）
  エラーになった人: 30%（100 人中 30 人）
  最初の新しい計算: 0:14
  最初のエラー: 0:14
  最後のエラー: 3:14
  ```
- 分かったこと:
  - ゲスト 30 人の全員がエラーになった。1 人あたり約 18 回。
  - アラームが `ALARM` になってから 3 秒で、AppConfig は設定を戻した。時間の大半（2 分半）は、アラームが `ALARM` になるまでの待ち時間だった。
  - 設定が戻ってから、最後のエラーまでに 22 秒かかった。Agent が次に問い合わせるまで、前に受け取った設定を使い続けるため。
  - `aws:SourceAccount` の条件と、アラーム 1 つに絞った `cloudwatch:DescribeAlarms` の権限で、切り戻しは動いた。公式の手順の例は、条件なしの信頼ポリシーと `"Resource": "*"`。`*` が必要なのは、複合アラームを使う場合とある（<https://docs.aws.amazon.com/appconfig/latest/userguide/setting-up-appconfig.html>）。

## 09. 切り戻しのあとも、`Configuration-Version` ヘッダーが前の番号に戻らない（想定と違う動き）

- ねらい: 08 の記録で、どの注文がどの版で計算されたかを確かめる。
- 結果: 切り戻しのあと、フラグの中身はオフ（古い計算）に戻ったのに、ヘッダーの値は `2` のままだった。
  ```text
  （計算, ヘッダーの値, 切り戻しの前後）: 件数
  ('old', '1', 前): 1876、('new', '2', 前): 1233、('old', '2', 後): 668
  ```
- 考えたこと: ローカル開発モード（03）でも、同じ内容のファイルを読み直しただけで番号が増えた。ヘッダーの番号は、AppConfig の設定の版と一致するとは限らない。
- 直した内容: 新旧の判定は、もともとフラグの `enabled` の値で行っているため、結果の数え方は変えない。ヘッダーの値は、判定に使わないことにした。
- こうした方がよい: どの版の設定が使われたかを記録したい場合は、フラグの属性に版の名前を入れておく。

## 10. 注文がない時間に、少しずつ公開する（失敗。エラーが 0 件なのに戻された）

- ねらい: 公式の手順に近い形（アラームは CloudWatch の推奨、データがない区間の扱いは既定）で、少しずつの公開がどう進むかを見る。
- 参考にした箇所: 01 の、アラームがデータ不足になったときも戻るという説明。
- 実行した内容: 注文を止めて約 9 分待ち、アラームが `INSUFFICIENT_DATA` になってから、`uv run python run_rollout.py deploy --to buggy --strategy gradual --no-orders` を実行した。
- 結果:
  ```text
    0:02  DEPLOYING 0%  アラーム: INSUFFICIENT_DATA
    0:08  ROLLED_BACK 0%  アラーム: INSUFFICIENT_DATA

  公開の記録（公開の開始からの 分:秒）
    0:02  DEPLOYMENT_STARTED（USER） Deployment started
    0:07  ROLLBACK_COMPLETED（CLOUDWATCH_ALARM） The following CloudWatch monitors are in alarm: [arn:aws:cloudwatch:us-west-2:123456789012:alarm:hands-on-008-order-errors]
  ```
- 原因: Lambda の `Errors` は、関数が呼ばれた時間にだけデータが記録される。注文がない時間はデータが欠け、既定の `missing` ではデータ不足になる。AppConfig は、この状態でも設定を戻す。
  ```text
  INSUFFICIENT_DATA  Insufficient Data: 3 datapoints were unknown.
  ```
- 分かったこと: 公開の記録は、データ不足で戻した場合も `in alarm` と書く。この文だけでは、エラーが出たのか、データがなかったのかを見分けられない。アラームの側の状態を見る必要がある。
- 直した内容: `alarm_missing_data` を `notBreaching`（欠けた区間は正常と数える）に変えた。
  ```bash
  terraform -chdir=infra apply -var alarm_periods=3 -var alarm_missing_data=notBreaching -var poll_interval_seconds=45
  ```
- 再実行の結果: 12 のとおり、注文がない時間でも戻されずに進んだ。

## 11. アラームだけを変えたのに、設定の 3 つの版が作り直された（失敗 → 解決）

- ねらい: 10 の `apply` で、変えていないリソースまで変わった原因を調べる。
- 結果: アラームの 1 項目だけを変えたつもりが、設定の版 1〜3 が削除され、版 4〜6 として作り直された。もう一度 `plan` を実行しても、同じ作り直しが出た。
  ```text
    # aws_appconfig_hosted_configuration_version.buggy must be replaced
        ~ content                  = (sensitive value) # forces replacement
  Plan: 3 to add, 0 to change, 3 to destroy.
  ```
- 調べたこと: 保存された設定を `aws appconfig get-hosted-configuration-version` で取り出した。
  ```json
  {"flags":{"new_discount":{"_createdAt":"2027-01-01T08:19:14.056Z","_updatedAt":"2027-01-01T08:19:14.056Z","attributes":{...},"name":"new_discount"}},"values":{"new_discount":{"_createdAt":"2027-01-01T08:19:14.056Z","_updatedAt":"2027-01-01T08:19:14.599Z","enabled":true,"gold_percent":15,"silver_percent":10}},"version":"1"}
  ```
- 原因: AppConfig が、フラグの設定に `_createdAt` と `_updatedAt` を書き足して保存する。Terraform は、送った中身と保存された中身が違うと判定し、`content` の変更として版を作り直す。
- 直した内容: 送った中身を `terraform_data` に持たせ、版のほうは `ignore_changes = [content]` と `replace_triggered_by` で、送った中身が変わったときだけ作り直すようにした。
- 再実行の結果: 1 回目の `apply` は 3 つの `terraform_data` の追加だけになり、設定の版は 4〜6 のまま変わらなかった。続けて `plan` を実行すると、変更なしになった。アラームと関数の設定を変えた 14 の `apply` でも、変更は 2 つだけで、版は作り直されなかった。
  ```text
  Plan: 3 to add, 0 to change, 0 to destroy.
  Apply complete! Resources: 3 added, 0 changed, 0 destroyed.
  No changes. Your infrastructure matches the configuration.
  ```

## 12. 注文がない時間に、もう一度少しずつ公開する（戻されずに完了。ただし、不具合は見つからない）

- ねらい: 10 の直し方（欠けた区間は正常と数える）で、注文がない時間でも公開が進むかを見る。
- 実行した内容: 10 と同じ。公開したのは、不具合のある設定。注文は 1 件も流していない。
- 結果:
  ```text
  公開の記録（公開の開始からの 分:秒）
    0:02  DEPLOYMENT_STARTED（USER） Deployment started
    2:03  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 10.00% of clients
    4:04  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 20.00% of clients
    6:05  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 40.00% of clients
    8:06  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 80.00% of clients
    10:06  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 100.00% of clients
    10:06  BAKE_TIME_STARTED（APPCONFIG） Deployment bake time started
    15:07  DEPLOYMENT_COMPLETED（APPCONFIG） Deployment completed
  ```
- 分かったこと:
  - 戻されずに、15 分で完了した。最初の 10% が始まるのは、開始から約 2 分後だった。
  - 一方で、不具合のある設定が、1 件の注文でも確かめられないまま 100% になった。`missing` では注文がないだけで戻り、`notBreaching` では注文がないまま全員に広がる。どちらを選んでも、注文がない時間の公開では不具合を見つけられない。
- こうした方がよい: 公開は、注文が十分にある時間に始める。

## 13. 注文を流しながら、少しずつ公開する（アラームは 3 分続けて異常。自動で戻った）

- ねらい: 注文がある時間に、公式の推奨に近い条件（3 分続けてエラーが出たら ALARM、問い合わせは 45 秒ごと）で公開し、いつ戻るか、何人がエラーになるかを見る。
- 実行した内容: 機能をオフに戻してから、`uv run python run_rollout.py deploy --to buggy --strategy gradual --label "少しずつ（調整の前）" --save results/raw/06-gradual-before.json` を実行した。アラームは、10 で直した `notBreaching` のまま。
- 結果:
  ```text
  公開の記録（公開の開始からの 分:秒）
    0:01  DEPLOYMENT_STARTED（USER） Deployment started
    2:01  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 10.00% of clients
    4:02  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 20.00% of clients
    5:02  ROLLBACK_COMPLETED（CLOUDWATCH_ALARM） The following CloudWatch monitors are in alarm: [arn:aws:cloudwatch:us-west-2:123456789012:alarm:hands-on-008-order-errors]

  アラームの状態の変化
    4:58  Alarm updated from OK to ALARM

  流した注文: 3872 件（エラー 49 件）
  新しい計算が出た人: 17%（100 人中 17 人）
  エラーになった人: 5%（100 人中 5 人）
  最初のエラー: 2:19
  最後のエラー: 5:15
  ```
- 分かったこと:
  - エラーになった人は、一度に全員へ公開した 08 の 30% から 5% に減った。エラーになった注文も 531 件から 49 件に減った。
  - 最初のエラーから設定が戻るまでに 2 分 44 秒かかった。その間に、公開の割合が 10% から 20% に進み、影響を受けた人が増えた。アラームが 3 分分のエラーを待つ間に、次の段階へ進んでしまう。
  - 10% の段階で新しい計算が出たのは 100 人中 8 人、20% の段階では 17 人だった。同じ人に新旧が入れ替わって出ることはなく、`Entity-Id` が Lambda 拡張でも効いていた（02 の疑問が解決した）。
- 次に試すこと: アラームを 1 分のエラーで ALARM になる条件に、問い合わせの間隔を 15 秒に変え、次の段階へ進む前に戻せるかを見る。

## 14. アラームの条件と問い合わせの間隔を調整して、3 回ずつ公開する（成功）

- ねらい: 次の割合へ進む前に戻せる条件にし、戻るまでの時間と、影響を受けた人の数のばらつきを見る。
- 直した内容: Terraform の変数を既定の値に戻した（13 の条件は `-var` で指定していた）。
  - アラーム: 3 分続けて異常 → 1 分でも異常があれば `ALARM`
  - Agent の問い合わせの間隔: 45 秒 → 15 秒
- 実行した内容:
  ```bash
  terraform -chdir=infra apply
  # 次の 2 つを交互に 3 回ずつ実行した。記録は、回ごとに別のファイルに保存する（1 回目の例）。
  uv run python run_rollout.py deploy --to buggy --strategy all-at-once \
    --label "一度に全員（1 回目）" --save results/raw/07-all-at-once-1.json
  uv run python run_rollout.py deploy --to buggy --strategy gradual \
    --label "少しずつ（1 回目）" --save results/raw/08-gradual-on-1.json
  # 保存した記録を並べる（03 は 08 の、06 は 13 の試行で保存した、調整の前の記録）。
  uv run python run_rollout.py compare results/raw/{03,06,07,08,09,10,11,12}-*.json
  ```
- 結果: `compare` の出力。スロットリングは 1 回も起きていない。
  ```text
  条件 | エラーになった人 | エラーの注文 | 最初のエラー | 設定が戻った時刻 | 最後のエラー
  一度に全員（調整の前） | 30%（100 人中 30 人） | 531 件 | 0:14 | 2:52 | 3:14
  少しずつ（調整の前） | 5%（100 人中 5 人） | 49 件 | 2:19 | 5:02 | 5:15
  一度に全員（1 回目） | 30%（100 人中 30 人） | 131 件 | 0:19 | 0:51 | 1:05
  少しずつ（1 回目） | 2%（100 人中 2 人） | 8 件 | 2:05 | 2:31 | 2:33
  一度に全員（2 回目） | 30%（100 人中 30 人） | 271 件 | 0:17 | 1:37 | 1:49
  少しずつ（2 回目） | 2%（100 人中 2 人） | 8 件 | 2:05 | 2:32 | 2:32
  一度に全員（3 回目） | 30%（100 人中 30 人） | 219 件 | 0:18 | 1:21 | 1:33
  少しずつ（3 回目） | 2%（100 人中 2 人） | 8 件 | 2:04 | 2:32 | 2:32
  ```
- 分かったこと:
  - 少しずつ公開した 3 回は、どれも 10% の段階で戻った。エラーになった人は 2%（2 人）で、一度に全員の 30%（30 人）の 15 分の 1。
  - 一度に全員の場合は、戻るのが速くなっても、ゲスト 30 人の全員がエラーになった。全員に配ってから 1 分足らずで全員が注文しているため、アラームの調整では人数を減らせない。
  - 少しずつ公開した 3 回で、新しい計算が出た 8 人は毎回同じ人だった（13 の 10% の段階の 8 人とも同じ）。エラーになった 2 人も毎回同じ。

## 15. 最初のエラーから戻るまでの時間が、26〜79 秒とばらつく原因を調べる

- ねらい: 14 で、最初のエラーから設定が戻るまでの時間が、少しずつの 3 回は 26〜28 秒でそろい、一度に全員の 3 回は 32 秒、79 秒、64 秒とばらついた。この違いが公開の戦略によるものかを確かめる。
- 調べたこと: アラームの履歴と、最初のエラーの時刻を並べた。
  ```text
  回                    最初のエラー   ALARM      設定が戻った
  一度に全員（1 回目）  08:48:51       08:49:12   08:49:22
  少しずつ（1 回目）    08:54:56       08:55:12   08:55:22
  一度に全員（2 回目）  08:59:05       09:00:12   09:00:24
  少しずつ（2 回目）    09:05:55       09:06:12   09:06:22
  一度に全員（3 回目）  09:10:10       09:11:12   09:11:14
  少しずつ（3 回目）    09:16:49       09:17:12   09:17:17
  ```
- 参考にした箇所: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-evaluation.html>
  > For any period of one minute or longer, an alarm is evaluated every minute
- 原因: `ALARM` になったのは、すべて毎分 12 秒の時点だった。アラームは 1 分に 1 回だけ評価され、そのとき見るのは、直前に終わった 1 分間のエラーの数。1 分の終わり近くにエラーが出れば約 15 秒で、1 分の始めに出れば約 70 秒で `ALARM` になる。少しずつの 3 回がそろったのは、最初のエラーの秒が 49〜56 秒に偏っていたため。公開の戦略の違いではない。
- 次に試すこと: 最初のエラーが 1 分の始めに出るように、公開を始める秒をずらして、少しずつの公開をもう一度測る（18）。

## 16. `Entity-Id` を付けずに、少しずつ公開する（戻ったが、影響を受けた人は減らなかった）

- ねらい: 関数から Agent への問い合わせに `Entity-Id`（人の ID）を付けない場合に、影響を受ける人の数と、新旧の入れ替わりがどう変わるかを見る。
- 実行した内容: `uv run python run_rollout.py deploy --to buggy --strategy gradual --entity-id off` を 3 回実行した。ほかの条件は 14 と同じ。
- 結果:
  ```text
  条件 | エラーになった人 | エラーの注文 | 最初のエラー | 設定が戻った時刻 | 最後のエラー
  少しずつ・Entity-Id なし（1 回目） | 30%（100 人中 30 人） | 114 件 | 6:08 | 7:19 | 7:22
  少しずつ・Entity-Id なし（2 回目） | 30%（100 人中 30 人） | 141 件 | 6:06 | 7:34 | 7:36
  少しずつ・Entity-Id なし（3 回目） | 28%（100 人中 28 人） | 46 件 | 6:08 | 6:34 | 6:36
  ```
- 調べたこと: 注文ごとの記録を、Lambda の実行環境ごとに分けて、新しい計算の割合を並べた（1 回目）。
  ```text
  実行環境    10%（2 分〜）  20%（4 分〜）  40%（6 分〜）
  f994fe22    0              0              0
  5e955e7e    0              0              新しい計算
  e73ba0ff    0              0              0
  16bd9ce0    0              0              新しい計算
  ```
- 原因: `Entity-Id` を付けない場合、割合は人ではなく、設定を受け取る Agent（Lambda では実行環境ごとに 1 つ）に対して掛かる。実行環境が 4 つしかないため、10% と 20% ではどの実行環境にも配られず、40% になった時点で 4 つのうち 2 つ（50%）に一度に配られた。どの注文がどの実行環境で処理されるかは毎回変わるため、1 分ほどでほぼ全員が新しい計算に当たった。
- 参考にした箇所: <https://docs.aws.amazon.com/appconfig/latest/userguide/appconfig-creating-deployment-strategy.html>。割合の対象が、セッション（Agent の接続）か、自分で決めた単位（`Entity-Id`）かのどちらかになることは、ここに書かれている。
  > either session based or along your own target dimension by leveraging entity-based deployments
- 分かったこと:
  - 一度に全員へ公開した場合の 30% と、ほとんど変わらない。エラーの注文は 46〜141 件で、一度に全員（131〜271 件）より少ない。
  - 公開の記録は `Configuration available to 10.00% of clients` と進んでいくため、記録だけを見ると、10% の人に配られているように読める。

## 17. 直した設定を、`Entity-Id` を付けずに 100% まで公開する（完了。ただし、全員に新旧が入れ替わって出た）

- ねらい: エラーのない設定で公開を最後まで進め、同じ人に新旧の計算が入れ替わって出るかを見る。
- 実行した内容: `uv run python run_rollout.py deploy --to fixed --strategy gradual --entity-id off`
- 結果:
  ```text
  公開の記録（公開の開始からの 分:秒）
    0:01  DEPLOYMENT_STARTED（USER） Deployment started
    2:02  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 10.00% of clients
    4:03  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 20.00% of clients
    6:04  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 40.00% of clients
    8:05  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 80.00% of clients
    10:06  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 100.00% of clients
    10:06  BAKE_TIME_STARTED（APPCONFIG） Deployment bake time started
    15:06  DEPLOYMENT_COMPLETED（APPCONFIG） Deployment completed

  流した注文: 9736 件（エラー 0 件）
  新しい計算が出た人: 100%（100 人中 100 人）
  エラーになった人: 0%（100 人中 0 人）
  最初の新しい計算: 6:05
  公開の途中で、新しい計算のあとに古い計算が出た人: 100%（100 人中 100 人）
  公開の途中での、1 人あたりの切り替わりの最大: 17 回
  ```
- 分かったこと:
  - 6 分から 10 分までの 4 分間、4 つの実行環境のうち 2 つが新しい計算、残りの 2 つが古い計算を返し続けた。注文のたびに違う実行環境で処理されるため、全員の割引率が注文のたびに変わり得る状態になった。
  - 80% の段階でも、新しい計算を返した実行環境は 2 つのままだった。実行環境が少ないと、実際の割合は、公開の記録の割合と大きくずれる。

## 18. 公開を始める秒をずらして、もう一度測る（成功）

- ねらい: 15 で考えた、アラームの評価の時刻による違いを確かめ、戻るまでの時間の幅を知る。
- 実行した内容: 14 と同じ条件の「少しずつ」を、最初のエラーが 1 分の始め（6 秒）と途中（23 秒）に出るように、開始の秒をずらして 2 回実行した。
- 結果:
  ```text
  条件 | エラーになった人 | エラーの注文 | 最初のエラー | 設定が戻った時刻 | 最後のエラー
  少しずつ（開始の秒をずらした 1 回目） | 2%（100 人中 2 人） | 15 件 | 2:09 | 3:17 | 3:15
  少しずつ（開始の秒をずらした 2 回目） | 2%（100 人中 2 人） | 13 件 | 2:04 | 3:02 | 3:04

  回                        最初のエラー   ALARM      設定が戻った
  開始の秒をずらした 1 回目  10:14:06       10:15:12   10:15:14
  開始の秒をずらした 2 回目  10:21:23       10:22:12   10:22:21
  ```
- 分かったこと:
  - 調整後の条件で自動で戻った 11 回をまとめると、最初のエラーから設定が戻るまでは 26〜88 秒。内訳は、アラームの評価を待つ時間が 17〜73 秒、`ALARM` になってから AppConfig が戻すまでが 1〜14 秒。
  - 戻ったあとも、Agent が次に問い合わせるまでは前の設定が使われる。最後のエラーは、戻ってから最長で 14 秒後だった（問い合わせの間隔は 15 秒）。
  - 時間がばらついても、エラーになった人は 2 人のままだった。10% の段階（2 分間）のうちに戻っているため。次の割合へ進む間隔を、戻るまでにかかる最長の時間より長くしておけば、影響は最初の割合の人に収まる。

## 19. 直した設定を、`Entity-Id` を付けて 100% まで公開する（成功。入れ替わりは 0 人）

- ねらい: 17 と同じ公開を `Entity-Id` ありで行い、同じ人に新旧の計算が入れ替わって出るかを比べる。
- 実行した内容:
  ```bash
  uv run python run_rollout.py deploy --to off --strategy instant --no-orders
  uv run python run_rollout.py deploy --to fixed --strategy gradual --entity-id on
  ```
- 結果:
  ```text
    15:05  DEPLOYMENT_COMPLETED（APPCONFIG） Deployment completed

  流した注文: 9752 件（エラー 0 件）
  新しい計算が出た人: 100%（100 人中 100 人）
  エラーになった人: 0%（100 人中 0 人）
  最初の新しい計算: 2:05
  公開の途中で、新しい計算のあとに古い計算が出た人: 0%（100 人中 0 人）
  公開の途中での、1 人あたりの切り替わりの最大: 1 回
  ```
- 分かったこと:
  - 全員が、古い計算から新しい計算へ 1 回だけ切り替わった。公式の説明には、割合が変わるときに、短い間だけ同じ人に違う版が返ることがあると書かれているが、1 人が約 10 秒ごとに注文する今回の測り方では、1 件も出なかった。
  - 新しい計算が出た人は、10%、20%、40%、80% の段階で、8 人、17 人、37 人、80 人だった。公開の割合とほぼ同じになった。
  - 10% の段階の 8 人は、`Entity-Id` を付けた 7 回すべてで同じ人だった。同じ `Entity-Id` を使い続けると、毎回同じ人が先に影響を受ける。

## 20. 割引率の入れ忘れを、設定を作る時点で見つけられるか（見つけられた）

- ねらい: 今回の不具合は、属性に `required` を付けておけば防げるはずなので、確かめる。
- 実行した内容: 3 つの属性に `"required": true` を付け、ゲストの割引率を入れない設定を、`aws appconfig create-hosted-configuration-version` で作ろうとした。
- 結果: エラーになり、版は増えなかった。
  ```text
  An error occurred (BadRequestException) when calling the CreateHostedConfigurationVersion operation: Error invoking extension AppConfig Feature Flags Helper: Invalid 'Content' data
  ```
  `--cli-error-format json` を付けると、足りない属性の場所も分かる。
  ```text
  "Location": "values.new_discount.attributes.guest_percent",
  "Type": "NotSatisfied",
  ```
- こうした方がよい: 必ず値が要る属性には、`required` を付ける。このハンズオンでは、検証で見つけられない不具合の代わりに使うため、付けない。

## 21. `Entity-Id` に公開の名前を足して、最初の 10% の人を変える（成功）

- ねらい: 19 で、最初の 10% が毎回同じ 8 人だった。公開のたびに同じ人が先に影響を受けるのを避けられるかを見る。
- 直した内容: `Entity-Id` を「公開の名前:人の ID」にできるようにした（`--rollout-name`）。
  ```python
  request.add_header("Entity-Id", f"{rollout_name}:{user_id}" if rollout_name else user_id)
  ```
- 実行した内容: `uv run python run_rollout.py deploy --to buggy --strategy gradual --rollout-name discount-2`
- 結果:
  ```text
    2:01  PERCENTAGE_UPDATED（APPCONFIG） Configuration available to 10.00% of clients
    3:01  ROLLBACK_COMPLETED（CLOUDWATCH_ALARM） The following CloudWatch monitors are in alarm: [arn:aws:cloudwatch:us-west-2:123456789012:alarm:hands-on-008-order-errors]

  流した注文: 2664 件（エラー 12 件）
  新しい計算が出た人: 11%（100 人中 11 人）
  エラーになった人: 2%（100 人中 2 人）
  公開の途中で、新しい計算のあとに古い計算が出た人: 0%（100 人中 0 人）
  ```
  ```text
  名前なし（7 回とも同じ）: 017 019 024 041 055 087 091 098
  名前あり（discount-2）  : 004 030 044 054 061 068 070 079 082 090 099
  ```
- 分かったこと:
  - 最初に新しい計算が出た人は、11 人全員が、名前なしの 8 人とは別の人だった。どの人が先になるかは、`Entity-Id` の文字列で決まっている。
  - 10% の段階の人数は、8 人の場合と 11 人の場合があった。100 人では、ちょうど 10 人になるとは限らない。
  - 1 回の公開の途中で名前を変えると、同じ人に新旧が入れ替わって出るおそれがある。名前は公開ごとに 1 つに決めておく。

## 22. 片付け（成功）

- ねらい: 作ったリソースをすべて削除し、残りがないことを確かめる。
- 実行した内容: 最後の注文から 71 分あけて、削除の対象を `state list` で確かめてから実行した。
  ```bash
  terraform -chdir=infra state list
  terraform -chdir=infra destroy
  ```
- 結果:
  ```text
  Destroy complete! Resources: 18 destroyed.
  ```
  18 の内訳は、AWS のリソース 15 個と `terraform_data` 3 個。README の「片付け」の一覧のコマンドは、どれも空で返った。
- 分かったこと: 削除保護のエラーは出なかった。関数のロググループも `destroy` で削除され、そのあとに作り直されていない。
