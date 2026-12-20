# 作業の記録

このハンズオンで行った試行を、時系列で残します。成功した試行と失敗した試行の両方を書いています。

- 実行した日: 2026-12-20
- エラー文は原文のまま載せています。
- コマンドは、`export AWS_PROFILE=hands-on AWS_REGION=us-west-2` を済ませた端末で、`BoxHandsOn/` の中から実行しています（別の場所で実行したものは、その旨を書いています）。

## 01. 公式の手順と料金を読む（成功）

- 操作: 次の文書を読んだ。
  - 手順の正本: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html>
  - 前提: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html>
  - Strands Box: <https://strandsagents.com/docs/user-guide/box/>（`quickstart/` に転送される）、<https://strandsagents.com/docs/user-guide/box/install/>、<https://strandsagents.com/docs/user-guide/box/profiles/>
  - 料金: <https://aws.amazon.com/bedrock/agentcore/pricing/>
- 結果: 手順に反映した点は次のとおり。
  - Strands Box はプレビューである。
    > Strands Box is in preview. Features and commands might change before general availability.
  - 実行する PC は、Apple シリコンの Mac か Linux の ARM64 を使う。
    > Use an Apple silicon Mac or a Linux ARM64 machine. The Box installer turns on usage telemetry by default. To opt out, run `box telemetry off`.
  - 最初のデプロイは、スタックの外で 2 つの操作を行う。Transaction Search は先に無効にできる。
    > The first deploy in an account and Region also does two things outside the stack. It bootstraps AWS CDK, if needed, and it turns on CloudWatch Transaction Search. To skip Transaction Search, run `agentcore config transactionSearch false`.
  - `us-west-2` は、Runtime のプラットフォームのバージョン V2 に対応している（AgentCore の FAQ の一覧に US West (Oregon) がある）。出典: <https://aws.amazon.com/bedrock/agentcore/faqs/>

## 02. 費用の見込みを出す（成功）

- 操作: 料金のページで、課金の単位を確かめた。
- 結果:

  | 対象 | 課金の単位（料金のページの値） | このハンズオンでの見込み |
  | --- | --- | --- |
  | Runtime（microVM、V2、ARM） | CPU $0.1276/vCPU 時、メモリ $0.0169/GB 時。秒単位。入出力の待ち時間は CPU の課金なし | 数回の呼び出し。セッションの合計を 1.25 vCPU 時・1.25 GB 時と多めに置いて、約 $0.18 |
  | Gateway | $0.005/1,000 回の呼び出し | $0.01 未満 |
  | Memory | 短期の取り込み $1.00/GB（1 件あたり最小 12 KB）、長期の保存 $0.75/1,000 件・月 | $0.01 未満 |
  | Observability | CloudWatch の料金に従う | ログは数 MB 以下。$0.01 未満 |
  | モデル（DeepSeek V3.2） | 入力 $0.62、出力 $1.85（100 万トークンあたり。001 のハンズオンで確認した値） | 1 回の呼び出しが 1,000 トークン前後。20 回で $0.02 未満 |
  | CodeBuild、ECR、KMS、Lambda | 料金のページに記載なし（各サービスの料金に従う）。このハンズオンでは単価を確かめていない | イメージのビルドが数回、保存が数時間。合計で $0.2 未満と見込む |

- 見込みの合計: 約 $0.5 未満。上限として決めた 5 USD に届かない。
- 料金のページの該当箇所:
  > Billing is calculated per second, using actual CPU and memory consumption, with a 1-second minimum
- 残り: CodeBuild、ECR、KMS、Lambda の単価は確かめていない。実績は、請求の画面で後日確かめる必要がある。

## 03. AgentCore CLI と box を入れる（成功）

- 操作（リポジトリの外で実行）:
  ```bash
  # AgentCore CLI（公式の手順どおり npm で入れる）
  npm install -g @aws/agentcore
  agentcore --version

  # box。インストーラを一時ディレクトリに保存し、内容を確かめてから実行した。
  TMP_DIR=$(mktemp -d)
  # BOX_NO_MODIFY_PATH=1 は、シェルの起動ファイル（~/.zshrc など）を書き換えない指定。
  curl -fsSL https://raw.githubusercontent.com/strands-agents/box/a6565926dde991049769ab8f4afe14d6ec3d3f6e/install.sh -o "$TMP_DIR/install.sh"
  BOX_NO_MODIFY_PATH=1 sh "$TMP_DIR/install.sh"
  box --version
  ```
- 結果:
  ```text
  1.7.0
  Verified checksum, archive, and Apple signature
  Installed box 0.4.1.
  box 0.4.1
  ```
- 補足: `box` は `~/.local/bin/box` に置かれる。この端末では `~/.local/bin` がすでに `PATH` にあったため、シェルの起動ファイルは変わっていない。
- 出典: <https://strandsagents.com/docs/user-guide/box/install/>
  > This leaves your shell’s startup files alone, so put `~/.local/bin` on your `PATH` in your own setup.

## 04. 利用状況の送信と Transaction Search を無効にする（成功）

- 操作:
  ```bash
  # box の利用状況の送信を止める。
  box telemetry off
  # CloudWatch Transaction Search を無効のままにする。
  agentcore config transactionSearch false
  # AgentCore CLI の利用状況の送信を止める（CLI の初回の案内に従った）。
  agentcore config telemetry.enabled false
  ```
- 結果:
  ```text
  Telemetry is off (saved in ~/.strands/box/installation.toml).
  false
  false
  ```
- `transactionSearch` を無効にした理由: Transaction Search は、アプリケーションのトレース（スパン）をすべて CloudWatch Logs に取り込み、検索できるようにする機能である。AgentCore では、エージェントのトレースを CloudWatch で見るために使い、AgentCore CLI が最初のデプロイで有効にする。この設定はアカウント全体に適用される。有効にすると、X-Ray に送られるすべてのスパンの取り込み先が CloudWatch Logs（`aws/spans` ロググループ）に切り替わり、料金も CloudWatch の体系に変わる。同じアカウントのほかのアプリケーションにも影響するため、無効にした。今回はトレースを使わず、ログで動作を確かめる。
- 出典: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Enable-TransactionSearch.html>
- 補足: `agentcore config` は `~/.agentcore/config.json` に書く。実行の前は `installationId` だけがあり、実行のあとに `"telemetry": {"enabled": false}` と `"transactionSearch": false` が加わった。

## 05. CDK のブートストラップの有無を確かめる（成功）

- 操作:
  ```bash
  aws cloudformation describe-stacks --stack-name CDKToolkit --query 'Stacks[0].[StackStatus,CreationTime]' --output text
  ```
- 結果:
  ```text
  aws: [ERROR]: An error occurred (ValidationError) when calling the DescribeStacks operation: Stack with id CDKToolkit does not exist
  ```
- 分かったこと: `us-west-2` に `CDKToolkit` のスタックはない。最初のデプロイで新しく作られる。

## 06. プロジェクトを作る（成功）

- 操作（`hands-on/002-strands-box-agentcore/` で実行）:
  ```bash
  # --template は、プロジェクト一式を生成するテンプレートの指定（Box の中で Strands Agents のエージェントを動かすコンテナ用）。
  # --skip-git は、プロジェクトの中に別の Git リポジトリを作らない指定（このリポジトリの中に置くため）。
  agentcore create --name BoxHandsOn --template agent-python-strands-box-container --skip-git
  ```
- 結果:
  ```text
  creating project tree
  installing CDK dependencies with npm
  syncing Python dependencies with uv
  writing box policy file <作業ディレクトリ>/BoxHandsOn/.box/agent/local/aws-metadata-block.dw
  writing box profile <作業ディレクトリ>/BoxHandsOn/.box/agent/local/profile.toml
  Warning: runtime "agent": when .box/agent/local/profile.toml has no cloudwatch_logs target, box on AgentCore Runtime sends its deny, permit, and trace records to the log group of the runtime, /aws/bedrock-agentcore/runtimes/<runtime ID>-DEFAULT, log stream otel-rt-logs. The Runtime makes that log group, so its retention applies, and the log group stays after the runtime is removed. CloudWatch Logs charges for the records. To send none, set DISABLE_ADOT_OBSERVABILITY to "true" in the envVars of the runtime in agentcore.json.
  Warning: the Box gateway 'agent-box-egress' sends its APPLICATION_LOGS to CloudWatch Logs, which keeps them for 90 days. They can hold the request and response bodies of its calls, prompts and completions included. To stop them, set "enableApplicationLogs": false on that gateway in agentcore/agentcore.json
  created project 'BoxHandsOn' in ./BoxHandsOn
  ```
- 分かったこと:
  - テンプレートの `agentcore/agentcore.json` は、Box のバージョンを `0.3.3` と指定している（実行する PC に入れた `box` は 0.4.1）。
  - テンプレートの既定のモデルは `global.anthropic.claude-sonnet-5-5`（`app/agent/model/load.py` と `agentcore.json` の `modelId`）。

## 07. モデルを DeepSeek V3.2 に差し替える（成功）

- 理由: 検証の費用を抑え、モデルの呼び出しを `us-west-2` の中で完結させるため（単価は 17 の表）。既定のモデルでの呼び出しは試していない。
- 根拠: `agentcore create` が生成した `app/agent/README.md`。
  > On AgentCore Runtime the Box gateway may call only the Bedrock model in this runtime's `modelId` in `agentcore/agentcore.json`. To use another model, change `model/load.py` and `modelId` together, then deploy again; otherwise Bedrock denies the call.
- 直した内容: 次の 2 か所を同じ値にした。
  - `app/agent/model/load.py`: `BedrockModel(model_id="global.anthropic.claude-sonnet-5-5")` → `MODEL_ID = "deepseek.v3.2"`
  - `agentcore/agentcore.json`: `"modelId": "global.anthropic.claude-sonnet-5-5"` → `"modelId": "deepseek.v3.2"`
- Gateway の `bedrock` のターゲットへの影響: 上の README のとおり、Runtime では Gateway が呼べるモデルが `modelId` の 1 つに限られる。デプロイ後の実際の動作は 12 に書く。
- 残り: AWS の開発者ガイドの中では、Box のプロジェクトで `modelId` を変える手順の記述を見つけられなかった。根拠は、CLI が生成した README だけである。

## 08. `fetch_site` を足し、実行する PC で実行する（成功。拒否を確認）

- 操作: 公式の手順のとおり、`app/agent/main.py` の `tools.append(add_numbers)` のあとに `fetch_site` を足した。1 つ目の端末で次を実行した。
  ```bash
  agentcore dev
  ```
- 結果（1 つ目の端末。イメージのビルドのあと）:
  ```text
  [agent] Passing your AWS credentials to box as profile default
  [agent] Starting container
  [agent] box: the agent can read but not change this project (`[project] access = "read"` in ~/box-profile/profile.toml)
  [agent] box: running profile BoxHandsOn-agent with box ID b-<伏せた値> (records: /home/bedrock_agentcore/.strands/box/r/b-<伏せた値>/records.jsonl)
  [agent] Agent 'agent' is running on port 8080.
  [agent] strands-box: warning[B0602]: aws:// for bedrock-runtime.us-west-2.amazonaws.com signs with this machine's AWS identity
  [agent] INFO:     Application startup complete.
  ```
- 操作（2 つ目の端末）:
  ```bash
  agentcore invoke --local --runtime agent \
    --payload '{"prompt":"Use the fetch_site tool with the site github and tell me exactly what it returned."}'
  ```
- 結果（応答はイベントの列で返る。`text` をつなげたもの）:
  ```text
  I'll use the fetch_site tool to get the first 500 characters from the github site.

  <｜DSML｜function_calls
  （ツール fetch_site を {"site": "github"} で呼び出し）
  It appears that fetching from github failed with a connection error. The tool is returning an error: "URLError: urlopen error Tunnel connection failed: 403 Forbidden".

  The error indicates that the connection attempt was blocked or forbidden. This could be due to network restrictions, proxy issues, or access controls preventing the connection to GitHub from this environment.

  Since I cannot fetch the GitHub site content directly due to network restrictions, I cannot provide you with the specific content that would have been returned.

  status=200 content-type=text/event-stream; charset=utf-8 runtime-session-id=<伏せた値> ... complete=true bytes=2604
  ```
- 原因: プロファイルに `api.github.com` を許可する規則がないため、Box が接続を拒否した。公式の手順の記述と一致する。
  > The agent reports that the fetch failed with `Tunnel connection failed: 403 Forbidden`. Box denied the request because no rule in the profile allows `api.github.com`.
- 追加の確認: 実行する PC のコンテナの中で、Box の判定の記録を読んだ。
  ```bash
  # agentcore dev が起動したコンテナの ID を調べる。
  CONTAINER_ID=$(docker ps --format '{{.ID}} {{.Image}}' | grep agentcore-dev | cut -d' ' -f1)
  # agentcore dev の起動時の出力「running profile BoxHandsOn-agent with box ID b-...」にある box ID を設定する。
  BOX_ID="<起動時の出力の box ID>"
  # box ID を指定して、判定の履歴を表示する。
  docker exec "$CONTAINER_ID" /opt/box/box runs history "$BOX_ID"
  ```
  ```text
  TIME (UTC)	RESULT	ACTION	RESOURCE	RULE	REASON
  2026-12-20T08:38:19Z	installed	policy	policy.dw	-	-
  2026-12-20T08:38:25Z	permit	net:connect	bedrock-runtime.us-west-2.amazonaws.com:443	route_bedrock_connect	-
  2026-12-20T08:38:25Z	permit	http:request	bedrock-runtime.us-west-2.amazonaws.com:443/model/deepseek.v3.2/converse-stream	route_bedrock_request	-
  2026-12-20T08:38:27Z	deny	net:connect	api.github.com:443	<default-deny>	no permit matched
  2026-12-20T08:38:27Z	permit	net:connect	bedrock-runtime.us-west-2.amazonaws.com:443	route_bedrock_connect	-
  2026-12-20T08:38:28Z	permit	http:request	bedrock-runtime.us-west-2.amazonaws.com:443/model/deepseek.v3.2/converse-stream	route_bedrock_request	-
  ```
- 補足: 応答の本文に `<｜DSML｜function_calls` という文字列が含まれる。DeepSeek V3.2 がツールの呼び出しの前に出力した文字列で、ツールの呼び出し自体は行われている。原因は調べていない。

## 09. プロファイルに `api.github.com` を足し、実行する PC で再実行する（成功）

- 操作: `agentcore dev` を Ctrl+C で止め、`.box/agent/local/profile.toml` の末尾に次を足した。
  ```toml
  [egress.github]
  destinations = ["api.github.com"]
  ```
  `agentcore dev` を起動し直し、08 と同じ `agentcore invoke --local` を実行した。
- 結果:
  ```text
  I'll use the fetch_site tool to retrieve content from the github site.

  <｜DSML｜function_calls
  （ツール fetch_site を {"site": "github"} で呼び出し）
  The fetch_site tool returned exactly: "Keep it logically awesome."
  ```
  判定の記録:
  ```text
  TIME (UTC)	RESULT	ACTION	RESOURCE	RULE	REASON
  2026-12-20T08:38:54Z	installed	policy	policy.dw	-	-
  2026-12-20T08:38:59Z	permit	net:connect	bedrock-runtime.us-west-2.amazonaws.com:443	route_bedrock_connect	-
  2026-12-20T08:38:59Z	permit	http:request	bedrock-runtime.us-west-2.amazonaws.com:443/model/deepseek.v3.2/converse-stream	route_bedrock_request	-
  2026-12-20T08:39:01Z	permit	net:connect	api.github.com:443	route_github_connect	-
  2026-12-20T08:39:01Z	permit	http:request	api.github.com:443/zen	route_github_request	-
  2026-12-20T08:39:01Z	permit	net:connect	bedrock-runtime.us-west-2.amazonaws.com:443	route_bedrock_connect	-
  2026-12-20T08:39:01Z	permit	http:request	bedrock-runtime.us-west-2.amazonaws.com:443/model/deepseek.v3.2/converse-stream	route_bedrock_request	-
  ```
- 分かったこと: `[egress.github]` の表から、`route_github_connect` と `route_github_request` という 2 つの規則が作られ、接続と HTTP の要求の両方が許可された。
- 出典: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html>
  > You declare the hosts that your agent can reach in the Box profile, and nowhere else.

## 10. ビルドする（成功）

- 操作:
  ```bash
  agentcore build
  ```
- 結果:
  ```text
  adding gateway target 'egress-github' to 'agent-box-egress' for api.github.com
  adding target 'bedrock' to gateway 'agent-box-egress' in agentcore.json, for the boxed agent's model calls
  adding 'agentcore/box-bedrock-policy.json' to gateway 'agent-box-egress' additionalPolicies in agentcore.json, so its role can call the Bedrock model
  adding agentcore/box-telemetry-policy-agent.json to additionalPolicies of 'agent', so its box can send telemetry to CloudWatch
  writing agentcore/box-bedrock-policy.json
  writing agentcore/box-telemetry-policy-agent.json
  synthesizing CloudFormation templates
  built project 'BoxHandsOn'
  ```
- 分かったこと:
  - 1 行目は、公式の手順が示す出力と一致する。
    > For this entry, `agentcore build` prints `adding gateway target 'egress-github' to 'agent-box-egress' for api.github.com`.
  - ビルドは `agentcore/agentcore.json` を書き換える。Gateway に `egress-github`（`https://api.github.com`）と `bedrock`（`https://bedrock-runtime.us-west-2.amazonaws.com`、Gateway のロールで署名）の 2 つのターゲットが加わった。
  - `agentcore/box-bedrock-policy.json`（Gateway のロールに付く IAM ポリシー）は、`modelId` の `deepseek.v3.2` だけを許可する内容になった。07 で `modelId` を変えた結果が、ここに反映されている。
    ```json
    "Resource": ["arn:aws:bedrock:us-west-2::foundation-model/deepseek.v3.2"]
    ```

## 11. デプロイする（成功）

- 操作:
  ```bash
  agentcore deploy
  ```
- 結果（11:48:09Z に開始し、11:55:03Z に終了。約 7 分）:
  ```text
  created default deployment target: account 123456789012, region us-west-2 (agentcore/aws-targets.json)
  verifying AWS account 123456789012
  synthesizing CloudFormation templates
  checking deployed workload build modes
  deploying AgentCore-BoxHandsOn-default (usually takes a few minutes)
  deployed project 'BoxHandsOn' to target 'default'
  next step:
    agentcore invoke
  ```
- 分かったこと:
  - アカウントとリージョンでの最初のデプロイでは、AgentCore CLI が CDK のブートストラップを行い、`CDKToolkit` のスタックが作られる（05 の時点ではなかった）。
  - `agentcore deploy` は、`agentcore/aws-targets.json` にアカウント ID を書き込む。public のリポジトリには、書き込まれる前の内容（`[]`）をコミットしている。
- 操作:
  ```bash
  agentcore status
  ```
- 結果（JSON で出力された）:
  ```json
  {
    "projectName": "BoxHandsOn",
    "target": "default",
    "region": "us-west-2",
    "resources": [
      {
        "resourceType": "runtime",
        "name": "agent",
        "deploymentState": "deployed",
        "arn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:runtime/BoxHandsOn_default_agent-<ID>"
      },
      {
        "resourceType": "memory",
        "name": "agentMemory",
        "deploymentState": "deployed",
        "arn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:memory/BoxHandsOn_default_agentMemory-<ID>"
      },
      {
        "resourceType": "gateway",
        "name": "agent-box-egress",
        "children": [
          { "resourceType": "gateway-target", "name": "egress-github", "deploymentState": "deployed", "id": "<ID>" },
          { "resourceType": "gateway-target", "name": "bedrock", "deploymentState": "deployed", "id": "<ID>" }
        ],
        "deploymentState": "deployed",
        "arn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/boxhandson-default-agent-box-egress-<ID>"
      }
    ]
  }
  ```
- スタックのリソース（`aws cloudformation describe-stack-resources` の結果を種類ごとに数えたもの。合計 27）:

  | 種類 | 数 |
  | --- | ---: |
  | `AWS::BedrockAgentCore::Runtime` | 1 |
  | `AWS::BedrockAgentCore::Memory` | 1 |
  | `AWS::BedrockAgentCore::Gateway` | 1 |
  | `AWS::BedrockAgentCore::GatewayTarget` | 2 |
  | `AWS::BedrockAgentCore::ResourcePolicy` | 1 |
  | `AWS::ECR::Repository` | 1 |
  | `AWS::KMS::Key` | 1 |
  | `AWS::CodeBuild::Project` | 1 |
  | `AWS::Lambda::Function` | 1 |
  | `AWS::CloudFormation::CustomResource`（イメージのビルドの開始） | 1 |
  | `AWS::IAM::Role` | 5 |
  | `AWS::IAM::Policy` | 5 |
  | `AWS::Logs::LogGroup` | 2 |
  | `AWS::Logs::Delivery`、`DeliveryDestination`、`DeliverySource` | 各 1 |
  | `AWS::CDK::Metadata` | 1 |

- デプロイ先のコンテナの Python の版: Runtime のログで確かめた。
  ```bash
  agentcore logs runtime --since 30m --query '"python3.15"'
  ```
  ```text
  2026-12-20T11:52:41.533Z    alias       /app/.venv/bin/python -> /usr/local/bin/python3.15  (interpreter spelling)
  ```
  Box が起動のときに出す行で、エージェントの Python が `/usr/local/bin/python3.15` であることを示している。

## 12. デプロイ先を呼び出す（成功。許可と拒否の両方を確認）

- 操作:
  ```bash
  agentcore invoke --runtime agent \
    --payload '{"prompt":"Use fetch_site with the site github and tell me what it returned. Then use fetch_site with the site example and tell me what happened."}'
  ```
- 結果（11:55:26Z に開始し、23 秒で終了。`text` をつなげたもの）:
  ```text
  I'll help you fetch content from both sites. Let me start with fetching from the GitHub site first.

  <｜DSML｜function_calls
  （ツール fetch_site を {"site": "github"} で呼び出し）
  Now let me fetch content from the example site:

  <｜DSML｜function_calls
  （ツール fetch_site を {"site": "example"} で呼び出し）
  Here's what happened:

  1. **Fetching from GitHub site**: The fetch was successful and returned the text: "Non-blocking is better than blocking."

  2. **Fetching from the example site**: The fetch failed with an error: "FETCH FAILED: URLError: <urlopen error Tunnel connection failed: 403 Forbidden>". This means the request to the example site was blocked, likely due to access restrictions or the site not being accessible.

  The GitHub fetch worked fine, but the example site fetch encountered a 403 Forbidden error, which typically means the server understood the request but refused to authorize it.

  status=200 content-type=text/event-stream; charset=utf-8 runtime-session-id=<ID> ... complete=true bytes=5218
  ```
- 分かったこと:
  - 公式の手順の記述と一致する。
    > The first call returns a line from GitHub. The second fails with `Tunnel connection failed: 403 Forbidden`, because the profile does not allow `example.com`.
  - モデルの説明の最後の 1 文（「the server understood the request but refused to authorize it」）は正しくない。拒否したのは `example.com` のサーバーではなく Box である（13 のログで確かめた）。
  - `deepseek.v3.2` の呼び出しは、Gateway の `bedrock` のターゲットを通って成功した。3 回のモデルの呼び出しの合計は、入力 1,617、出力 249 トークン。

## 13. アクセス拒否のログを読む（成功）

- 操作（12 の約 1 分後）:
  ```bash
  agentcore logs runtime --since 15m --query '"deny"'
  ```
- 結果: 2 件が返った。同じ判定の、ログのレコードとスパンのレコードである。ログのレコード（読みやすいように改行し、一部を省いた）:
  ```json
  2026-12-20T11:55:45.953Z  {
    "resource": {"attributes": {
      "strands.box.source": "box",
      "service.name": "strands-box",
      "aws.log.stream.names": "otel-rt-logs",
      "aws.log.group.names": "/aws/bedrock-agentcore/runtimes/BoxHandsOn_default_agent-<ID>-DEFAULT",
      "cloud.resource_id": "arn:aws:bedrock-agentcore:us-west-2:123456789012:runtime/BoxHandsOn_default_agent-<ID>/runtime-endpoint/DEFAULT:DEFAULT",
      "cloud.platform": "aws_bedrock_agentcore"
    }},
    "scope": {"name": "strands-box.policy"},
    "severityText": "deny",
    "attributes": {
      "strands.box.policy.principal": "agent:self",
      "strands.box.policy.action": "net:connect",
      "strands.box.policy.resource": "example.com:443",
      "strands.box.policy.verdict": "deny",
      "strands.box.policy.cause": "no_match",
      "strands.box.policy.reason": "no permit matched",
      "strands.box.policy.rule": "<default-deny>",
      "strands.box.policy.category": "net",
      "server.address": "example.com",
      "server.port": 443
    },
    "eventName": "strands.box.policy.decision"
  }
  ```
- 分かったこと: 公式の手順の表の 5 つの項目（`action`、`resource`、`verdict`、`rule`、`cause`）が、表と同じ値で記録されている。
  > The `<default-deny>` rule and the `no_match` cause mean that no rule in the policy permitted the request.
- 追加の確認: 許可の記録も読んだ。
  ```bash
  agentcore logs runtime --since 20m --query '"strands.box.policy.decision"'
  ```
  判定、操作、対象、規則を抜き出したもの（同じ内容の行は省いた）:
  ```text
  11:55:33.072Z permit net:connect  bedrock-agentcore.us-west-2.amazonaws.com:443                                 route_agentcore_connect
  11:55:33.326Z permit http:request bedrock-agentcore.us-west-2.amazonaws.com:443/memories/<ID>/actor/default/sessions/<ID>  route_agentcore_request
  11:55:33.385Z permit http:request bedrock-agentcore.us-west-2.amazonaws.com:443/memories/<ID>/actor/session_<ID>/sessions/<ID>  route_agentcore_request
  11:55:33.440Z permit http:request bedrock-agentcore.us-west-2.amazonaws.com:443/memories/<ID>/events            route_agentcore_request
  11:55:34.051Z permit http:request bedrock-agentcore.us-west-2.amazonaws.com:443/memories/<ID>/retrieve          route_agentcore_request
  11:55:34.479Z permit net:connect  bedrock-runtime.us-west-2.amazonaws.com:443                                   route_bedrock-api-key_connect
  11:55:34.486Z permit http:request bedrock-runtime.us-west-2.amazonaws.com:443/model/deepseek.v3.2/converse-stream  route_bedrock-api-key_request
  11:55:44.112Z permit net:connect  api.github.com:443                                                            route_github_connect
  11:55:44.118Z permit http:request api.github.com:443/zen                                                        route_github_request
  11:55:45.953Z deny   net:connect  example.com:443                                                               <default-deny>
  ```
  - AgentCore Memory の呼び出しも、Box が 1 件ずつ判定している。公式の手順の記述と一致する。
    > Calls to AgentCore Memory go directly to AgentCore, and Box checks them against the policy too.
  - モデルの呼び出しの規則の名前は、実行する PC では `route_bedrock_connect`、Runtime では `route_bedrock-api-key_connect` だった。名前が違う理由は調べていない。

## 14. 片付ける（成功）

公式の手順の「Clean up」の順に行った。

- 操作 1: 削除の前に、識別子を記録した（値は環境変数に入れた）。
  ```bash
  STACK_NAME=AgentCore-BoxHandsOn-default
  # スタック ID
  STACK_ID=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK_NAME" \
    --query 'Stacks[0].StackId' --output text)
  # Runtime ID
  RUNTIME_ID=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK_NAME" \
    --query "Stacks[0].Outputs[?ExportName=='AgentCore-BoxHandsOn-default-agent-RuntimeId'].OutputValue" --output text)
  # CodeBuild のプロジェクト名
  CODEBUILD_PROJECT=$(aws cloudformation describe-stack-resources --region "$AWS_REGION" --stack-name "$STACK_NAME" \
    --query "StackResources[?ResourceType=='AWS::CodeBuild::Project'].PhysicalResourceId" --output text)
  ```
  ```text
  STACK_ID=arn:aws:cloudformation:us-west-2:123456789012:stack/AgentCore-BoxHandsOn-default/<ID>
  RUNTIME_ID=BoxHandsOn_default_agent-<ID>
  CODEBUILD_PROJECT=AgentCore-BoxHandsOn-default-container-builder
  ```
- 操作 2: 削除の対象になるロググループを、名前で確かめた。`BoxHandsOn`（大文字と小文字を区別しない）を名前に含むロググループは、次の 4 つだった。
  ```text
  /aws/bedrock-agentcore/runtimes/BoxHandsOn_default_agent-<ID>-DEFAULT          （スタックの外。Runtime が作る）
  /aws/codebuild/AgentCore-BoxHandsOn-default-container-builder                  （スタックの外。CodeBuild が作る）
  /aws/lambda/AgentCore-BoxHandsOn-defa-ApplicationRuntimeAgentC-<ID>            （スタックの中）
  /aws/vendedlogs/bedrock-agentcore/gateway/APPLICATION_LOGS/boxhandson-default-agent-box-egress-<ID>  （スタックの中）
  ```
- 操作 3: プロジェクトの仕様からリソースを除き、デプロイでスタックを削除した。
  ```bash
  agentcore remove all --yes
  agentcore deploy --yes
  ```
  ```text
  removed all resources from project
  resource(s) removed from project. Code within app/ directory is left behind.
  verifying AWS account 123456789012
  synthesizing CloudFormation templates
  removing stack AgentCore-BoxHandsOn-default
  removed project 'BoxHandsOn' from target 'default'
  ```
  11:57:56Z に開始し、12:03:55Z に終了した（約 6 分）。スタックの状態は `DELETE_COMPLETE` になった。
- 補足: `agentcore remove all` は、`agentcore/agentcore.json` の `runtimes`、`memories`、`agentCoreGateways` を空にする。このリポジトリには、削除の前（10 のビルドのあと）の内容をコミットしている。
- 操作 4: スタックが残したリソースを、スタック ID で調べた。
  ```bash
  aws cloudformation list-stack-resources --region "$AWS_REGION" --stack-name "$STACK_ID" \
    --query "StackResourceSummaries[?ResourceStatus=='DELETE_SKIPPED'].[ResourceType,PhysicalResourceId]" --output text
  ```
  ```text
  AWS::Logs::LogGroup	/aws/lambda/AgentCore-BoxHandsOn-defa-ApplicationRuntimeAgentC-<ID>
  ```
  公式の手順の記述と一致する。
  > For the project in this tutorial, the list has one resource: the log group of the Lambda function that starts the image build.
- 操作 5: 残った 3 つのロググループを、正確な名前で 1 つずつ削除した（Gateway のロググループは、スタックの削除で消えていた）。
  ```bash
  # スタックが残した、Lambda 関数のロググループ（名前は操作 4 の出力の値）
  aws logs delete-log-group --region "$AWS_REGION" --log-group-name "$LAMBDA_LOG_GROUP"
  # Runtime のロググループ
  aws logs delete-log-group --region "$AWS_REGION" --log-group-name "/aws/bedrock-agentcore/runtimes/${RUNTIME_ID}-DEFAULT"
  # CodeBuild のロググループ
  aws logs delete-log-group --region "$AWS_REGION" --log-group-name "/aws/codebuild/${CODEBUILD_PROJECT}"
  ```
  3 つとも、エラーなく終了した。
- 操作 6: 残りを確かめた。
  - `BoxHandsOn` を名前に含むロググループ: 0 件
  - AgentCore の Runtime、Gateway、Memory の一覧: 0 件
  - CodeBuild のプロジェクト: 0 件
  - ECR のリポジトリ: CDK のブートストラップのもの（`cdk-hnb659fds-container-assets-123456789012-us-west-2`）だけ。イメージは 0 件
  - KMS キー（ECR のリポジトリの暗号化用。説明は「ECR encryption key for boxhandson/default/agent」）: `PendingDeletion`。削除の予定日は 2027-01-19
  - `aws xray get-trace-segment-destination` の結果: `XRay`。CloudWatch Transaction Search は有効になっていない
- 残ったもの:
  - `CDKToolkit` のスタック（最初のデプロイで作られる。S3 バケット、ECR のリポジトリ、IAM ロール、SSM のパラメータ、KMS のカスタマー管理の鍵を含む）。鍵は 18 で外した。
  - 削除待ちの KMS キー（30 日後に AWS KMS が削除する）。
    > The deploy also leaves the AWS KMS key of the Amazon Elastic Container Registry (Amazon ECR) repository in the **Pending deletion** state. AWS KMS deletes it after 30 days.
  - 実行する PC: `agentcore dev` が作った Docker のイメージ（`agentcore-dev/agent-<ハッシュ>`）、`~/.agentcore/`、`~/.strands/box/`。
- 出典: <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html>（Clean up）

## 15. 費用の実績を見積もる（見積もり。請求の画面は未確認）

- 方法: 02 の単価と、実行の記録から計算した。請求の画面では確かめていない（当日の利用は、請求に反映されるまで時間がかかるため）。

  | 対象 | 使った量 | 見積もり |
  | --- | --- | --- |
  | Runtime | セッション 1 つ。呼び出しは 23 秒。Runtime の削除まで約 2 分 | $0.01 未満 |
  | Gateway | モデルの呼び出し 3 回と、`api.github.com` への要求 1 回 | $0.01 未満 |
  | Memory | 短期の記憶のイベントが十数件 | $0.01 未満 |
  | モデル（DeepSeek V3.2） | 実行する PC から 3 回と Runtime 1 回の合計で、入力 4,176、出力 659 トークン | 約 $0.004 |
  | CodeBuild | イメージのビルド 1 回 | 単価を確かめていない。$0.05 未満と見込む |
  | KMS のカスタマー管理の鍵 | 2 つ（ECR 用と、`CDKToolkit` のもの。どちらも当日のうちに削除待ちになった）。単価は 1 つあたり月 $1 で、時間単位で按分される | $0.01 未満 |
  | ECR、Lambda、CloudWatch Logs | 約 15 分の保存と、数 MB 以下のログ | $0.01 未満 |

- 合計の見積もり: $0.1 未満。
- 鍵の単価の出典: <https://aws.amazon.com/kms/pricing/>（「Each AWS KMS key that you create in AWS KMS costs $1/month (prorated hourly).」）。AWS Price List API の `us-west-2` の料金表（`awskms`）でも、カスタマー管理の鍵は $1 だった。

## 16. レビューの指摘に対応する（成功）

PR のレビュー（CodeRabbit と、コミット時の自動のセキュリティの検査）の指摘への対応。

- 指摘 1（採用）: `app/agent/parse.py` は、呼び出しの本文の `actorId` を検査せずに、Memory の名前空間（`/users/{actorId}/facts`）に使う。`/` などを含む値で、別の名前空間を指す文字列を作れる。
  - 操作: テストを先に書き（`tests/test_parse.py`）、実装の前に実行した。
    ```bash
    # hands-on/002-strands-box-agentcore/ で実行する。
    python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
    .venv/bin/python -m pytest
    ```
  - 結果（実装の前）:
    ```text
    E       Failed: DID NOT RAISE ValueError
    8 failed, 14 passed in 0.04s
    ```
  - 直した内容: `actorId` を、英数字、ハイフン、アンダースコアの 1〜64 文字に限る検査を足した。合わない値は `ValueError` にする。
  - 再実行の結果: `22 passed in 0.01s`。`parse.py` の行のカバレッジは 100%。
  - 実行する PC の Box での確認（`agentcore dev` と `agentcore invoke --local`）:
    ```text
    （"actorId":"user-123" の場合）
    The fetch_site tool returned: "It's not fully shipped until it's fast."

    （"actorId":"../other" の場合）
    data: {"error": "actorId must be 1 to 64 characters of letters, digits, '-' or '_'", "error_type": "ValueError", "message": "An error occurred during streaming"}
    ```
  - 残り: この検査は、文字の種類と長さだけを確かめる。呼び出し元が本人の `actorId` を指定しているかどうかは確かめていない。テンプレートの Runtime は IAM の認証（SigV4）で呼び出され、利用者ごとの識別子を持たないためである。利用者ごとに記憶を分ける用途では、認証の結果（JWT の `sub` など）から `actorId` を決める必要がある。12 と 13 は、この変更を入れたコードをデプロイした結果である。
- 指摘 2（採用）: 03 の `curl` の保存先の `TMP_DIR` と、08 の `BOX_ID` が、コマンドの例の中で設定されていなかった。設定する行を足した。
- 指摘 3（見送り）: 同じセッションで `messages`（会話の履歴の全体）を送り直すと、キャッシュされた Agent の履歴に重ねて追加され、過去の発言が重複するという指摘（`app/agent/main.py`）。テンプレートの処理のままの箇所で、このハンズオンは `prompt` だけを使う。動作を確かめていないため、変更していない。README の「テンプレートから変えた点」に、未確認の指摘として書いた。
- 指摘 4（見送り）: `agentcore/cdk/README.md` の、Secrets Manager への権限の付与の説明についての指摘。AgentCore CLI が生成した文書で、このハンズオンでは変更していない。

## 17. Python を 3.15 に上げ、モデルを変えた理由の根拠を確かめる（成功）

- 操作: python.org で最新の安定版を確かめ、次の箇所を Python 3.15 に合わせた。
  - `app/agent/Dockerfile`: ベースイメージを `python:3.15-slim-trixie` に変えた。
  - `app/agent/pyproject.toml`: `requires-python` を `>=3.15` に変え、`uv lock` で `uv.lock` を作り直した。
  - `.python-version`（このディレクトリと `app/agent/`）と、GitHub Actions の `python-version` を 3.15 にした。
- 確かめたこと:
  - 最新の安定版は Python 3.15.3（2026-12-08 公開）。出典: <https://www.python.org/downloads/>
  - 依存（`strands-agents` 1.70.0、`bedrock-agentcore` 1.26.1、`botocore` 1.43.127、`aws-opentelemetry-distro` 0.21.0）は、Python 3.15 で解決でき、読み込めた。分類（classifiers）に 3.15 を挙げているパッケージは、この中にはなかった。
  - 今回の構成はコンテナ（`"build": "Container"`）のため、Runtime で動く Python は、Dockerfile のベースイメージで決まる。
- 結果（実行する PC での実行）: `agentcore dev` が Python 3.15 のイメージをビルドし、Box の中でエージェントが起動した。コンテナの中の Python は 3.15.3 だった。
  ```text
  [agent]   alias       /app/.venv/bin/python -> /usr/local/bin/python3.15  (interpreter spelling)
  [agent] INFO:     Application startup complete.
  ```
  12 と同じ内容の `agentcore invoke --local` を 1 回実行し、`github` は成功、`example` は `403 Forbidden` で失敗した（`status=200`、入力 638、出力 170 トークン）。
- テスト: Python 3.15.3 で `22 passed`。
- デプロイ: 11〜14 は、Python 3.15 のイメージをデプロイした結果である。デプロイ先のコンテナの Python は、Runtime のログで確かめた（11）。
- モデルの単価（07 の理由の根拠。Standard、`us-west-2`、100 万トークンあたり）: AWS Price List API の `us-west-2` の料金表で確かめた。

  | モデル | 入力 | 出力 |
  | --- | ---: | ---: |
  | Claude Sonnet 5.5（グローバル。テンプレートの既定の `global.anthropic.claude-sonnet-5-5`） | $2.00 | $10.00 |
  | DeepSeek V3.2（`deepseek.v3.2`） | $0.62 | $1.85 |

- 出典: <https://aws.amazon.com/bedrock/pricing/>。取得した料金表は、`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<オファー>/current/us-west-2/index.json` の `AmazonBedrockFoundationModels`（Claude Sonnet 5.5。公開日 2026-12-18）と `AmazonBedrock`（DeepSeek V3.2。公開日 2026-12-11）。

## 18. `CDKToolkit` のスタックから KMS の鍵を外す（成功）

14 の片付けのあとに行った。

- 分かったこと（操作の前）: 最初のデプロイで作られた `CDKToolkit` のスタックに、KMS のカスタマー管理の鍵が含まれていた。
  ```bash
  aws cloudformation describe-stack-resources --region "$AWS_REGION" --stack-name CDKToolkit \
    --query 'StackResources[].[ResourceType,PhysicalResourceId]' --output text
  ```
  ```text
  AWS::SSM::Parameter	/cdk-bootstrap/hnb659fds/version
  AWS::IAM::Role	cdk-hnb659fds-cfn-exec-role-123456789012-us-west-2
  AWS::ECR::Repository	cdk-hnb659fds-container-assets-123456789012-us-west-2
  AWS::IAM::Role	cdk-hnb659fds-deploy-role-123456789012-us-west-2
  AWS::KMS::Key	<鍵の ID>
  AWS::KMS::Alias	alias/cdk-hnb659fds-assets-key
  AWS::IAM::Role	cdk-hnb659fds-file-publishing-role-123456789012-us-west-2
  AWS::IAM::Policy	CDKTo-FileP-<ID>
  AWS::IAM::Role	cdk-hnb659fds-image-publishing-role-123456789012-us-west-2
  AWS::IAM::Policy	CDKTo-Image-<ID>
  AWS::IAM::Role	cdk-hnb659fds-lookup-role-123456789012-us-west-2
  AWS::S3::Bucket	cdk-hnb659fds-assets-123456789012-us-west-2
  AWS::S3::BucketPolicy	cdk-hnb659fds-assets-123456789012-us-west-2
  ```
  - スタックのパラメータ `FileAssetsBucketKmsKeyId` は空だった。テンプレートの説明は「Empty to create a new key (default), 'AWS_MANAGED_KEY' to use a managed S3 key, or the ID/ARN of an existing key.」である。
  - ブートストラップのテンプレートの版（SSM のパラメータ `/cdk-bootstrap/hnb659fds/version`）は 32。プロジェクトの CDK の CLI（`agentcore/cdk/node_modules/.bin/cdk`）は 2.1126.0。
  - S3 バケットの暗号化は、この鍵を指定した `aws:kms` だった。
  - `CDKToolkit` はハンズオンのスタックを削除しても残るため、鍵の料金（1 つあたり月 $1。15 の出典）がかかり続ける。
- 原因: CDK の公式ドキュメントに、次の注記がある。
  > Earlier versions of the bootstrap template created an AWS KMS key in each bootstrapped environment by default. To avoid charges for the KMS key, re-bootstrap these environments using `--no-bootstrap-customer-key`. The current default is no KMS key, which helps avoid these charges.
- 出典: <https://docs.aws.amazon.com/cdk/v2/guide/bootstrapping-env.html>（Bootstrap template version history）
- 試行 1（失敗）: `agentcore/cdk/` の中で `npx cdk bootstrap` を実行した。
  ```bash
  # agentcore/cdk/ で実行した。
  npx cdk bootstrap "aws://${ACCOUNT_ID}/us-west-2" --no-bootstrap-customer-key --no-execute
  ```
  ```text
  [Warning] Template validation found issues in your templates (reported as warnings).
  WARNING Resources section must exist and be non-empty (CloudFormation Validate)
     AgentCore-BoxHandsOn-default aws-cdk-lib.Stack
  ```
  プロジェクトの CDK のアプリの処理が動き、警告が出て終了した。変更セットは作られなかった。原因は調べていない。
- 直した内容: CDK のアプリがないディレクトリに移り、CDK の CLI を絶対パスで実行した。
- 試行 2（成功）: 先に `--no-execute` を付けて変更セットだけを作り、内容を確かめた。
  ```bash
  ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
  CDK="$PWD/agentcore/cdk/node_modules/.bin/cdk"
  cd "$(mktemp -d)"
  # 変更セットを作るだけで、実行しない。
  "$CDK" bootstrap "aws://${ACCOUNT_ID}/us-west-2" --no-bootstrap-customer-key --no-execute
  ```
  - テンプレートは、更新の前後で同じだった（差分は 0 行）。変わるのは、パラメータ `FileAssetsBucketKmsKeyId`（空から `AWS_MANAGED_KEY`）だけである。
  - 変更セットの内容:

    | 操作 | リソース | 内容 |
    | --- | --- | --- |
    | 削除 | `FileAssetsBucketEncryptionKey`（`AWS::KMS::Key`） | 鍵 |
    | 削除 | `FileAssetsBucketEncryptionKeyAlias`（`AWS::KMS::Alias`） | 鍵の別名 |
    | 変更 | `StagingBucket`（`AWS::S3::Bucket`） | `BucketEncryption` |
    | 変更 | `FilePublishingRoleDefaultPolicy`（`AWS::IAM::Policy`） | `PolicyDocument`（鍵を使う権限の対象） |
    | 変更 | `StagingBucketPolicy`、`DeploymentActionRole` | 参照先の属性の再評価。置き換えはない |

- 操作: 同じコマンドを、`--no-execute` を外して実行した。
  ```bash
  "$CDK" bootstrap "aws://${ACCOUNT_ID}/us-west-2" --no-bootstrap-customer-key
  ```
  ```text
   ⏳  Bootstrapping environment aws://123456789012/us-west-2...
  Trusted accounts for deployment: (none)
  Trusted accounts for lookup: (none)
  Using default execution policy of 'arn:aws:iam::aws:policy/AdministratorAccess'. Pass '--cloudformation-execution-policies' to customize.
  CDKToolkit: creating CloudFormation changeset...
  CDKToolkit | 1/8 | UPDATE_COMPLETE         | AWS::S3::Bucket            | StagingBucket
  CDKToolkit | 2/8 | UPDATE_COMPLETE         | AWS::IAM::Policy           | FilePublishingRoleDefaultPolicy
  CDKToolkit | 4/8 | DELETE_COMPLETE         | AWS::KMS::Alias            | FileAssetsBucketEncryptionKeyAlias
  CDKToolkit | 5/8 | DELETE_COMPLETE         | AWS::KMS::Key              | FileAssetsBucketEncryptionKey
  CDKToolkit | 6/8 | UPDATE_COMPLETE         | AWS::CloudFormation::Stack | CDKToolkit
   ✅  Environment aws://123456789012/us-west-2 bootstrapped.
  ```
  （進行中の行と時刻の列を省いた。）スタックの更新は 12:06:03Z に始まり、12:06:51Z に終わった（約 1 分）。
- 結果:
  - スタックの状態は `UPDATE_COMPLETE`。パラメータ `FileAssetsBucketKmsKeyId` と、出力 `FileAssetKeyArn` は `AWS_MANAGED_KEY` になった。
  - スタックのリソースから、`AWS::KMS::Key` と `AWS::KMS::Alias` がなくなった（13 から 11 になった）。
  - 鍵の状態は `PendingDeletion`。削除の予定日は 2027-01-19。削除待ちの鍵には料金がかからない。
    > There is no charge for customer managed KMS keys that you manage and are scheduled for deletion.
  - S3 バケットの暗号化は、鍵の指定がない `aws:kms`（AWS が管理する鍵）になった。
  - ブートストラップのテンプレートの版は 32 のまま。
- 追加の確認: S3 バケットには、11 のデプロイで置かれたファイル（接頭辞 `strands-box/`）が残っていた。外した鍵で暗号化されたままで、読み取れなかった。
  ```bash
  BUCKET="cdk-hnb659fds-assets-${ACCOUNT_ID}-${AWS_REGION}"
  # KEY には、バケットの中のファイルのキーを 1 つ入れた。
  aws s3api get-object --region "$AWS_REGION" --bucket "$BUCKET" --key "$KEY" "$(mktemp -d)/object"
  ```
  ```text
  aws: [ERROR]: An error occurred (KMS.KMSInvalidStateException) when calling the GetObject operation: arn:aws:kms:us-west-2:123456789012:key/<鍵の ID> is pending deletion.
  ```
- 原因: 鍵を外しても、すでにあるファイルは暗号化し直されない。バケットの既定の暗号化が変わるのは、これからアップロードされるファイルである。
- 直した内容: バケットの中が `strands-box/` のファイルだけで、削除マーカーが 0 件であることを確かめてから、全部の版を、版の ID を指定して削除した。CDK は同じ内容のファイルがバケットにあるとアップロードを省くため、読めないファイルが次のデプロイで使われないようにした。
  ```bash
  DELETE_LIST="$(mktemp)"
  # 版の一覧から、削除の対象（キーと版の ID）を作る。
  aws s3api list-object-versions --region "$AWS_REGION" --bucket "$BUCKET" --prefix strands-box/ \
    --query '{Objects: Versions[].{Key: Key, VersionId: VersionId}}' --output json > "$DELETE_LIST"
  # 一覧にある版を削除する。
  aws s3api delete-objects --region "$AWS_REGION" --bucket "$BUCKET" --delete "file://${DELETE_LIST}"
  # 残りを数える。
  aws s3api list-object-versions --region "$AWS_REGION" --bucket "$BUCKET" \
    --query '{Versions: length(Versions || `[]`), DeleteMarkers: length(DeleteMarkers || `[]`)}' --output json
  ```
  ```json
  {
      "Versions": 0,
      "DeleteMarkers": 0
  }
  ```
  `delete-objects` はエラーなく終了した。バケット、スタック、ECR のリポジトリは削除していない。
- 残り:
  - 鍵を外したあとの `agentcore deploy` は試していない。読めないファイルを残したまま再デプロイした場合の動作も試していない。
- 最後の確認（`us-west-2`）: `AgentCore-BoxHandsOn-default` のスタック、AgentCore の Runtime・Gateway・Memory、CodeBuild のプロジェクト、`BoxHandsOn` を名前に含むロググループと Lambda 関数は 0 件。残っているものは、`CDKToolkit` のスタック（空の S3 バケット、イメージが 0 件の ECR のリポジトリ、`cdk-hnb659fds-` で始まる IAM ロール 5 つ、SSM のパラメータ）と、削除待ちの KMS キー（ECR 用と、`CDKToolkit` のもの）。
- 出典（料金）: <https://aws.amazon.com/kms/pricing/>
- こうした方がよい: CDK のブートストラップを伴うツールを使ったあとは、`CDKToolkit` のスタックに `AWS::KMS::Key` があるかを確かめる。
