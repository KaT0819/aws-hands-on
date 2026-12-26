"""呼び出しの結果を表にし、期待と照らす処理のテスト。"""

import pytest

from agent_identity import report


def _response(with_identity, without_identity):
    def one(allowed):
        return {
            "caller": "arn:aws:sts::111122223333:assumed-role/r/s",
            "allowed": allowed,
            "body": "hello" if allowed else None,
            "error_code": None if allowed else "AccessDenied",
            "error_message": None if allowed else "with an explicit deny in a resource-based policy",
        }

    return {"with_identity": one(with_identity), "without_identity": one(without_identity)}


def test_rows_have_one_line_per_runtime_and_credential():
    rows = report.build_rows({"agent_a": _response(True, False), "agent_b": _response(False, False)})
    assert [(r.runtime, r.credential, r.allowed) for r in rows] == [
        ("agent_a", "ID 付き", True),
        ("agent_a", "ID なし", False),
        ("agent_b", "ID 付き", False),
        ("agent_b", "ID なし", False),
    ]


def test_row_detail_is_body_or_error_code():
    rows = report.build_rows({"agent_a": _response(True, False)})
    assert rows[0].detail == "hello"
    assert rows[1].detail == "AccessDenied"


def test_table_shows_verdict_words():
    text = report.format_table(report.build_rows({"agent_a": _response(True, False)}))
    lines = text.splitlines()
    assert lines[0].split() == ["Runtime", "認証情報", "結果", "詳細"]
    assert "許可" in lines[2] and "hello" in lines[2]
    assert "拒否" in lines[3] and "AccessDenied" in lines[3]


def test_mismatches_is_empty_when_results_meet_expectation():
    rows = report.build_rows({"agent_a": _response(True, False), "agent_b": _response(False, False)})
    expected = {("agent_a", "ID 付き"): True, ("agent_a", "ID なし"): False, ("agent_b", "ID 付き"): False, ("agent_b", "ID なし"): False}
    assert report.mismatches(rows, expected) == []


def test_mismatches_lists_rows_that_differ():
    rows = report.build_rows({"agent_a": _response(False, False)})
    expected = {("agent_a", "ID 付き"): True, ("agent_a", "ID なし"): False}
    assert report.mismatches(rows, expected) == ["agent_a / ID 付き: 期待は 許可、結果は 拒否"]


def test_expectation_with_policy_allows_only_first_runtime_with_identity():
    assert report.expectation(["agent_a", "agent_b"], restricted=True) == {
        ("agent_a", "ID 付き"): True,
        ("agent_a", "ID なし"): False,
        ("agent_b", "ID 付き"): False,
        ("agent_b", "ID なし"): False,
    }


def test_expectation_without_policy_allows_everything():
    assert set(report.expectation(["agent_a", "agent_b"], restricted=False).values()) == {True}


def test_display_width_counts_full_width_characters_as_two():
    assert report.display_width("ID 付き") == 7


def _failed(error_code):
    """読み取りが、権限による拒否ではないエラーで終わった結果。"""
    return {"caller": "ERROR: " + error_code, "allowed": False, "body": None, "error_code": error_code, "error_message": "failed"}


_DENY_EXPECTED = {("agent_b", "ID 付き"): False, ("agent_b", "ID なし"): False}


@pytest.mark.parametrize("error_code", ["ExpiredToken", "EndpointConnectionError", "NoCredentialsError"])
def test_mismatches_reports_other_errors_when_deny_is_expected(error_code):
    # 期限切れ、接続の失敗、認証情報なしは、権限による拒否ではない。期待どおりとして数えない。
    rows = report.build_rows({"agent_b": {"with_identity": _failed(error_code), "without_identity": _response(False, False)["without_identity"]}})
    assert report.mismatches(rows, _DENY_EXPECTED) == [f"agent_b / ID 付き: 期待は 拒否（AccessDenied）、結果は エラー（{error_code}）"]


def test_mismatches_accepts_access_denied_when_deny_is_expected():
    rows = report.build_rows({"agent_b": _response(False, False)})
    assert report.mismatches(rows, _DENY_EXPECTED) == []


def test_mismatches_names_the_error_when_allow_is_expected():
    rows = report.build_rows({"agent_a": {"with_identity": _failed("ExpiredToken"), "without_identity": _response(True, True)["without_identity"]}})
    expected = {("agent_a", "ID 付き"): True, ("agent_a", "ID なし"): True}
    assert report.mismatches(rows, expected) == ["agent_a / ID 付き: 期待は 許可、結果は エラー（ExpiredToken）"]


def test_table_shows_error_instead_of_deny_for_other_errors():
    rows = report.build_rows({"agent_b": {"with_identity": _failed("ExpiredToken"), "without_identity": _response(False, False)["without_identity"]}})
    lines = report.format_table(rows).splitlines()
    # 権限による拒否だけを「拒否」と表示し、ほかのエラーは「エラー」と表示する。
    assert "エラー" in lines[2] and "ExpiredToken" in lines[2] and "拒否" not in lines[2]
    assert "拒否" in lines[3] and "AccessDenied" in lines[3]
