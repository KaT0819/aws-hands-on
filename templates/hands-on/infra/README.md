# infra

このハンズオンで作る AWS のリソースを、Terraform のコードで定義します。リソースを作らないハンズオンでは、このディレクトリを削除します。

- リージョンとプロファイルは、変数か環境変数（`AWS_REGION`、`AWS_PROFILE`）で受け取ります。アカウント ID をコードに書きません。
- 状態ファイル（`*.tfstate`）と変数ファイル（`*.tfvars`）はコミットしません（ルートの `.gitignore` の対象）。`.terraform.lock.hcl` はコミットします。
- 暗号化の鍵は、AWS のマネージドの鍵を使います。
- 費用が継続して発生するリソース（NAT ゲートウェイ、RDS など）を使う場合は、README の「費用」に見込みを書きます。
- コードにはコメントを多めに書きます。リソースごとに、何を作るかと理由を 1 行で書きます。

```bash
export AWS_PROFILE=hands-on
export AWS_REGION=us-west-2
terraform init
terraform plan
terraform apply
# 片付け
terraform destroy
```
