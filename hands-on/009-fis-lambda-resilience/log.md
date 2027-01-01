# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on AWS_REGION=us-west-2` を済ませた端末で、`hands-on/009-fis-lambda-resilience/` の中から実行しています。

## 01. 公式ドキュメントと料金を読む（成功）

- ねらい: 障害を起こす手順、効き始めるまでの時間、止める条件、料金を、作る前に確かめる。
- 参考にした箇所:
  - <https://docs.aws.amazon.com/fis/latest/userguide/use-lambda-actions.html>
  - <https://docs.aws.amazon.com/fis/latest/userguide/fis-actions-reference.html>
  - <https://docs.aws.amazon.com/fis/latest/userguide/actions-lambda-extension-arns.html>
  - <https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html>
  - <https://docs.aws.amazon.com/fis/latest/userguide/using-service-linked-roles.html>
  - <https://aws.amazon.com/fis/pricing/>
- 結果: 構成に反映した点は次のとおり。
  - 障害は、対象の関数に付けた拡張（レイヤー）が起こす。FIS は、障害の設定を S3 に書くだけで、関数を直接は変えない。
  - 効き始めと、消えるまでに時間がかかる。
    > You may notice a ramp-up period of up to 60s before faults begin to affect all invocations. (中略) You may also notice a ramp-down period of up to 20s after the fault has been injected.
  - 実行が短い関数では、設定を読み終わらないことがある。おすすめの関数は、検索の代わりに 0.1 秒待つ作りにした。
    > If your Lambda function runs for less than the average poll duration of 70 milliseconds then the polling thread may need multiple invocations to obtain fault configurations.
  - `aws:lambda:invocation-error` の `preventExecution` は必須の引数。`true` にすると、関数のコードを実行せずにエラーを返す。今回は、コードが動いてから失敗する場面に合わせて `false` にした。
  - 止める条件には、CloudWatch のアラームを指定する。止めた実験は再開できない。
  - 料金は「$0.10 per action-minute」。アクションが途中で止まった場合も、止まるまでの時間で数える。
    > It is calculated from the time an action starts until it stops, rounded to the nearest minute.

## 02. 作成の前の状態と、自動で作られるリソースを確かめる（成功）

- 操作: FIS の実験テンプレートと実験、Lambda の関数、アラーム、ロググループ、FIS のサービスリンクロールを、読み取りの操作で確かめた。
- 結果: `hands-on-009` で始まる名前のリソースと、FIS のテンプレート・実験は 1 つもなかった。サービスリンクロールはなかった。
  ```text
  An error occurred (NoSuchEntity) when calling the GetRole operation: The role with name AWSServiceRoleForFIS cannot be found.
  ```
- 自動で作られるリソースの見込み:

  | リソース | 作られるとき | 費用 | 対応 |
  | --- | --- | --- | --- |
  | サービスリンクロール `AWSServiceRoleForFIS` | 最初の実験の開始 | なし | 実験が全部終わってから削除する |
  | FIS が管理する EventBridge のルール | 止める条件のある実験の間（サービスリンクロールの権限からの推測） | なし | 実験のあとに、残っていないかを確かめる |
  | S3 の障害の設定のファイル | 実験の開始 | ごくわずか | 実験の終わりに FIS が消す。残っていても、バケットと一緒に削除される |
  | Lambda のロググループ | 関数の最初の実行 | ごくわずか | 自動で作らせず、Terraform で先に作る（保持 1 日） |

- FIS の実験のログは設定しない。アクションの開始と終わりの時刻は、`aws fis get-experiment` で読める。

## 03. AWS を呼ばない処理のテストを先に書く（成功）

- 操作: 2 つの関数（`infra/lambda/`）と、測定の処理（`fis_check/`）のテストを書き、失敗を確かめてから実装した。
- 結果:
  ```text
  E   ModuleNotFoundError: No module named 'recommend'
  E   ModuleNotFoundError: No module named 'fis_check.calls'
  E   ModuleNotFoundError: No module named 'fis_check.load'. Did you mean: 'fis_check.slots'?
  ```
  実装のあと:
  ```text
  67 passed in 1.19s
  ```
- 設計で決めたこと:
  - **同時実行の数え方**: 呼び出し元が 0.5 秒で待つのをやめても、おすすめの関数は 2 秒動き続ける。再試行すると、前の実行が残ったまま次の実行が始まる。3 回試すと、商品ページ 1 とおすすめ 3 で、1 回の表示が最大 4 つの同時実行を使う。このため、測る側（`fis_check/slots.py`）で、残っている実行が終わるまで次の表示を始めないようにした。
  - **失敗の見分け方**: Lambda の `Invoke` は、関数がエラーで終わっても HTTP 200 を返す。SDK の再試行の対象にならないため、`FunctionError` を見て、自分のコードで再試行する。
  - **備えの比べ方**: 備えごとに関数を分けず、1 つの関数を要求の `strategy` で切り替える。同じ障害の中で順番に呼び、条件をそろえる。
  - **始める前の検査**: 対象がおすすめの関数 1 つだけか、アクションが `aws:lambda:` だけか、止める条件があるか、アクションの合計が 30 分を超えないかを、`run_experiment.py` が確かめる。1 つでも合わなければ始めない。

## 04. Terraform の検査と、作成の予定を確かめる（成功）

- 操作: `terraform -chdir=infra validate` と `terraform -chdir=infra plan`
- 結果:
  ```text
  Success! The configuration is valid.
  Plan: 19 to add, 0 to change, 0 to destroy.
  ```
- 公式の例から変えた点: FIS のロールの `lambda:GetFunction` は、例では `"Resource": "*"`。おすすめの関数の ARN に絞った。例にある `tag:GetResources` は、対象をタグで探すときの権限とみて、外した。この 2 つで動くかは、最初の実験で確かめる。

## 05. 実験の計画

| 順 | 実験 | 障害 | 長さ | 見ること |
| --- | --- | --- | --- | --- |
| 1 | なし | なし | - | 障害がないときの表示の時間 |
| 2 | `delay-100`（間隔 60 秒） | 2 秒の遅延、100% | 3 分 | 公式の既定の設定で、効き始めるまでと消えるまでの時間。対策のない表示 |
| 3 | `error-100` | エラー、100% | 2 分 | 対策のない表示と、備えの比較 |
| 4 | `delay-100`（間隔 10 秒） | 2 秒の遅延、100% | 3 分 | 備えの比較 |
| 5 | `error-50` | エラー、50% | 3 分 | 再試行が効く場面 |
| 6 | `delay-50` | 2 秒の遅延、50% | 3 分 | 再試行が効く場面と、表示の時間 |
| 7 | `error-stop`（標準のメトリクス） | エラー、100% | 最大 5 分 | アラームで止まるまでの時間と、障害が消えるまでの時間 |
| 8 | `error-stop`（10 秒単位のメトリクス） | エラー、100% | 最大 5 分 | 7 と比べて、止まるまでの時間が短くなるか |

合計は最大 24 分。上限の 30 分までの残りは、測り直しに使う。

## 06. 止めるまでの時間を短くするメトリクスを用意する（成功）

- ねらい: Lambda の標準のメトリクスは 1 分ごとに出るため、アラームが鳴るまでに 1 分以上かかる見込み。10 秒ごとに集計すると短くなるかを、8 の実験で比べる。
- 参考にした箇所:
  - <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-evaluation.html>
    > If you set an alarm on a high-resolution metric, you can specify a high-resolution alarm with a period of 10 seconds, 20 seconds, or 30 seconds.
  - <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format_Specification.html>
    > Setting this to 1 specifies this metric as a high-resolution metric, so that CloudWatch stores the metric with sub-minute resolution down to one second.
- 実行した内容: 商品ページの関数が、失敗なら 1、成功なら 0 のメトリクス `PageErrors` をログに書く処理を足した（失敗するテストを先に書いた）。`-var high_resolution_stop=true` のときだけメトリクスを出し、同じアラームの集計を 10 秒に切り替える。ディメンションは付けず、カスタムメトリクスを 1 つにした。
- 結果: どちらの設定でも `Plan: 19 to add`。テストは `70 passed`。

## 07. リソースを作り、FIS の拡張が有効かを確かめる（成功）

- 操作: `terraform -chdir=infra apply -var slow_poll_seconds=60`。そのあと、備えごとに商品ページを 1 回ずつ呼んだ。
- 結果: `Apply complete! Resources: 19 added, 0 changed, 0 destroyed.`。最初の 1 回は、コールドスタートで 735 ミリ秒だった。2 回目からは 119〜153 ミリ秒。
- おすすめの関数のログに、拡張の行が出た。
  ```text
  {"timestamp":"...","level":"INFO","fields":{"message":"AWS FIS EXTENSION - extension enabled 1.0.6"}}
  {"timestamp":"...","level":"INFO","fields":{"message":"AWS FIS EXTENSION - polling S3 for active faults impacting this Lambda function"}}
  {"timestamp":"...","level":"INFO","fields":{"message":"AWS FIS EXTENSION - no active faults found (updated polling interval 60s)"}}
  ```
- 公式の説明との違い: 拡張のログは、関数のログの形式（今回はテキスト）に合わせて出ると説明されている（use-lambda-actions.html の「Logging」）。実際は、テキストの設定でも JSON で出た。
- テンプレートを作った時点では、サービスリンクロールは作られていない（`NoSuchEntity`）。

## 08. 障害がないときの表示を測る（成功）

- 操作: `uv run python run_experiment.py baseline --before 40 --label 0-baseline`
- 結果:
  ```text
  備え                                     表示できた割合  中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                100.0%（30/30）  120 ms             128 ms                1.0 回
  (a) 上限 0.5 秒                         100.0%（30/30）  120 ms             127 ms                1.0 回
  (b) 上限 + 再試行                       100.0%（30/30）  120 ms             126 ms                1.0 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（30/30）  120 ms             127 ms                1.0 回
  (c') 上限 + おすすめなしで表示          100.0%（29/29）  120 ms             123 ms                1.0 回
  ```
- 分かったこと: 障害がなければ、備えによる差はない。

## 09. 公式の既定の設定で、おすすめの関数を 2 秒遅らせる（成功）

- ねらい: 公式の手順のとおりの設定（読みに行く間隔 60 秒）で、障害が効き始めるまでの時間と、対策のない商品ページへの影響を見る。
- 操作: `uv run python run_experiment.py delay-100 --strategies none --label 1-delay-poll-60 --before 10 --after 40`
- FIS の権限: `lambda:GetFunction` をおすすめの関数だけに絞り、`tag:GetResources` を外したままで、実験が始まった。対象を ARN で指定する場合、公式の例より狭い権限で動く。
- 実験が始まると、次の 3 つが自動で作られた。
  - サービスリンクロール `AWSServiceRoleForFIS`
  - S3 の障害の設定のファイル `FisConfigs/arn:aws:lambda:us-west-2:123456789012:function:hands-on-009-recommend/<実験の ID>-delay`（251 バイト）
  - EventBridge のルール `FIS-Experiment-<実験の ID>`（`ManagedBy` は `fis.amazonaws.com`）。止める条件のアラームの状態の変化を受け取る。
    ```text
    {"source": ["aws.cloudwatch"],"detail-type" : ["CloudWatch Alarm State Change"],"resources": ["arn:aws:cloudwatch:us-west-2:123456789012:alarm:hands-on-009-throttles"],"detail": { "state": { "value": [ "ALARM", "INSUFFICIENT_DATA" ] } }}
    ```
- 分かったこと: このルールは、`ALARM` だけでなく `INSUFFICIENT_DATA`（データ不足）への変化も受け取る。呼び出しがない時間にアラームがデータ不足になると、障害の影響がなくても実験が止まる可能性がある。今回のアラームは `treat_missing_data = "notBreaching"` を指定していて、データがない時間を正常とみなす。データ不足で実際に止まるかは確かめていない。
- 結果:
  ```text
  障害の間
  備え         表示できた割合    中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし    100.0%（98/98）  2,118 ms           2,126 ms                1.0 回
  ```
  商品ページが、正常か遅いかの切り替わり（アクションの開始からの秒数）:
  ```text
     -31.3 〜     28.5 秒  正常  236 件
      28.7 〜    179.0 秒  影響あり  133 件
     180.0 〜    228.0 秒  正常  188 件
  ```
  同じ時間帯の、拡張のログ（抜粋）:
  ```text
     -31.4 AWS FIS EXTENSION - no active faults found (updated polling interval 60s)
      28.6 AWS FIS EXTENSION - polling S3 for active faults impacting this Lambda function
      28.6 AWS FIS EXTENSION - found active faults (updated polling interval 20s)
      （中略。20 秒ごとに読む）
     170.2 AWS FIS EXTENSION - found active faults (updated polling interval 20s)
     190.4 AWS FIS EXTENSION - no active faults found (updated polling interval 60s)
  ```
- 分かったこと:
  - 対策のない商品ページは、表示できるが、120 ミリ秒から 2,118 ミリ秒に遅くなる。
  - 実験を始めてから、アクションが始まるまでに約 20 秒かかった。アクションが始まってから効き始めるまでが、28.7 秒。拡張が前に読んだ時刻の 60 秒あとに、次に読んだ時点で効き始めた。効き始めるまでの時間は、始めたときが 60 秒の間隔のどこに当たるかで変わる。
  - 障害がある間は、読みに行く間隔が 20 秒に縮まる。
- 公式の説明との違い: use-lambda-actions.html の「Understanding polling」は、障害のあと、消えるまでに最大 20 秒かかることがあると説明している。今回は、拡張が次に読んだ 190 秒を待たず、予定の 180 秒で正常に戻った。時間どおりに終わった実験では、拡張が終わりの時刻を知っているとみられる。途中で止めた場合は、止める条件の実験で確かめる。
- 直した内容（測定の処理）:
  - 切り上げで数えると、180.7 秒のアクションが 4 分になり、上限の管理がずれた。料金の説明と同じく、最も近い分に丸める。
  - 障害が消えるのがアクションの終わりの時刻より 0.7 秒早く、障害の間の集計に正常な表示が混ざった。終わりの直前 5 秒を集計から除く。

## 10. 設定を読みに行く間隔を 10 秒に縮める（適用は成功。効果なし）

- 操作: `terraform -chdir=infra apply`（`AWS_FIS_SLOW_POLL_INTERVAL_SECONDS` が `60` から `10` に変わる）
- 理由: 備えを比べる実験で、効き始めるのを待つ時間を短くするため。実際には短くなっていなかった（12 を参照）。

## 11. おすすめの関数を 100% 失敗させて、備えを比べる（成功。効き始めが見込みより遅い）

- ねらい: エラーの障害で、対策のない商品ページと、4 つの備えを比べる。
- 操作: `uv run python run_experiment.py error-100 --label 2-error-100 --before 10 --after 20`
- 結果（アクションの開始から 15 秒のあとを集計した、最初の版）:
  ```text
  障害の間
  備え                                     表示できた割合  中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                 34.8%（16/46）  146 ms             161 ms                1.0 回
  (a) 上限 0.5 秒                          34.8%（16/46）  145 ms             162 ms                1.0 回
  (b) 上限 + 再試行                        33.3%（15/45）  727 ms             776 ms                2.3 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（46/46）  723 ms             774 ms                2.3 回
  (c') 上限 + おすすめなしで表示          100.0%（46/46）  145 ms             160 ms                1.0 回

  効き始め: {'first_affected_s': 38.4, 'last_healthy_s': 35.8}
  ```
- 考えた原因: 100% の障害なのに、対策のない表示が 34.8% 成功している。間隔を 10 秒にしたのに、効き始めまで約 36 秒かかっていて、効く前の表示が混ざっている。間隔の設定が効いていないとみて、拡張のログを調べた。

## 12. 間隔を 10 秒にしても、60 秒のままになる（失敗 → 解決）

- 操作: 11 の時間帯の、拡張のログを読んだ（左の数字は、アクションの開始からの秒数）。
- 結果:
  ```text
   -23.7 AWS FIS EXTENSION - Validation: cold-polling interval must be greater or equal to hot-polling interval (20). Using default value: 60
   -23.6 AWS FIS EXTENSION - no active faults found (updated polling interval 60s)
    36.5 AWS FIS EXTENSION - found active faults (updated polling interval 20s)
    56.7 AWS FIS EXTENSION - found active faults (updated polling interval 20s)
  ```
- 原因: `AWS_FIS_SLOW_POLL_INTERVAL_SECONDS` に、障害の間の間隔（20 秒）より短い値を入れると、拡張が既定の 60 秒に戻す。ログに 1 行出るだけで、関数の設定も実験もエラーにならない。
- 公式の説明との違い: use-lambda-actions.html の「Understanding polling」と環境変数の一覧は、この値を小さくすると読む回数が増えると説明している。20 秒の下限は、読んだ範囲では見つからなかった。
  > You can adjust the polling interval by setting the `AWS_FIS_SLOW_POLL_INTERVAL_SECONDS` environment variable (default 60s). A lower value will poll more often but incur greater performance impact and cost.
- 直した内容: 間隔を 20 秒に変えた。`infra/variables.tf` に、20 未満の値をエラーにする検査を足した。
  ```text
  Error: Invalid value for variable
    slow_poll_seconds は 20 以上にしてください。20 より短い値は、FIS の拡張が既定の 60 秒に戻します。
  ```
- 11 の結果の直し方: 実際の間隔（60 秒）に合わせて、アクションの開始から 65 秒のあとだけで集計し直した。
  ```text
  備え                                     表示できた割合  中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                   0.0%（0/19）  154 ms             231 ms                1.0 回
  (a) 上限 0.5 秒                            0.0%（0/19）  151 ms             162 ms                1.0 回
  (b) 上限 + 再試行                          0.0%（0/19）  758 ms             780 ms                3.0 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（19/19）  748 ms             780 ms                3.0 回
  (c') 上限 + おすすめなしで表示          100.0%（19/19）  148 ms             164 ms                1.0 回
  ```
- 分かったこと:
  - おすすめの関数が必ず失敗するとき、対策のない商品ページは 1 回も表示できない。
  - 待つ時間の上限と再試行だけでは、表示できた割合は 0% のまま。再試行は、表示の時間を 151 ミリ秒から 758 ミリ秒に延ばし、おすすめの関数の呼び出しを 3 倍にしただけだった。
  - おすすめなしで表示する備えを足すと、100% 表示できた。再試行しない (c') のほうが速い。
- こうした方がよい: FIS の環境変数を変えたら、拡張のログに `Validation` の行がないかを確かめる。

## 13. おすすめの関数を 100% 遅らせて、備えを比べる（成功）

- ねらい: 2 秒の遅延で、4 つの備えを比べる。間隔を 20 秒にした効果も見る。
- 操作: `uv run python run_experiment.py delay-100 --label 3-delay-100 --before 10 --after 20`
- 結果:
  ```text
  障害の間
  備え                                     表示できた割合    中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                100.0%（10/10）  2,122 ms           2,133 ms                1.0 回
  (a) 上限 0.5 秒                            0.0%（0/10）    540 ms             546 ms                1.0 回
  (b) 上限 + 再試行                          0.0%（0/10）  1,912 ms           1,924 ms                3.0 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（10/10）  1,915 ms           1,923 ms                3.0 回
  (c') 上限 + おすすめなしで表示          100.0%（10/10）    538 ms             544 ms                1.0 回

  効き始め: {'first_affected_s': 17.2, 'last_healthy_s': 15.8}
  ```
  拡張のログ:
  ```text
    -3.3 AWS FIS EXTENSION - no active faults found (updated polling interval 20s)
    16.8 AWS FIS EXTENSION - found active faults (updated polling interval 20s)
  ```
  おすすめの関数の `ConcurrentExecutions`（最大）は、対策なしだけの実験（09）で 2、この実験で 3 だった。
- 分かったこと:
  - 間隔を 20 秒にすると、効き始めるまでが 17.2 秒になった。
  - 待つ時間の上限だけを足すと、遅いが開けるページが、速く失敗するページに変わる。表示できた割合は 100% から 0% に下がった。
  - 再試行とおすすめなしの表示を組み合わせた (c) は、100% 表示できるが、中央値が 1,915 ミリ秒。対策なしの 2,122 ミリ秒とほとんど変わらない。3 回とも上限まで待つため。
  - 再試行しない (c') は、100% 表示でき、中央値が 538 ミリ秒だった。
  - 待つのをやめた実行は、おすすめの関数の側では動き続ける。再試行すると、同時実行が 1 回の表示につき最大 3 つになる。遅いときほど、呼び出し先の負荷が増える。
- 件数が 10 回ずつと少ないのは、待つのをやめた実行が終わるまで、次の表示を始めないようにしているため。同時実行を 4 つまでに抑えている。

## 14. おすすめの関数を 50% だけ失敗させて、備えを比べる（成功）

- ねらい: 一部の呼び出しだけが失敗するとき、再試行が効くかを見る。
- 操作: `uv run python run_experiment.py error-50 --label 4-error-50 --before 10 --after 20`
- 結果:
  ```text
  障害の間
  備え                                     表示できた割合  中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                 50.0%（38/76）  129 ms             160 ms                1.0 回
  (a) 上限 0.5 秒                          57.9%（44/76）  141 ms             162 ms                1.0 回
  (b) 上限 + 再試行                        80.5%（62/77）  368 ms             745 ms                2.0 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（76/76）  361 ms             731 ms                1.8 回
  (c') 上限 + おすすめなしで表示          100.0%（76/76）  120 ms             145 ms                1.0 回
  ```
  障害の間のおすすめの関数の呼び出しは、519 回のうち 269 回（51.8%）が失敗していた。
- 分かったこと:
  - 一部だけが失敗するときは、再試行が効く。表示できた割合は 50.0% から 80.5% に上がった。
  - (a) の 57.9% は、対策なしとの差ではなく、失敗の当たり方のばらつきとみられる。エラーはすぐに返るため、待つ時間の上限は働かない。
  - 中央値は 129 ミリ秒から 368 ミリ秒に延びた。再試行した表示は、その分だけ遅くなる。
- おすすめまで表示できた割合は、(c) が 93.4%（71/76）、(c') が 46.1%（35/76）だった。ページが開くことは同じでも、一部だけが失敗するときは、再試行する (c) のほうが、おすすめを多く見せられる。
- 次に試すこと: 遅延のときは再試行しないほうがよく（13）、エラーのときは再試行したほうがよい（14）。エラーのときだけ再試行し、時間切れなら再試行をやめる備え (d) を足して測る。

## 15. おすすめの関数を 50% だけ遅らせて、備えを比べる（成功）

- ねらい: 一部の呼び出しだけが遅いとき、上限と再試行で、遅い 1 回を避けられるかを見る。
- 操作: `uv run python run_experiment.py delay-50 --label 5-delay-50 --before 10 --after 20`
- 結果:
  ```text
  障害の間
  備え                                     表示できた割合    中央値  95 パーセンタイル  おすすめを呼んだ回数
  対策なし                                100.0%（21/21）  2,119 ms           2,125 ms                1.0 回
  (a) 上限 0.5 秒                          52.4%（11/21）    163 ms             539 ms                1.0 回
  (b) 上限 + 再試行                        95.2%（20/21）    152 ms           1,518 ms                1.7 回
  (c) 上限 + 再試行 + おすすめなしで表示  100.0%（20/20）    122 ms           1,867 ms                1.6 回
  (c') 上限 + おすすめなしで表示          100.0%（21/21）    504 ms             506 ms                1.0 回
  ```
  おすすめまで表示できた割合は、(c) が 90.0%（18/20）、(c') が 47.6%（10/21）だった。
- 分かったこと:
  - 一部だけが遅いときは、再試行で遅い 1 回を避けられることが多い。(b) は 95.2% 表示できた。
  - ただし、続けて遅い呼び出しに当たると、(c) の 95 パーセンタイルは 1,867 ミリ秒になる。再試行しない (c') は 506 ミリ秒で頭打ちになる。
  - おすすめを多く見せるか、表示の時間をそろえるかの選択になる。
- 次に試すこと: 備え (d) を足した関数を配置する。その前に、実験を自動で止められるかを先に確かめる（アクションの分数を残しておくため）。

## 16. 商品ページのエラーが増えたら、標準のメトリクスのアラームで実験を止める（成功）

- ねらい: 止める条件で実験が自動で止まるか、止まるまでに何秒かかるか、止まったあとに障害が残るかを見る。
- 参考にした箇所: [Stop conditions for AWS FIS](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)
- 操作: アラームが `OK` であることを確かめてから、`uv run python run_experiment.py error-stop --strategies none --label 6-stop-standard --before 10 --after 60`
- アラーム: `AWS/Lambda` の `Errors`（商品ページの関数）が、60 秒に 5 件以上
- 結果:
  ```text
  実験の状態: stopped（Experiment halted by stop condition.）
  効き始め: {'first_affected_s': 15.0, 'last_healthy_s': 14.7}
  終わってから、影響が消えるまで: 6.2 秒
  アラームが鳴るまで: 68.0 秒、実験が止まるまで: 68.9 秒
  ```
  商品ページの表示（アクションの開始からの秒数）:
  ```text
     -22.2 〜     14.7 秒  正常  134 件
      15.0 〜     75.1 秒  影響あり  234 件
      75.3 〜    139.6 秒  正常  250 件
  ```
  拡張のログ:
  ```text
    15.1 found active faults (updated polling interval 20s)
    35.3 found active faults (updated polling interval 20s)
    55.4 found active faults (updated polling interval 20s)
    75.5 no active faults found (updated polling interval 20s)
  ```
  アラームの理由:
  ```text
  Threshold Crossed: 1 datapoint [51.0 (01/01/27 08:26:00)] was greater than or equal to the threshold (5.0).
  ```
- 分かったこと:
  - 実験は自動で止まった。アラームが鳴ってから実験が止まるまでは 0.9 秒。
  - 時間がかかったのは、アラームが鳴るまで。最初のエラーから 53 秒かかり、その間に商品ページは 200 回以上失敗した。鳴った時点の集計は 51 件で、しきい値の 5 件は最初の数秒で超えていた。
  - 実験が止まっても、障害は 6.2 秒残った。拡張が次に設定を読みに行った時刻（75.5 秒）に消えている。途中で止めた場合は、次に読みに行くまで障害が残る。
  - 決めた時間どおりに終わった実験（13 など）では、次の読み込みを待たずに正常に戻っていた。途中で止めた場合とは動きが違う。
- 次に試すこと: アラームの集計を 10 秒ごとにして、鳴るまでの時間が縮むかを見る。

## 17. アラームの集計を 10 秒ごとにして、実験を止める（成功）

- ねらい: アラームが鳴るまでの時間が、どこまで縮むかを見る。
- 参考にした箇所: Lambda の標準のメトリクスは 1 分ごと。10 秒ごとに集計するには、高解像度のカスタムメトリクス（`StorageResolution: 1`）が必要（[Embedded metric format の仕様](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format_Specification.html)）。
- 操作: `terraform -chdir=infra apply -var high_resolution_stop=true` のあと、`uv run python run_experiment.py error-stop --strategies none --label 7-stop-high-resolution --before 10 --after 60`
- アラーム: 商品ページの関数がログに出す `PageErrors` が、10 秒に 5 件以上
- 結果:
  ```text
  実験の状態: stopped（Experiment halted by stop condition.）
  効き始め: {'first_affected_s': 9.8, 'last_healthy_s': 9.5}
  終わってから、影響が消えるまで: 1.6 秒
  アラームが鳴るまで: 26.9 秒、実験が止まるまで: 28.1 秒
  ```
  商品ページの表示（アクションの開始からの秒数）:
  ```text
     -22.3 〜      9.5 秒  正常  113 件
       9.8 〜     29.7 秒  影響あり  78 件
      30.0 〜     94.6 秒  正常  236 件
  ```
  アラームの理由:
  ```text
  Threshold Crossed: 1 datapoint [11.0 (01/01/27 08:30:20)] was greater than or equal to the threshold (5.0).
  ```
- 標準のメトリクス（16）との比較:

  | | 標準のメトリクス（60 秒） | カスタムメトリクス（10 秒） |
  | --- | --- | --- |
  | 最初のエラーから、アラームが鳴るまで | 53.0 秒 | 17.1 秒 |
  | アラームが鳴ってから、実験が止まるまで | 0.9 秒 | 1.2 秒 |
  | 実験が止まってから、障害が消えるまで | 6.2 秒 | 1.6 秒 |
  | 表示できなかった回数 | 234 回 | 78 回 |

- 分かったこと:
  - アラームが鳴るまでの時間が、約 3 分の 1 になった。表示できなかった回数も、234 回から 78 回に減った。
  - 止まってから障害が消えるまでの差（6.2 秒と 1.6 秒）は、アラームの設定とは関係がない。拡張が次に設定を読みに行く時刻までの残りの時間で決まる。最大で 20 秒になる。
- それぞれ 1 回ずつの測定。何回も測った平均ではない。
- 次に試すこと: 備え (d) を測る。アラームは標準のメトリクスに戻す。

## 18. エラーのときだけ再試行する備え (d) を、100% の遅延で測る（成功）

- ねらい: 時間切れのときに再試行をやめると、表示の時間が (c') と同じになるかを見る。
- 直した内容: `infra/lambda/product_page.py` に備え (d) を足した。上限は 0.5 秒、エラーなら最大 3 回まで再試行、時間切れなら再試行せずに、おすすめなしで表示する。
  ```python
  # 遅いときは、次も遅い見込みが高い。備えの設定に従って、再試行をやめる。
  if result == "timeout" and not strategy.retry_after_timeout:
      break
  ```
- 操作: 関数を配置し直したあと、`uv run python run_experiment.py delay-100 --strategies fallback,fallback-no-retry,fallback-retry-errors --label 8-delay-100-d --before 5 --after 10`
- 結果:
  ```text
  障害の間
  備え                                               表示できた割合  おすすめも表示    中央値  95 パーセンタイル  おすすめを呼んだ回数
  (c) 上限 + 再試行 + おすすめなしで表示            100.0%（19/19）            0.0%  1,872 ms           1,921 ms                3.0 回
  (c') 上限 + おすすめなしで表示                    100.0%（19/19）            0.0%    532 ms             543 ms                1.0 回
  (d) 上限 + エラーだけ再試行 + おすすめなしで表示  100.0%（19/19）            0.0%    534 ms             544 ms                1.0 回
  ```
- 分かったこと: (d) は、遅延のときに (c') と同じ動きになった。中央値は (c) の 1,872 ミリ秒に対して 534 ミリ秒で、おすすめの関数の呼び出しも 1 回で済む。
- 次に試すこと: 50% のエラーで、(d) が (c) と同じくらいおすすめを表示できるかを見る。

## 19. 備え (d) を、50% のエラーで測る（成功）

- ねらい: すぐに返るエラーでは、(d) が (c) と同じくらいおすすめを表示できるかを見る。比べる備えを 3 つに減らし、1 つあたりの件数を増やす。
- 操作: `uv run python run_experiment.py error-50 --strategies fallback,fallback-no-retry,fallback-retry-errors --label 9-error-50-d --before 5 --after 10`
- 結果:
  ```text
  障害の間
  備え                                                 表示できた割合  おすすめも表示  中央値  95 パーセンタイル  おすすめを呼んだ回数
  (c) 上限 + 再試行 + おすすめなしで表示            100.0%（125/125）           94.4%  141 ms             724 ms                1.7 回
  (c') 上限 + おすすめなしで表示                    100.0%（126/126）           50.0%  119 ms             140 ms                1.0 回
  (d) 上限 + エラーだけ再試行 + おすすめなしで表示  100.0%（125/125）           90.4%  162 ms             749 ms                1.7 回
  ```
- 分かったこと: (d) は、エラーのときは再試行するため、おすすめを 90.4% 表示できた。再試行しない (c') の 50.0% より多い。3 回とも失敗する割合は計算上 12.5% なので、(c) と (d) の差はばらつきの範囲とみられる。
- 次に試すこと: 50% の遅延と、100% のエラーでも (d) を測る。

## 20. 測定の処理の見直し（不具合を直した）

- きっかけ: 手順を最初から実行する人の立場で、コードを読み直した。
- 見つかったことと、直した内容（失敗するテストを先に書いた）:
  - boto3 は環境変数 `AWS_REGION` を読まない（読むのは `AWS_DEFAULT_REGION`）。プロファイルの既定のリージョンが違うと、関数が見つからない。→ クライアントを作るときに `AWS_REGION` を渡す。
  - 実験の途中で Ctrl+C などで抜けると、その実験の分数が記録されず、30 分の上限を超えられた。→ 始める前に予定の分数を書き、終わったら実績に置き換える。
  - 呼び出しが実験の前に中断していても、実験を始めていた。→ 始める前に確かめる。
  - 権限の不足などの設定の誤りが、障害による失敗と同じ「表示できなかった」に数えられた。→ 見込みにない失敗では、測定をやめる。
  - 「対策なし」を呼んでいない実験で、影響が消えるまでの時間が 0 秒と出た。→ 測っていないものは出さない。
  - テストは、関数のコードを読み込む時点で、実際の AWS の設定を読んでいた。`AWS_PROFILE` のプロファイルがない環境では、テストが始まらない。→ 読み込みの前に、ダミーの認証情報に置き換える。
- ここまでの測定の結果には、どれも影響していない。使ったプロファイルの既定のリージョンは `us-west-2` で、中断した実験と、見込みにない失敗はなかった。

## 21. 備え (d) を、50% の遅延で測る（(d) の弱点がわかった）

- 操作: `uv run python run_experiment.py delay-50 --strategies fallback,fallback-no-retry,fallback-retry-errors --label 10-delay-50-d --before 5 --after 10`
- 結果:
  ```text
  障害の間
  備え                                               表示できた割合  おすすめも表示  中央値  95 パーセンタイル  おすすめを呼んだ回数
  (c) 上限 + 再試行 + おすすめなしで表示            100.0%（30/30）           90.0%  160 ms           1,867 ms                1.7 回
  (c') 上限 + おすすめなしで表示                    100.0%（29/29）           44.8%  504 ms             514 ms                1.0 回
  (d) 上限 + エラーだけ再試行 + おすすめなしで表示  100.0%（29/29）           37.9%  504 ms             524 ms                1.0 回
  ```
- 分かったこと:
  - 一部だけが遅いときは、(d) は時間切れで再試行をやめるため、おすすめを 37.9% しか表示できない。(c) は 90.0%。
  - その代わり、(d) の表示は 0.52 秒（95 パーセンタイル）で頭打ちになる。(c) は 1.87 秒。
  - どちらがよいかは、おすすめを見せることと、表示の速さのどちらを優先するかで決まる。今回は、商品ページが速く開くことを優先して (d) にする。
- 次に試すこと: 残りの 100% のエラーで (d) を測って、片付けに進む。

## 22. 備え (d) を、100% のエラーで測る（成功）

- 操作: `uv run python run_experiment.py error-100 --strategies fallback,fallback-no-retry,fallback-retry-errors --label 11-error-100-d --before 5 --after 10`
- 結果:
  ```text
  障害の間
  備え                                               表示できた割合  おすすめも表示  中央値  95 パーセンタイル  おすすめを呼んだ回数
  (c) 上限 + 再試行 + おすすめなしで表示            100.0%（44/44）            0.0%  741 ms             762 ms                3.0 回
  (c') 上限 + おすすめなしで表示                    100.0%（44/44）            0.0%  145 ms             157 ms                1.0 回
  (d) 上限 + エラーだけ再試行 + おすすめなしで表示  100.0%（44/44）            0.0%  741 ms             761 ms                3.0 回
  ```
- 分かったこと: すべてが失敗するときは、(d) は (c) と同じ動きになり、3 回試してから、おすすめなしで表示する。表示は 0.74 秒。
- これで、おすすめなしで表示する 3 つの備えは、4 つの障害のすべてで、ページを 100% 表示できた。スロットリングは、どちらの関数でも 0 件。
- アクションの分数: 11 回の実験の合計で 27 分。

## 23. 片付け（成功）

- 削除の前に確かめたこと:
  - 動いている実験がない。FIS の実験の記録は、このハンズオンの 11 回だけ。
  - `terraform state list` の対象は、`hands-on-009-` で始まる名前の 19 個だけ。
  - S3 のバケットは空だった。障害の設定のファイルは、実験が終わるたびに FIS が消している。
- 操作: `terraform -chdir=infra destroy`
- 結果:
  ```text
  Destroy complete! Resources: 19 destroyed.
  ```
- 残りの確認: 関数、ロググループ、バケット、IAM ロール、アラーム、実験テンプレート、EventBridge のルール（`FIS-Experiment` で始まるもの）は、どれも空で返った。
- サービスリンクロール: 最初の実験の前にはなく、ほかに FIS のテンプレートもないため、`aws iam delete-service-linked-role --role-name AWSServiceRoleForFIS` で削除した。確かめると、次のエラーで返る。
  ```text
  An error occurred (NoSuchEntity) when calling the GetRole operation: The role with name AWSServiceRoleForFIS cannot be found.
  ```
- 終わった実験の記録は、削除のあとも FIS に 120 日間残る。
