"""Gemini Decision 2 と Jev を、同じ形で呼び出す。答えは、Strands Decider と同じ形にそろえる。

SDK は、API に接続するとき（connect）だけ読み込む。
"""

import json
import os

from agent_test import privacy, questions

# 使うモデル。Jev は、別名の jev-latest を使わず、版を固定する。
MODELS = {"gemini": "gemini-decision-2", "jev": "jev-1.16.0"}
# 接続に使う値を受け取る環境変数。Gemini はプロジェクト ID、Jev は API キー。
VARIABLES = {"gemini": "GOOGLE_CLOUD_PROJECT", "jev": "TYPESAFE_API_KEY"}
# 入力のトークン数が入っている項目の名前。
INPUT_TOKENS = {"gemini": "total_input_tokens", "jev": "input_tokens"}
# 1 回の要求を待つ秒数。
TIMEOUT_SECONDS = 30


class JudgeError(RuntimeError):
    """判定役の呼び出しの失敗。プロジェクト ID やキーは、文に入れない。"""

    def __init__(self, message, retry=False, charged=True, retry_after=None):
        super().__init__(message)
        # retry: もう一度送ってよいか。charged: 費用がかかった可能性があるか。
        self.retry, self.charged, self.retry_after = retry, charged, retry_after


def for_gemini(asked):
    """Gemini は、noul の説明の項目名が違う（true_description、false_description）。文面は変えない。"""
    return {qid: {**q, "criteria": {f"{name}_description": text for name, text in q["criteria"].items()}}
            if q["type"] == "noul" and "criteria" in q else q for qid, q in asked.items()}


def confidence(probabilities):
    # (N×最大の確率−1)/(N−1)。どれも同じ確率なら 0、1 つに決まれば 1。N が 2 なら |2p−1| と同じ。
    count = len(probabilities)
    return (count * max(probabilities) - 1) / (count - 1)


def unify(answer):
    """答えを Strands Decider と同じ形にする。確信度は確率から計算し直し、返ってきた値は raw_confidence に残す。"""
    # 確信度の定義が判定役ごとに違うため、返ってきた値のままでは比べられない。
    raw = answer.get("confidence")
    found = questions.read_answer(None, {**answer, "confidence": raw})
    values = found["probabilities"].values() if "probabilities" in found else (found["p_yes"], 1 - found["p_yes"])
    return {**found, "confidence": confidence(values), "raw_confidence": raw}


def _status(error):
    # HTTP の状態コードの属性の名前は、SDK によって違う。応答がない失敗では None。
    for name in ("status_code", "status"):
        if isinstance(getattr(error, name, None), int):
            return getattr(error, name)
    return None


def _retry_after(error):
    # 待つ秒数の指定（Retry-After）を読む。秒の数字ではない場合は使わない。
    headers = getattr(error, "headers", None) or getattr(getattr(error, "response", None), "headers", None) or {}
    try:
        return max(0.0, float(headers.get("retry-after")))
    except (TypeError, ValueError):
        return None


def wrap(error, known=()):
    """SDK の例外を、再試行と費用の判断ができる 1 つの形にする。"""
    status = _status(error)
    if status is not None:
        # 4xx は、判定の前に断られたものとして費用に数えない。5xx は、かかった可能性があるものとして数える。
        retry, charged = status in (408, 409, 429) or status >= 500, status >= 500
    else:
        # 応答がない失敗は、接続の失敗と時間切れだけを再試行する。
        name = type(error).__name__
        retry, charged = isinstance(error, (ConnectionError, TimeoutError)) or "Connection" in name or "Timeout" in name, True
    text = privacy.mask(f"{type(error).__name__}（状態コード {status}）: {error}", known)
    return JudgeError(text[:500], retry, charged, _retry_after(error))


class Judge:
    """1 つの返事について、質問をまとめて聞く。call は、要求を送って応答の JSON を返す関数。"""

    def __init__(self, name, call, known=(), asked=None):
        self.name, self.model, self.known = name, MODELS[name], tuple(known)
        self._call = call
        # asked を省略すると、6 つの質問を聞く。
        asked = asked or questions.QUESTIONS
        self._questions = for_gemini(asked) if name == "gemini" else asked

    def ask(self, customer, reply):
        try:
            body = self._call(questions.build_state(customer, reply), self._questions)
        except Exception as error:
            # 元の例外の文には、プロジェクト ID を含む URL が入ることがあるため、つなげない。
            raise wrap(error, self.known) from None
        # Gemini の応答には、モデルの名前がない。
        model = body.get("model")
        if model not in (None, self.model):
            raise JudgeError(f"別のモデルが答えました: {model}")
        answers = body.get("answers") or {}
        # 安全フィルターで止められた応答は、HTTP のエラーにならず、答えが欠ける。
        blocked = (body.get("prompt_feedback") or {}).get("block_reason")
        missing = [qid for qid in self._questions if qid not in answers]
        if missing and not blocked:
            blocked = f"答えが足りない: {'、'.join(missing)}"
        usage = body.get("usage") or {}
        return {"answers": None if blocked else {qid: unify(answers[qid]) for qid in self._questions},
                "blocked": blocked, "input_tokens": usage.get(INPUT_TOKENS[self.name]), "model": model,
                "raw": {"answers": answers, "usage": usage}}


def connect(name, transport=None, credentials=None, asked=None):
    """環境変数の値で API に接続する。transport と credentials は、テストで偽の通信に替えるために使う。"""
    secret = os.environ.get(VARIABLES[name])
    if not secret:
        raise JudgeError(f"環境変数 {VARIABLES[name]} を設定してください")
    bodies = []

    def keep(response):
        # SDK の型にない項目も確かめられるように、応答の JSON を SDK の変換の前に残す。
        response.read()
        if response.is_success:
            bodies.append(json.loads(response.content))

    send = (_gemini if name == "gemini" else _jev)(secret, keep, transport, credentials)

    def call(state, asked):
        bodies.clear()
        send(state, asked)
        return bodies[-1]

    return Judge(name, call, known=[secret], asked=asked)


def _gemini(project, keep, transport, credentials):
    from google import genai

    # 認証は、gcloud で作った認証情報（ADC）を使う。API キーは使わない。
    client = genai.Client(enterprise=True, project=project, location="global", credentials=credentials, http_options={
        # 利用者の認証情報で呼ぶときは、使用量を付けるプロジェクトをヘッダーで指定する。
        "headers": {"X-Goog-User-Project": project},
        "timeout": TIMEOUT_SECONDS * 1000,
        # attempts は最初の 1 回を含む回数。1 にして、SDK の自動の再試行を止める。
        "retry_options": {"attempts": 1},
        "client_args": {"event_hooks": {"response": [keep]}} | ({"transport": transport} if transport else {})})
    return lambda state, asked: client.decisions.create(model=MODELS["gemini"], input=state, questions=asked)


def _jev(key, keep, transport, _credentials):
    import httpx2
    from typesafe_sdk import RetryPolicy, TypeSafeClient

    http = httpx2.Client(transport=transport, timeout=TIMEOUT_SECONDS, event_hooks={"response": [keep]})
    # 接続先は、環境変数の値に左右されないように、ここで指定する。SDK の自動の再試行は止める。
    client = TypeSafeClient(api_key=key, base_url="https://api.typesafe.ai", model=MODELS["jev"],
                            retry=RetryPolicy(max_retries=0), timeout=TIMEOUT_SECONDS, http_client=http)
    return lambda state, asked: client.system_one(state=state, questions=asked)
