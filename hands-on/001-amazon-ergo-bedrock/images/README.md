# images

記事（`../article.md`）から参照する画像を置きます。

- アカウント ID、メールアドレス、ユーザー名が写る箇所は、伏せてから保存します。伏せる前の画像をこのディレクトリに置きません。
- 端末の画像は、画面の撮影ではなく、伏せたあとの実行の出力（テキスト）から生成しています。アカウント ID は `123456789012` に置き換え、ロール名、セッション名、組織の ID、ポリシーの ID は `<ロール名>` などの表記にしています。

## 置いてある画像

| ファイル名 | 内容 | 取得した日 |
| --- | --- | --- |
| `02-terminal-invoke-minimal-denied.png` | `us-west-2` から `invoke_minimal.py` を 2 種類のプロファイルで実行し、SCP の明示的な拒否で失敗した出力（log.md の 14） | 2026-12-16 |
| `03-terminal-compare-two-models.png` | 比較対象の 2 つのモデルだけを `compare.py` で 1 回ずつ実行した出力（log.md の 15） | 2026-12-16 |

## まだ取得していない画面

| ファイル名 | 画面 | 伏せる箇所 |
| --- | --- | --- |
| `01-console-model-catalog.png` | Amazon Bedrock のコンソール（`us-west-2`）のモデルカタログで、Amazon Ergo-1.0 を表示した画面 | 右上のアカウントの表示（アカウント ID、ユーザー名） |
| `04-terminal-invoke-minimal.png` | SCP の変更のあとに `python invoke_minimal.py "..."` を実行し、出力と `stopReason`、トークン数、`latencyMs` が表示された画面 | プロンプトのユーザー名とホスト名 |
| `05-terminal-compare.png` | SCP の変更のあとに `python compare.py --models deepseek.v3.2,minimax.minimax-m2.5 --runs 2` を実行し、各行の成否と応答時間が表示された画面 | プロンプトのユーザー名とホスト名 |

コンソールの画面は、ブラウザでの操作が必要なため、利用者が取得します。
