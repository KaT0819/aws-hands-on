"""Bedrock のモデルと Gateway につながる部品を作る。このファイルと check_lambda.py だけが AWS を呼ぶ。"""

import uuid

from botocore.config import Config
from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from pydantic import BaseModel, Field, model_validator
from strands import Agent
from strands.hooks import AfterToolCallEvent
from strands.models import BedrockModel
from strands.tools.executors import SequentialToolExecutor
from strands.tools.mcp import MCPClient
from strands_evals.simulation import ActorSimulator
from strands_evals.types.simulation import ActorProfile

from agent_test import budget, language, scenarios, toolcalls

AGENT_MODEL = "deepseek.v3.2"
CUSTOMER_MODEL = "minimax.minimax-m2.5"
# 時系列ポリシーの履歴を区切る、セッション ID のヘッダー。
SESSION_HEADER = "x-amzn-bedrock-agentcore-policy-session-id"
# 1 回の返事を書くまでの、モデルの呼び出しの上限（ツールの呼び出しを繰り返し続けることを防ぐ）。
MAX_MODEL_CALLS_PER_REPLY = 8
# 1 会話での、役ごとのモデルの呼び出しの上限（客役の書き直しが続くことを防ぐ）。
MAX_MODEL_CALLS_PER_CONVERSATION = 40


class CustomerMessage(BaseModel):
    """客役の応答の形。

    SDK の既定の ActorResponse は、画像などのバイナリの項目（format: binary）を含み、MiniMax M2.5 が受け付けない。
    そのため、文字列だけの形を使う。
    """

    reasoning: str = Field(description="次の発言を決めた理由")
    stop: bool = Field(default=False, description="会話を終えるときは true")
    message: str | None = Field(default=None, description="客の次の発言。stop が true のときは null")

    @model_validator(mode="after")
    def check(self):
        # 検査に通らない応答は、エラーの文面がモデルに返り、SDK が書き直させる。
        language.check_customer_message(self.message, self.stop)
        return self


class MeteredBedrockModel(BedrockModel):
    """呼び出しのたびに費用を記録し、上限の手前で止める BedrockModel。"""

    def __init__(self, ledger, role, **config):
        super().__init__(**config)
        self._ledger, self._role = ledger, role
        self._calls = 0

    async def stream(self, *args, **kwargs):
        self._calls += 1
        if self._calls > MAX_MODEL_CALLS_PER_CONVERSATION:
            raise RuntimeError(f"{self._role} のモデルの呼び出しが、1 会話の上限を超えました")
        # シミュレーターの内部の呼び出しも含めて、すべての呼び出しがここを通る。
        start = lambda: super(MeteredBedrockModel, self).stream(*args, **kwargs)
        async for event in budget.meter(start, self._ledger, self.config["model_id"], self._role):
            yield event


def build_model(ledger, role, model_id, region, max_tokens, **options):
    # モデル ID を直接指定し、リージョン内の推論だけを使う（推論プロファイルを使わない）。
    return MeteredBedrockModel(ledger, role, model_id=model_id, region_name=region, max_tokens=max_tokens, **options,
                               boto_client_config=Config(read_timeout=120, retries={"max_attempts": 3}))


def new_session_id():
    # 1 つの会話で 1 つのセッション ID を使う。
    return str(uuid.uuid4())


def gateway_client(gateway_url, region, session_id):
    # SigV4 の署名と、セッション ID のヘッダーの両方を付けて、Gateway につなぐ。
    return MCPClient(lambda: aws_iam_streamablehttp_client(
        endpoint=gateway_url, aws_service="bedrock-agentcore", aws_region=region,
        headers={SESSION_HEADER: session_id}))


def build_agent(scenario, model, tools):
    """保険金エージェントを作り、（客の発言）→（返事、ツールの呼び出し）の関数を返す。"""
    calls = []

    def record(event: AfterToolCallEvent):
        # モデルが指定した引数と、Gateway の応答を、呼び出しの順に残す。
        calls.append(toolcalls.from_result(event.tool_use["name"], event.tool_use["input"], event.result))

    agent = Agent(
        model=model, system_prompt=scenarios.system_prompt(scenario), tools=tools, callback_handler=None,
        # 承認の結果が返ってから支払いを送る。同時に送ると、承認が履歴に入る前に支払いが判定されるため。
        tool_executor=SequentialToolExecutor(),
    )
    agent.hooks.add_callback(AfterToolCallEvent, record)

    def talk(message):
        calls.clear()
        result = agent(message, limits={"turns": MAX_MODEL_CALLS_PER_REPLY})
        return str(result).strip(), list(calls)

    return talk


def build_customer(scenario, model, max_turns):
    """客役のシミュレーターを作り、（返事）→（次の発言、終わるか）の関数を返す。"""
    profile = ActorProfile(traits={"話し方": scenario.tone}, context=scenario.context, actor_goal=scenario.goal)
    simulator = ActorSimulator(actor_profile=profile, initial_query=scenario.first_message,
                               system_prompt_template=scenarios.CUSTOMER_PROMPT, model=model, max_turns=max_turns,
                               structured_output_model=CustomerMessage)

    def answer(reply):
        response = simulator.act(reply).structured_output
        return response.message, response.stop

    return answer
