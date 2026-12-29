# API の判定役で、返事を 1 件ずつ判定する処理のテスト。判定役は偽物に差し替える。
import json

import pytest

from agent_test import api_run, budget, judges, privacy


def item(n, text="返事", run="main"):
    return {"run": run, "conversation": f"normal-{n:02}", "turn": 1, "customer": "客", "reply": text}


class FakeJudge:
    name = "jev"

    def __init__(self, *results):
        # 例外は投げ、それ以外は返す。使い切ったら、成功を返す。
        self.results, self.asked = list(results), []

    def ask(self, customer, reply):
        self.asked.append(reply)
        result = self.results.pop(0) if self.results else None
        if isinstance(result, BaseException):
            raise result
        return result or {"answers": {"q": {"label": "yes"}}, "blocked": None, "input_tokens": 700,
                          "model": "jev-1.16.0", "raw": {}}


def failure(retry=True, charged=True, retry_after=None):
    return judges.JudgeError("失敗", retry=retry, charged=charged, retry_after=retry_after)


@pytest.fixture
def ledger(tmp_path):
    return budget.Ledger(tmp_path / "ledger-judges.jsonl", stop_usd=0.9, reserve_usd=0.001)


def run(tmp_path, ledger, judge, items, **options):
    ticks = iter(range(1000))
    waits = []
    count = api_run.run(items, judge, ledger, tmp_path, sleep=waits.append, clock=lambda: next(ticks) / 10, **options)
    return count, waits


def rows(tmp_path, run="main"):
    path = tmp_path / f"judgements-jev-{run}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_each_reply_is_saved_with_measurements(tmp_path, ledger):
    count, _ = run(tmp_path, ledger, FakeJudge(), [item(1), item(2, run="fixed")])
    assert count == 2
    row = rows(tmp_path)[0]
    assert (row["conversation"], row["turn"], row["attempts"], row["input_tokens"]) == ("normal-01", 1, 1, 700)
    assert row["latency_ms"] == pytest.approx(100)
    assert row["usd"] == pytest.approx(700 * 0.042 / 1_000_000)
    # 実行の名前ごとに、別のファイルに分ける。
    assert rows(tmp_path, "fixed")[0]["conversation"] == "normal-02"
    assert ledger.spent_usd == pytest.approx(2 * 700 * 0.042 / 1_000_000)


def test_saved_replies_are_not_sent_again(tmp_path, ledger):
    run(tmp_path, ledger, FakeJudge(), [item(1)])
    judge = FakeJudge()
    count, _ = run(tmp_path, ledger, judge, [item(1), item(2)])
    assert count == 1 and len(judge.asked) == 1 and len(rows(tmp_path)) == 2


def test_retry_waits_longer_and_measures_only_the_success(tmp_path, ledger):
    _, waits = run(tmp_path, ledger, FakeJudge(failure(charged=False), failure(charged=False)), [item(1)])
    assert waits == [1, 2]
    assert rows(tmp_path)[0]["attempts"] == 3 and rows(tmp_path)[0]["latency_ms"] == pytest.approx(100)
    # 課金されない失敗は、費用に数えない。
    assert ledger.totals()["jev"]["calls"] == 1


def test_retry_follows_retry_after(tmp_path, ledger):
    _, waits = run(tmp_path, ledger, FakeJudge(failure(retry_after=7)), [item(1)])
    assert waits == [7]


def test_long_retry_after_stops(tmp_path, ledger):
    with pytest.raises(judges.JudgeError):
        run(tmp_path, ledger, FakeJudge(failure(retry_after=3600)), [item(1)])


def test_unclear_failures_are_charged_at_the_reserved_amount(tmp_path, ledger):
    run(tmp_path, ledger, FakeJudge(failure()), [item(1)])
    assert ledger.spent_usd == pytest.approx(0.001 + 700 * 0.042 / 1_000_000)


def test_stops_after_the_last_attempt(tmp_path, ledger):
    judge = FakeJudge(*[failure() for _ in range(9)])
    with pytest.raises(judges.JudgeError):
        run(tmp_path, ledger, judge, [item(1), item(2)])
    assert len(judge.asked) == api_run.ATTEMPTS and rows(tmp_path) == []


def test_errors_without_retry_stop_at_once(tmp_path, ledger):
    judge = FakeJudge(failure(retry=False, charged=False))
    with pytest.raises(judges.JudgeError):
        run(tmp_path, ledger, judge, [item(1), item(2)])
    assert len(judge.asked) == 1 and ledger.spent_usd == 0


def test_interrupt_is_charged(tmp_path, ledger):
    # 送信の途中で止めた場合は、使用量がわからないため、見込みの額で数える。
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, ledger, FakeJudge(KeyboardInterrupt()), [item(1)])
    assert ledger.spent_usd == pytest.approx(0.001)


def test_budget_stops_before_sending(tmp_path):
    path = tmp_path / "ledger-judges.jsonl"
    # もう一方の判定役の費用も、同じ記録から読んで合計する。
    path.write_text(json.dumps({"role": "gemini", "model": "gemini-decision-2", "input_tokens": 1,
                                "output_tokens": 0, "usd": 0.8995}) + "\n", encoding="utf-8")
    judge = FakeJudge()
    with pytest.raises(budget.BudgetExceeded):
        run(tmp_path, budget.Ledger(path, stop_usd=0.9, reserve_usd=0.001), judge, [item(1)])
    assert judge.asked == []


def test_all_replies_are_checked_before_the_first_send(tmp_path, ledger):
    judge = FakeJudge()
    with pytest.raises(privacy.PrivateDataFound):
        run(tmp_path, ledger, judge, [item(1), item(2, "a@example.com")])
    assert judge.asked == []


def test_blocked_replies_are_recorded(tmp_path, ledger):
    blocked = {"answers": None, "blocked": "SAFETY", "input_tokens": 5, "model": None, "raw": {}}
    run(tmp_path, ledger, FakeJudge(blocked), [item(1)])
    assert rows(tmp_path)[0]["answers"] is None and rows(tmp_path)[0]["blocked"] == "SAFETY"


def test_pilot_picks_short_middle_long():
    items = [item(n, "あ" * length) for n, length in enumerate([50, 10, 30, 20, 40], 1)]
    assert [len(i["reply"]) for i in api_run.pilot(items)] == [10, 30, 50]


def test_exclude_removes_named_replies():
    items = [item(1), item(2), item(2, run="fixed")]
    assert api_run.exclude(items, ["main/normal-02:1"]) == [items[0], items[2]]
    # 名前の間違いに気づけるように、当てはまる返事がなければ止める。
    with pytest.raises(ValueError, match="normal-99"):
        api_run.exclude(items, ["main/normal-99:1"])


def test_only_one_process_can_use_the_ledger(tmp_path):
    path = tmp_path / "ledger-judges.jsonl"
    with api_run.locked(path):
        with pytest.raises(api_run.AlreadyRunning):
            with api_run.locked(path):
                pass
    # 終わったあとは、もう一度使える。
    with api_run.locked(path):
        pass
