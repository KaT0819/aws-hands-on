# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- エラー文は原文のまま載せています。
- コマンドは、README の「2. リソースを作る」の環境変数を設定した端末で、`hands-on/006-cloudfront-functions-fetch/` の中から実行しています。

## 01. 公式ドキュメント、サンプル、料金を読む（成功）

- 参考にした箇所:
  - 仕様: <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/helper-functions-network-calls.html>
  - 上限: <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html>
  - 関数 URL を CloudFront だけに限る方法: <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-lambda.html>
  - 公式のサンプル: <https://github.com/aws-samples/amazon-cloudfront-functions/tree/main/network-call-agent-authz>
  - ログ: <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/edge-functions-logs.html>
  - 料金: <https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/>
- 結果: 構成に反映した点は次のとおり。
  - 呼び出し先は、同じディストリビューションのオリジンだけ。URL は渡せず、`originId` とパスで指定する。
  - 1 回の実行で呼べるのは 1 回だけ。1 秒で時間切れになり、変更できない。
    > A network call times out after 1 second even when the origin is configured with a longer response timeout.
  - 処理しないエラーは、閲覧者に 503 で返る。
    > If an error is not caught, the function fails and CloudFront returns HTTP 503 to the viewer.
  - 関数 URL に本文つきの POST を送るときは、本文の SHA-256 を自分で付ける。
    > For those calls, your function must add an `x-amz-content-sha256` header with the SHA-256 digest of the body.
  - 公式のサンプルが前提にしている確認先は、Lambda Web Function。サンプルの README にも、関数 URL の場合は `x-amz-content-sha256` が必要だと書いてある。`index.js` には、このヘッダーは入っていない。
- 費用の見込み: `cf.fetch()` は 100 万回で 0.10 USD、関数の実行も 100 万回で 0.10 USD。KeyValueStore は、関数の中からの読み取りが 100 万回で 0.03 USD、関数の外からの API の呼び出しが 1,000 回で 1 USD。API の呼び出しを 100 回以内にすれば、全体で 0.1 USD ほどに収まる。

## 02. 作成の前の状態と、自動で作られるリソースを確かめる（成功）

- 操作: CloudFront のディストリビューション、関数、KeyValueStore、OAC、独自のポリシーと、us-west-2 の Lambda の関数、DynamoDB のテーブル、us-east-1 と us-west-2 のロググループの一覧を取った。
- 結果: `handson006` で始まる名前のリソースは、どれにもなかった。CloudFront のリソースは 0 件。
- 自動で作られるリソース:

  | リソース | 作るもの | 対応 |
  | --- | --- | --- |
  | `/aws/cloudfront/function/<関数の名前>`（us-east-1） | `console.log()` を含む関数の、最初のログの出力 | Terraform の管理の外にできる。最後に名前を確かめて削除する |
  | `/aws/lambda/<関数の名前>`（us-west-2） | Lambda の最初の実行 | 自動で作らせず、Terraform で先に作る（保持 1 日） |

- 時間で課金されるリソースはない。ロググループは、残しても保存量の分だけの課金になる。

## 03. AWS を呼ばない処理の試験を先に書く（成功）

- 操作: CloudFront の関数（Vitest）と、Lambda の関数・スクリプトの処理（pytest）の試験を書き、失敗を確かめてから実装した。
- CloudFront の関数の試験で決めたこと:
  - 実行環境が `export` に対応しないため、関数のファイルにも `export` を書けない。ファイルを文字列で読み、`import` の行を外して、差し替えた `cf` を渡す形にした。配信するコードと、試験するコードが同じになる。
  - 許可、契約切れ、Cookie なし、時間切れ、接続の失敗、確認先の 403・429・502、JSON でない本文、`allowed` がない本文を確かめる。
- 結果（実装の前）:
  ```text
  Error: ENOENT: no such file or directory, open '.../functions/no-catch.js'
  Test Files  3 failed (3)

  ModuleNotFoundError: No module named 'report_gate.web'
  4 errors in 0.08s
  ```
  実装のあと:
  ```text
  Tests  33 passed (33)
  34 passed in 1.26s
  ```

## 04. リソースを作り、確認なしの配信を見る（成功）

- ねらい: 確認を足す前の状態で、契約のない人がキャッシュのページを読めることを見る。
- 操作: `terraform -chdir=infra apply`（28 個。約 4 分半。ディストリビューションが約 3 分、KeyValueStore が約 1 分）→ `uv run python seed.py` → `uv run python view.py /open/report.html --viewer active none expired`
- 結果:
  ```text
  /open/report.html            active       200  表示（オリジン）  [x-cache: Miss from cloudfront]  350 ms
  /open/report.html            none         200  表示（キャッシュ）  [x-cache: Hit from cloudfront]  16 ms
  /open/report.html            expired      200  表示（キャッシュ）  [x-cache: Hit from cloudfront]  12 ms
  ```
- 分かったこと: 契約中の人が 1 回開くと、ページがキャッシュに残り、Cookie のない人にも、契約の切れた人にも表示された。

## 05. 公式のサンプルを、オリジンの ID だけ変えて入れる（失敗 → 解決）

- ねらい: 公式のサンプルが、Lambda の関数 URL を確認先にして動くかを見る。
- 参考にした箇所: <https://github.com/aws-samples/amazon-cloudfront-functions/tree/main/network-call-agent-authz> の `index.js`
- 操作: `AUTHZ_ORIGIN_ID` を `contract-check` に変え（`functions/official-sample.js`）、`/sample/*` に付けて、`Authorization` ヘッダーつきで開いた。
- 結果:
  ```text
  HTTP/2 503
  content-type: application/json
  cache-control: no-store
  x-agent-authz-error: authz returned 403
  x-cache: FunctionGeneratedResponse from cloudfront

  {"error":"authz_unavailable"}
  ```
- 調べたこと: サンプルは、拒否されたときの本文を捨てている。関数を一時的に書き換えて、本文もヘッダーに出した。
  ```text
  x-agent-authz-error: authz returned 403 {"message":"The request signature we calculated does not match the signature you provided. Check your AWS Secret Access Key and signing method. Consult the service documentation for details."}
  ```
- 原因: 本文つきの POST では、CloudFront は `x-amz-content-sha256: UNSIGNED-PAYLOAD` で署名する。Lambda の関数 URL はこれを受け付けないため、署名が一致しない。
  > The exception is a `POST` or `PUT` with a body to a Lambda function URL, which doesn't accept unsigned payloads. For those calls, your function must add an `x-amz-content-sha256` header with the SHA-256 digest of the body.
- 出典: <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/helper-functions-network-calls.html>（「How CloudFront builds the request」）
- 直した内容: `crypto` で本文の SHA-256 を計算し、ヘッダーに足した（`functions/official-sample-signed.js`）。
- 再実行の結果: 確認先まで届き、確認先の答え（契約中ではない）が返った。
  ```text
  HTTP/2 403
  {"error":"forbidden"}
  ```
- こうした方がよい: エラー文は「シークレットキーと署名の方法を確かめてください」だが、確かめるのは認証情報ではなく、本文のハッシュ値。

## 06. Cookie で確認する形に直し、入り口の守りを確かめる（成功）

- 操作: `uv run python view.py /fetch/report.html /kvs/report.html --viewer active active none expired`
- 結果:
  ```text
  /fetch/report.html           active       200  表示（オリジン）  [x-cache: Miss from cloudfront]  768 ms
  /fetch/report.html           active       200  表示（キャッシュ）  [x-cache: Hit from cloudfront]  356 ms
  /fetch/report.html           none         403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  12 ms
  /fetch/report.html           expired      403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  155 ms
  /kvs/report.html             active       200  表示（オリジン）  [x-cache: Miss from cloudfront]  637 ms
  /kvs/report.html             active       200  表示（キャッシュ）  [x-cache: Hit from cloudfront]  16 ms
  /kvs/report.html             none         403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  17 ms
  /kvs/report.html             expired      403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  14 ms
  ```
- 確認先とページを、別の入り口から開いた結果:

  | 開き方 | 結果 |
  | --- | --- |
  | S3 のバケットのドメイン名で直接開く | 403 `AccessDenied` |
  | 関数 URL を署名なしで直接呼ぶ | 403 `{"Message":"Forbidden"}` |
  | CloudFront 経由で `GET /v1/check`（Cookie なし） | 403（契約切れの案内） |
  | CloudFront 経由で `GET /v1/check`（契約中） | 403（S3 の `AccessDenied`。確認先には届かない） |
  | CloudFront 経由で `POST /v1/check` | 403（`This distribution is not configured to allow the HTTP request method`） |

- 確認用のオリジンを、どのパスにも割り当てていないため、閲覧者の要求は確認先に届かない。
- パスの書き方を変えて、確認を通らずに開けないかも見た。`/%66etch/report.html`、`//fetch/report.html`、`/open/../fetch/report.html`、`/open/%2e%2e/fetch/report.html`、`/open/..%2ffetch/report.html` は、Cookie がないか契約が切れていれば、どれも 403 だった。`/%6Bvs/report.html` は、`/kvs/*` と同じ KeyValueStore の確認になった。

## 07. キャッシュから返っている状態で契約を切る（成功。確かめたいこと 1）

- 操作: キャッシュから表示されることを確かめ、`uv run python contract.py expired` で DynamoDB の契約を切って、次に開いた。
- 結果:
  ```text
  /fetch/report.html           active       200  表示（キャッシュ）  [x-cache: Hit from cloudfront]  134 ms
  dynamodb: active の契約を expired にしました
  /fetch/report.html           active       403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  355 ms
  /fetch/report.html           active       403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  159 ms
  ```
- ブラウザ（Chrome）で、開いたまま契約を切った結果（`check_browser.py`）:
  ```text
  契約中に開く: 200 「月次レポート（契約者限定）」 [x-cache: Miss from cloudfront] [cache-control: no-store]
  もう一度開く: 200 「月次レポート（契約者限定）」 [x-cache: Hit from cloudfront] [cache-control: no-store]
  --- 契約を切った ---
  再読み込み: 403 「ご契約を確認できませんでした」 [x-cache: FunctionGeneratedResponse from cloudfront] [cache-control: no-store]
  別のタブで開く: 403 「ご契約を確認できませんでした」 [x-cache: FunctionGeneratedResponse from cloudfront] [cache-control: no-store]
  「戻る」で開く: 403 「ご契約を確認できませんでした」 [x-cache: FunctionGeneratedResponse from cloudfront] [cache-control: no-store]
  ```
- 確かめていないこと: Playwright は、ブラウザの「戻る／進む」用の一時保存（bfcache）を無効にして起動する。有効なブラウザで「戻る」を押した場合の表示は、確かめていない。

## 08. 確認先が止まる、遅くなる、拒否する（成功。確かめたいこと 2）

- 操作: 契約中の閲覧者で、確認先に 3 つの失敗を起こした。(a) と (b) は `-var allow_faults=true`、(c) は `-var allow_cloudfront_invoke=false` で適用した。失敗への対応がない関数（`functions/no-catch.js`、`/no-catch/*`）と、ある関数（`functions/fetch-check.js`、`/fetch/*`）を比べた。
- 結果（契約中の閲覧者）:

  | 確認先の失敗 | 対応なし | 対応あり |
  | --- | --- | --- |
  | (a) エラーを返す（502） | 503。CloudFront のエラー画面 | 503。「ただいま契約を確認できません」 |
  | (b) 2 秒かかる | 約 1 秒後に 503。CloudFront のエラー画面 | 約 1 秒後に 503。「ただいま契約を確認できません」 |
  | (c) 呼び出しを拒否する（403） | **403。「ご契約を確認できませんでした」** | 503。「ただいま契約を確認できません」 |

  ```text
  /no-catch/report.html        fault-error  503  CloudFront のエラー画面  [x-cache: FunctionExecutionError from cloudfront]  767 ms
  /no-catch/report.html        fault-slow   503  CloudFront のエラー画面  [x-cache: FunctionExecutionError from cloudfront]  1020 ms
  /no-catch/report.html        active       403  契約切れの案内  [x-cache: FunctionGeneratedResponse from cloudfront]  370 ms
  /fetch/report.html           fault-error  503  確認できない案内  [x-cache: FunctionGeneratedResponse from cloudfront]  595 ms
  /fetch/report.html           fault-slow   503  確認できない案内  [x-cache: FunctionGeneratedResponse from cloudfront]  1014 ms
  /fetch/report.html           active       503  確認できない案内  [x-cache: FunctionGeneratedResponse from cloudfront]  193 ms
  ```
- 分かったこと:
  - どの場合も、レポートは表示されなかった。
  - (c) の対応なしでは、契約中の人に、契約切れの案内が返った。`cf.fetch()` は 403 の応答を例外にしない。本文の `{"Message":"Forbidden"}` に `allowed` がないため、「契約中ではない」と同じ扱いになった。`try`／`catch` だけでは防げず、`response.ok` と、`allowed` が真偽値かどうかの確認が要る。
  - 対応ありの関数のログ（us-east-1）には、理由が残った。
    ```text
    contract check failed: Error: contract check returned 502
    contract check failed: TimeoutError: "cloudfront.fetch": Request timed out
    contract check failed: Error: contract check returned 403
    ```
  - 対応なしの関数は `console.log()` を含まないため、ロググループが作られず、失敗の理由を後から調べられなかった。
- 直した内容: 確認できない場合の案内に、最初は「ご契約が切れたわけではありません」と書いていた。確認できていない以上、言い切れないので、「ご契約の状態を確認する処理で、問題が起きています」に変えた。

## 09. 契約中なのに、2 回続けて止まった（失敗 → 解決）

- きっかけ: `-var allow_faults=true` を適用した直後に、契約中の閲覧者が 2 回続けて止まった。
  ```text
  /fetch/report.html           active       503  確認できない案内  [x-cache: FunctionGeneratedResponse from cloudfront]  1028 ms
  /fetch/report.html           active       503  確認できない案内  [x-cache: FunctionGeneratedResponse from cloudfront]  1017 ms
  ```
- 原因の見立て: Lambda の設定を変えると、次の呼び出しは新しい実行環境の起動（コールドスタート）になる。起動、実行、日本とオレゴンの往復を合わせて、1 秒を超えた。
- 操作: 環境変数を 1 つ書き換えるたびに、新しい実行環境になることを使い、毎回初回の起動にして 10 回ずつ測った（`measure_coldstart.py`）。
- 結果（契約中の人に表示された回数）:

  | 順 | 構成 | 表示された回数 | 表示までの時間（中央値／最大） | Lambda の起動（中央値） | Lambda の実行（中央値） |
  | --- | --- | --- | --- | --- | --- |
  | 1 | boto3、128 MB | 2/10 | 1,025 ms／1,157 ms | 466 ms | 288 ms |
  | 2 | boto3、1,024 MB | 3/10 | 1,024 ms／1,111 ms | 922 ms | 40 ms |
  | 3 | 標準ライブラリだけ、128 MB | 10/10 | 621 ms／887 ms | 135 ms | 115 ms |
  | 4 | 標準ライブラリだけ、512 MB | 10/10 | 433 ms／606 ms | 126 ms | 32 ms |
  | 5 | 4 に加え、起動中に DynamoDB へ接続しておく | 10/10 | 524 ms／804 ms | 169 ms | 17 ms |

- 分かったこと:
  - 効いたもの: boto3 を使わず、標準ライブラリだけで DynamoDB を読むこと（`infra/lambda/dynamo.py`）。起動の時間が短くなり、10 回とも間に合った。
  - 足りなかったもの: メモリだけを増やすこと。実行は 288 ミリ秒から 40 ミリ秒に縮んだが、boto3 を読み込む起動の時間は短くならなかった。起動の時間は回によるばらつきが大きい（1 の最大は 1,242 ミリ秒）。
  - 効かなかったもの: 起動中に接続しておくこと。実行が短くなった分、起動が長くなった。
  - 1 回目が時間切れでも、Lambda の側の起動は続く。10 回のうち多くは、次に開くと表示された。起動が終わる前に開き直すと、2 回目も止まることがあった。
- 4 の構成の測り直し: コードを確定したあとにもう一度 10 回測り、10 回とも表示された（中央値 510 ms、最大 844 ms）。1 回目と合わせて 20 回中 20 回。
- 直した内容: 4 の構成にした。署名（SigV4）は自分で書くことになるため、botocore の計算結果と一致することを試験で確かめている（`tests/test_dynamo_client.py`）。

## 10. 3 つの方式の表示時間を測る（成功。確かめたいこと 3）

- 操作: 1 本の接続を使い回し、3 つの方式を 1 回ずつ交互に、100 回ずつ開いた（`uv run python measure_latency.py`）。
- 結果:
  ```text
  方式           回数  中央値    95 パーセンタイル  最小     最大     確認なしとの差（中央値）
  確認なし            100    13.1 ms    20.1 ms    11.1 ms    42.8 ms  +0.0 ms
  KeyValueStore   100    13.6 ms    20.0 ms    11.7 ms    27.6 ms  +0.5 ms
  cf.fetch()      100   137.2 ms   354.5 ms   126.3 ms   433.9 ms  +124.1 ms
  応答したエッジ: {'NRT20-P4': 300}
  集計から外した回: なし
  ```
- 分かったこと: 起動済みの Lambda の実行時間は、中央値で約 4 ミリ秒だった。`cf.fetch()` で増えた約 120 ミリ秒のほとんどは、東京のエッジとオレゴンの往復にあたる。
- 測り直し: コードを確定したあとに、もう一度測った。中央値の差は同じだった。
  ```text
  方式              回数      中央値   95 パーセンタイル        最小        最大  中央値の差
  確認なし           100     13.7 ms             25.9 ms     11.6 ms    255.9 ms     +0.0 ms
  KeyValueStore      100     14.6 ms             25.9 ms     12.1 ms     38.5 ms     +0.9 ms
  cf.fetch()         100    137.8 ms            342.3 ms    127.3 ms    468.3 ms   +124.2 ms
  応答したエッジ: {'NRT20-P4': 300}
  集計から外した回: なし
  ```
- 確かめていないこと: `cf.fetch()` の 95 パーセンタイルが中央値の約 2.5 倍になる理由。エッジからオレゴンへの接続を作り直した回の可能性があるが、エッジの側の接続の記録は見られない。

## 11. 契約を切ってから止まるまでの時間を測る（測り方を 1 回直した。確かめたいこと 1 と 3）

- ねらい: DynamoDB の契約を切った場合（`cf.fetch()`）と、KeyValueStore の値を書き換えた場合で、表示が止まるまでの時間を比べる。書き込みの応答を受け取った時点を 0 とした。
- 1 回目の測り方: 1 人が止まったら、契約中に戻さずに、すぐ次の人の契約を切る。これを 10 回繰り返した。
- 結果: `cf.fetch()` は 10 回とも、次の 1 回目の表示で止まった。KeyValueStore は 10 回とも 29.1〜29.9 秒だった。
- 考えたこと: 10 回の値がそろいすぎている。反映に周期があり、「止まった直後に切る」という測り方が、その周期に合っている可能性がある。
- 確かめたこと: 止まってから次を切るまでの間隔を変えた。

  | 止まってから次を切るまで | 切ってから止まるまで |
  | --- | --- |
  | 0 秒 | 29.1〜29.9 秒（10 回） |
  | 7 秒 | 52.2 秒 |
  | 13 秒 | 46.2 秒 |
  | 19 秒 | 40.3 秒 |
  | 25 秒 | 34.1 秒 |

  間隔と停止までの時間の合計は、どれも約 60 秒（30 秒の倍数）になった。
- 直した内容: 10 人の契約を 3 秒ずつずらして切る形に、`measure_revoke.py` を書き直した。
- 結果（2 回測った）:

  | 方式 | 最小 | 中央値 | 最大 |
  | --- | --- | --- | --- |
  | `cf.fetch()` | 0.0 秒 | 0.0 秒 | 0.0 秒 |
  | KeyValueStore（1 回目） | 31.9 秒 | 45.3 秒 | 58.4 秒 |
  | KeyValueStore（2 回目） | 32.1 秒 | 45.6 秒 | 58.5 秒 |

  契約を切った時刻が 27 秒違う 10 人が、測定の開始から約 59 秒の時点で、ほぼ同時に止まった。
- 分かったこと:
  - 今回の環境では、KeyValueStore の変更が、約 30 秒の区切りでまとめて反映された。切ってから止まるまでは、約 30〜60 秒になる。
  - 公式のブログは、数秒と説明している。
    > changes are propagated to all CloudFront edge locations in a few seconds
  - 出典: <https://aws.amazon.com/blogs/aws/introducing-amazon-cloudfront-keyvaluestore-a-low-latency-datastore-for-cloudfront-functions/>
- 確かめていないこと: ほかのエッジロケーションでの時間と、30 秒ごとになる仕組み。

## 12. リソースを削除する（成功）

- 操作: `terraform -chdir=infra plan` で、コードと動いている構成に差がないことを確かめた。`terraform -chdir=infra state list` と `terraform -chdir=infra plan -destroy` で対象が 28 個であることを見てから、`terraform -chdir=infra destroy` を実行した。
- 結果: `Destroy complete! Resources: 28 destroyed.`（ディストリビューションの削除に約 3 分）
- Terraform の管理の外にあるもの: us-east-1 に、CloudFront Functions が作ったロググループが 2 つ残っていた。名前を確かめて、1 つずつ削除した。
  - `/aws/cloudfront/function/handson006-fetch`
  - `/aws/cloudfront/function/handson006-sample`（05 で本文をヘッダーに出すために関数を書き換えたときのもの。`functions/official-sample.js` はログを出さない）
- 削除のあとの確認: ディストリビューション、関数、KeyValueStore、OAC、独自のキャッシュポリシーとレスポンスヘッダーポリシー、S3 のバケット、Lambda の関数、DynamoDB のテーブル、IAM ロール、us-west-2 と us-east-1 のロググループの一覧を取り、`handson006` を含む名前が残っていないことを確かめた。
