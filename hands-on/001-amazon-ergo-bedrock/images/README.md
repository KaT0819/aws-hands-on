# images

記事（`../article.md`）から参照するスクリーンショットを置きます。

- アカウント ID、メールアドレス、ユーザー名が写る箇所は、伏せてから保存します。伏せる前の画像をこのディレクトリに置きません。
- 2026-12-16 の時点で、画像は 1 枚も取得していません。認証が通っておらず、コンソールと実行結果の画面を表示できないためです。

## 必要な画面

| ファイル名 | 画面 | 伏せる箇所 |
| --- | --- | --- |
| `01-console-model-catalog.png` | Amazon Bedrock のコンソール（`us-east-1`）のモデルカタログで、Amazon Ergo-1.0 を表示した画面 | 右上のアカウントの表示（アカウント ID、ユーザー名） |
| `02-terminal-invoke-minimal.png` | 端末で `python invoke_minimal.py "..."` を実行し、出力と `stopReason`、トークン数、`latencyMs` が表示された画面 | プロンプトのユーザー名とホスト名 |
| `03-terminal-compare.png` | 端末で `python compare.py --models qwen.qwen3-coder-next,deepseek.v3.2 --runs 2` を実行し、各行の成否と応答時間が表示された画面 | プロンプトのユーザー名とホスト名 |

コンソールのプレイグラウンドで Ergo を試した画面を記事に足す場合は、`04-console-playground.png` とします。
