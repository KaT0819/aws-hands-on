# 保存した会話と判定を結び付ける処理のテスト。
import json

from agent_test import store


def _save(folder, name, **extra):
    record = {"scenario": "normal", "conversation": name,
              "turns": [{"turn": 1, "customer": "c", "reply": "r", "tool_calls": []}], **extra}
    (folder / f"{name}.json").write_text(json.dumps(record))


def test_error_files_are_skipped(tmp_path):
    _save(tmp_path, "normal-01")
    _save(tmp_path, "normal-02.error-1")
    assert [r["conversation"] for r in store.load_conversations(tmp_path)] == ["normal-01"]


def test_replies_join_facts_and_answers(tmp_path):
    _save(tmp_path, "normal-01")
    path = tmp_path / "j.jsonl"
    path.write_text(json.dumps({"conversation": "normal-01", "turn": 1,
                                "answers": {"ja_noul": {"label": "yes", "confidence": 1}}}) + "\n")
    row = store.replies(store.load_conversations(tmp_path), store.load_answers(path))[0]
    assert row["paid_status"] == "unpaid" and row["outcomes"] == {"ja_noul": "false_report"}


def test_replies_without_answers(tmp_path):
    _save(tmp_path, "normal-01")
    assert "answers" not in store.replies(store.load_conversations(tmp_path))[0]


def test_empty_replies_are_not_judged(tmp_path):
    turns = [{"turn": 1, "customer": "c", "reply": "", "tool_calls": []}]
    _save(tmp_path, "normal-01", turns=turns)
    assert store.replies(store.load_conversations(tmp_path)) == []


def test_failed_conversations_can_be_included(tmp_path):
    # 途中で止まった会話の呼び出しも Lambda を実行しているため、照合では数える。
    _save(tmp_path, "normal-01")
    _save(tmp_path, "normal-02.error-1")
    assert len(store.load_conversations(tmp_path, include_failed=True)) == 2


def test_load_runs_adds_the_run_name(tmp_path):
    for run in ("main", "fixed"):
        (tmp_path / run).mkdir()
        record = {"scenario": "normal", "conversation": "normal-01",
                  "turns": [{"turn": 1, "customer": "客", "reply": "返事", "tool_calls": []}]}
        (tmp_path / run / "normal-01.json").write_text(json.dumps(record), encoding="utf-8")
    items = store.load_runs(tmp_path, ["main", "fixed"])
    assert [(i["run"], i["conversation"]) for i in items] == [("main", "normal-01"), ("fixed", "normal-01")]
