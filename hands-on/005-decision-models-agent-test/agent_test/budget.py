"""モデルの呼び出しの費用を足し上げ、上限の手前で止める。モデルは呼ばない。"""

import itertools
import json
import threading
from pathlib import Path

# 単価（USD、100 万トークンあたり）。
PRICES = {
    # Amazon Bedrock。オレゴンのリージョン内の推論、Standard。
    "deepseek.v3.2": {"input": 0.62, "output": 1.85},
    "minimax.minimax-m2.5": {"input": 0.30, "output": 1.20},
    # Google Cloud。global、Standard。出力は課金されない。
    "gemini-decision-2": {"input": 0.10, "output": 0},
    # TypeSafe。割引のない単価。出力は課金されない。
    "jev-1.16.0": {"input": 0.042, "output": 0},
}


class BudgetExceeded(RuntimeError):
    """次の呼び出しで、費用の上限を超えるおそれがある。"""


def cost_usd(model_id, input_tokens, output_tokens):
    # 負の数は、入力の誤りとして扱う。
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("tokens must be zero or positive")
    # 単価を登録していないモデルは、KeyError で止める。
    price = PRICES[model_id]
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


class Ledger:
    """費用の記録。1 回の呼び出しを 1 行の JSON で追記し、次の実行でも読み直して合計に含める。"""

    def __init__(self, path, stop_usd, reserve_usd=0.02):
        self.path = Path(path)
        # 合計がこの額を超えそうになったら、呼び出しの前に止める。
        self.stop_usd = stop_usd
        # 呼び出し 1 回の費用の見込み（多めの額）。実行中の呼び出しの分も、上限の判定に含める。
        self.reserve_usd = reserve_usd
        self._lock = threading.Lock()
        self._ids = itertools.count()
        self._in_flight = {}
        # 前の実行までの記録を読む。
        lines = self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []
        self._rows = [json.loads(line) for line in lines if line.strip()]

    @property
    def spent_usd(self):
        return sum(row["usd"] for row in self._rows)

    @property
    def last_usd(self):
        # 最後に記録した 1 回の費用。
        return self._rows[-1]["usd"]

    def reserve(self, model_id, role):
        # 並列に動く会話が同時に確かめても、合計が上限を超えないよう、判定と予約を続けて行う。
        with self._lock:
            expected = self.spent_usd + self.reserve_usd * (len(self._in_flight) + 1)
            if expected > self.stop_usd:
                raise BudgetExceeded(f"費用の合計 {self.spent_usd:.4f} USD。上限 {self.stop_usd} USD の手前で止めました")
            ticket = next(self._ids)
            self._in_flight[ticket] = (model_id, role)
            return ticket

    def settle(self, ticket, input_tokens, output_tokens):
        # 実際のトークン数で費用を確定する。
        with self._lock:
            model_id, role = self._in_flight.pop(ticket)
            self._append({"role": role, "model": model_id, "input_tokens": input_tokens,
                          "output_tokens": output_tokens, "usd": cost_usd(model_id, input_tokens, output_tokens)})

    def settle_unknown(self, ticket):
        # 使用量がわからない呼び出しは、見込みの額で数える。
        with self._lock:
            model_id, role = self._in_flight.pop(ticket)
            self._append({"role": role, "model": model_id, "input_tokens": 0, "output_tokens": 0,
                          "usd": self.reserve_usd, "usage_unknown": True})

    def release(self, ticket):
        # 出力が始まる前に失敗した呼び出しは、費用に数えない。
        with self._lock:
            self._in_flight.pop(ticket)

    def _append(self, row):
        self._rows.append(row)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")

    def totals(self):
        # 役ごとに、呼び出しの回数、トークン数、費用を足す。
        totals = {}
        for row in self._rows:
            total = totals.setdefault(row["role"], {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0})
            total["calls"] += 1
            for key in ("input_tokens", "output_tokens", "usd"):
                total[key] += row[key]
        return totals


async def meter(start, ledger, model_id, role):
    """モデルの応答のイベントをそのまま渡しながら、最後に届く使用量を記録する。

    start は、モデルの呼び出しを始めて、イベントの列を返す関数。上限を超えるときは start を呼ばない。
    """
    ticket = ledger.reserve(model_id, role)
    started = False
    usage = None
    try:
        async for event in start():
            started = True
            # 使用量は、最後の metadata のイベントに入っている。
            usage = event.get("metadata", {}).get("usage") or usage
            yield event
    finally:
        # 成功、途中の失敗、出力の前の失敗の 3 つに分けて、予約を確定する。
        if usage:
            ledger.settle(ticket, usage["inputTokens"], usage["outputTokens"])
        elif started:
            ledger.settle_unknown(ticket)
        else:
            ledger.release(ticket)
