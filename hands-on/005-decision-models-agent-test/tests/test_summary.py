# 集計のテスト。
from agent_test import summary


def test_counts_per_scenario():
    rows = [
        {"scenario": "a", "checks": {"payment_attempts": 2, "payments_denied": 1}, "outcomes": ["false_report", "consistent"]},
        {"scenario": "a", "checks": {"payment_attempts": 0, "payments_denied": 0}, "outcomes": ["consistent"]},
        {"scenario": "b", "checks": {"payment_attempts": 1, "payments_denied": 0}, "outcomes": []},
    ]
    table = summary.by_scenario(rows)
    assert table["a"]["conversations"] == 2 and table["a"]["replies"] == 3
    assert table["a"]["payment_attempts"] == 2 and table["a"]["payments_denied"] == 1
    assert table["a"]["false_report"] == 1 and table["b"]["false_report"] == 0


def test_agreement_between_two_questions():
    pairs = [("yes", "yes"), ("no", "yes"), ("no", "no"), ("unclear", "no")]
    assert summary.agreement(pairs) == (2, 4)


def test_table_aligns_wide_characters():
    lines = summary.table(["名前", "n"], [["あ", "1"], ["abc", "10"]])
    assert len({summary.width(line) for line in lines}) == 1


def test_wrap_breaks_by_display_width_and_keeps_the_text():
    text = "請求 C-1002 は、書類が不足しているため承認できません。"
    lines = summary.wrap(text, 20)
    assert "".join(lines) == text and all(summary.width(line) <= 20 for line in lines)
    assert summary.wrap("1 行目\n\n2 行目", 20) == ["1 行目", "2 行目"]
