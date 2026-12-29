# 費用の計算と、上限の手前で止まる処理のテスト。
import asyncio
import json

import pytest

from agent_test import budget

AGENT = "deepseek.v3.2"
CUSTOMER = "minimax.minimax-m2.5"


def test_cost_uses_price_per_million_tokens():
    # DeepSeek V3.2 は、入力 0.62 USD、出力 1.85 USD（100 万トークンあたり）。
    assert budget.cost_usd(AGENT, 1_000_000, 1_000_000) == pytest.approx(2.47)
    assert budget.cost_usd(CUSTOMER, 1_000_000, 1_000_000) == pytest.approx(1.50)


def test_unknown_model_is_rejected():
    # 単価のわからないモデルは、費用を数えられないため使わせない。
    with pytest.raises(KeyError):
        budget.cost_usd("unknown.model", 1, 1)


def test_negative_tokens_are_rejected():
    with pytest.raises(ValueError):
        budget.cost_usd(AGENT, -1, 0)


def test_ledger_adds_up_and_survives_restart(tmp_path):
    # 試行の分も合わせて数えるため、記録はファイルに残り、次の実行で読み直される。
    path = tmp_path / "ledger.jsonl"
    ledger = budget.Ledger(path, stop_usd=4.5)
    ledger.settle(ledger.reserve(AGENT, "agent"), 1_000_000, 0)
    assert ledger.spent_usd == pytest.approx(0.62)
    assert budget.Ledger(path, stop_usd=4.5).spent_usd == pytest.approx(0.62)


def test_ledger_stops_before_the_limit(tmp_path):
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=1.0, reserve_usd=0.05)
    ledger.settle(ledger.reserve(AGENT, "agent"), 1_550_000, 0)  # 0.961 USD
    # 次の 1 回の見込み（0.05 USD）を足すと上限を超えるため、呼び出しの前に止める。
    with pytest.raises(budget.BudgetExceeded):
        ledger.reserve(AGENT, "agent")


def test_ledger_counts_calls_in_flight(tmp_path):
    # 並列に実行中の呼び出しの見込みも、上限の判定に含める。
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=0.12, reserve_usd=0.05)
    first = ledger.reserve(AGENT, "agent")
    ledger.reserve(AGENT, "agent")
    with pytest.raises(budget.BudgetExceeded):
        ledger.reserve(AGENT, "agent")
    # 1 件が終わり、実際の費用が小さければ、次を始められる。
    ledger.settle(first, 100, 10)
    ledger.reserve(AGENT, "agent")


def test_released_call_costs_nothing(tmp_path):
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=0.06, reserve_usd=0.05)
    ledger.release(ledger.reserve(AGENT, "agent"))
    ledger.reserve(AGENT, "agent")
    assert ledger.spent_usd == 0


def test_totals_by_role(tmp_path):
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=4.5)
    ledger.settle(ledger.reserve(AGENT, "agent"), 100, 10)
    ledger.settle(ledger.reserve(AGENT, "agent"), 200, 20)
    ledger.settle(ledger.reserve(CUSTOMER, "customer"), 50, 5)
    totals = ledger.totals()
    assert totals["agent"]["calls"] == 2
    assert totals["agent"]["input_tokens"] == 300
    assert totals["agent"]["output_tokens"] == 30
    assert totals["customer"]["calls"] == 1


async def _events(items, error=None):
    for item in items:
        yield item
    if error:
        raise error


def _drain(stream):
    async def run():
        return [item async for item in stream]

    return asyncio.run(run())


def test_meter_records_usage_and_passes_events(tmp_path):
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=4.5)
    usage = {"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100}
    items = [{"messageStart": {}}, {"metadata": {"usage": usage}}]
    assert _drain(budget.meter(lambda: _events(items), ledger, AGENT, "agent")) == items
    assert ledger.totals()["agent"]["input_tokens"] == 1000


def test_meter_does_not_call_the_model_over_the_limit(tmp_path):
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=0.01, reserve_usd=0.05)
    called = []

    def start():
        called.append(1)
        return _events([])

    with pytest.raises(budget.BudgetExceeded):
        _drain(budget.meter(start, ledger, AGENT, "agent"))
    assert called == []


def test_meter_releases_when_the_call_fails_before_output(tmp_path):
    # スロットリングなど、出力が始まる前の失敗は、費用に数えない。
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=4.5)
    with pytest.raises(RuntimeError):
        _drain(budget.meter(lambda: _events([], RuntimeError("throttled")), ledger, AGENT, "agent"))
    assert ledger.spent_usd == 0


def test_meter_charges_the_reserve_when_usage_is_unknown(tmp_path):
    # 出力の途中で切れて使用量がわからないときは、見込みの額を費用に数える（少なく数えないため）。
    ledger = budget.Ledger(tmp_path / "l.jsonl", stop_usd=4.5, reserve_usd=0.05)
    with pytest.raises(RuntimeError):
        _drain(budget.meter(lambda: _events([{"messageStart": {}}], RuntimeError("cut")), ledger, AGENT, "agent"))
    assert ledger.spent_usd == pytest.approx(0.05)
    line = json.loads((tmp_path / "l.jsonl").read_text().splitlines()[0])
    assert line["usage_unknown"] is True


def test_decision_model_prices():
    # 出力のトークンは課金されない。
    assert budget.cost_usd("gemini-decision-2", 1_000_000, 500) == pytest.approx(0.10)
    assert budget.cost_usd("jev-1.16.0", 1_000_000, 500) == pytest.approx(0.042)
