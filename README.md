# aws-hands-on

AWS の新しいサービスと機能を、実際に動かして確かめるためのリポジトリです。ハンズオンごとに、実行できるコード、手順、試行の記録を 1 つのディレクトリにまとめます。

## ハンズオンの一覧

| 番号 | 題名 | 対象 | 状態 |
| --- | --- | --- | --- |
| 001 | [Amazon Ergo を Amazon Bedrock で呼び、近い価格帯のモデルと比べる](hands-on/001-amazon-ergo-bedrock/) | Amazon Bedrock、Amazon Ergo-1.0 | Ergo の実行結果は未掲載。比較対象は確認済み |
| 002 | [Strands Box でエージェントをサンドボックスの中で動かす](hands-on/002-strands-box-agentcore/) | Amazon Bedrock AgentCore、Strands Box（プレビュー） | 確認済み（ローカル実行での拒否、許可後の成功、デプロイ先の成功と拒否、拒否のログ）。リソースは削除済み |
| 003 | [IAM のエージェント ID で、同じ IAM ロールのエージェントを見分ける](hands-on/003-iam-agent-identity/) | AWS IAM（Agent and workload identity、プレビュー）、Amazon Bedrock AgentCore Runtime | 確認済み（同じロールの 2 つの Runtime の許可と拒否、ID なしの認証情報の拒否、CloudTrail の記録）。リソースは削除済み |
| 004 | [AgentCore の時系列ポリシーで、操作の履歴に基づいて許可と拒否を決める](hands-on/004-agentcore-temporal-policy/) | Amazon Bedrock AgentCore（Gateway、Policy） | 確認済み（承認の前の支払いの拒否、承認のあとの許可、別の請求と 2 回目の支払いの拒否、セッション ID を変えた場合の拒否）。リソースは削除済み |
| 005 | [保険金のエージェントを、AI でテストする（Strands Decider、Gemini Decision 2、Jev）](hands-on/005-decision-models-agent-test/) | Strands Decider、Gemini Decision 2、Jev、Strands Evals SDK、Amazon Bedrock AgentCore（Gateway、Policy） | 確認済み（100 会話での承認前の支払いの拒否、承認のツールの修正の前とあとの比較、うその報告の検出、3 つの判定役と人の正解の比較）。リソースは削除済み |

## 構成

```text
hands-on/
  <3 桁の連番>-<題名>/     ハンズオン 1 本。README.md、log.md、images/、コード、テスト
    infra/                 AWS のリソースを作る場合の Terraform のコード（リソースを作らないハンズオンには置かない）
templates/
  hands-on/                新しいハンズオンの雛形
.github/workflows/test.yml 各ハンズオンの pytest を実行する
```

## 新しいハンズオンの追加方法

1. `hands-on/` の最後の番号に 1 を足し、雛形を複製します。題名は英小文字とハイフンで書きます。

   ```bash
   cp -R templates/hands-on hands-on/002-<題名>
   ```

2. `README.md` の各節（目的、前提、手順、結果、費用、片付け）を埋めます。
3. AWS のリソースを作る場合は、Terraform のコードを `infra/` に置きます。コンソールや CLI での手作業の構築を、手順の基本にしません。
4. コードを置きます。コードにはコメントを多めに書きます。AWS を呼ばない処理（集計、費用の計算など）は関数に分け、テストを書きます。`requirements-dev.txt` を置くと、GitHub Actions がそのディレクトリで pytest を実行します。
5. 試行を `log.md` に時系列で残します。失敗した試行も、エラー文の原文、原因、参照した公式ドキュメント、直した内容とともに書きます。
6. 実測値は実行のあとに `README.md` に入れ、実行の前は `【実行後に記入】` の印を残します。スクリーンショットは `images/` に置きます。
7. このファイルの「ハンズオンの一覧」に 1 行を足します。

## 共通の決まり

- リージョンは、オレゴン（`us-west-2`）を基本にします。オレゴンで使えないサービス、機能、モデルだけ、バージニア北部（`us-east-1`）を使い、その理由を README に書きます。
- インフラの構築は、Terraform で行います。コードは各ハンズオンの `infra/` に置きます。状態ファイル（`*.tfstate`）と変数ファイル（`*.tfvars`）はコミットしません。`.terraform.lock.hcl` はコミットします。
- コードにはコメントを多めに書きます。処理の各行、または数行ごとに、何をしているかと理由を 1 行で書き、コメントだけを上から読んで流れを追えるようにします。
- モデル ID、リージョン、AWS のプロファイルは、環境変数か引数で受け取ります。コマンドの例では、プロファイル名を `hands-on` にそろえます。
- アカウント ID、アクセスキー、シークレット、メールアドレスを、コード、文書、コミットに書きません。実行結果を載せるときは、アカウント ID を `123456789012` に置き換えます。置き換えたことは、文書に書きません。
- `.env`、Terraform の状態ファイルと変数ファイル、実行結果の生データ（`results/raw/`）をコミットしません。
- スクリーンショットは、アカウント ID、メールアドレス、ユーザー名が写る箇所を伏せてから保存します。伏せる前の画像をリポジトリに入れません。伏せたことは、文書に書きません。
- Python などの言語とツールは、その時点の最新の安定版を使い、使った版をハンズオンの README に書きます。
- AWS を呼ぶコードのテストは、テストから認証情報を読めないようにします（001 の `tests/conftest.py` を参照）。
- 料金と仕様は、AWS の公式ドキュメントで確かめ、出典を書きます。
- 実行日・確認日は、ハンズオンの README の冒頭の 1 か所だけに書きます。
- 作ったリソースは、ハンズオンの最後に削除する手順（`terraform destroy`）を書きます。
- CDK のブートストラップを伴うツール（AgentCore CLI など）を使う場合は、`CDKToolkit` のスタックに KMS の鍵（`AWS::KMS::Key`）が作られていないかを確かめます。作られていれば、`cdk bootstrap --no-bootstrap-customer-key` でブートストラップをやり直して、鍵を外します（002 の README の「片付け」を参照）。

## ライセンス

[MIT](LICENSE)
