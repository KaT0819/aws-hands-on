from decimal import Decimal

from ergo_bench.metrics import RunRecord, SummaryRow
from ergo_bench.pricing import Usage
from ergo_bench.report import render_outputs, render_summary_table


def row(**kw):
    base = dict(
        model_id="global.amazon.ergo-1.0",
        task_id="qa",
        runs=3,
        failures=0,
        median_elapsed_seconds=1.2345,
        mean_input_tokens=120.4,
        mean_output_tokens=345.6,
        mean_cost_usd=Decimal("0.0011572"),
        max_turns=1,
        expectation_met=0,
        expectation_checked=0,
        stop_reasons=("end_turn",),
        error_codes=(),
    )
    base.update(kw)
    return SummaryRow(**base)


def lines(text):
    return text.strip().splitlines()


def test_summary_table_has_header_separator_and_one_line_per_row():
    out = lines(render_summary_table([row(), row(task_id="codegen")]))
    assert out[0].startswith("| モデル | 課題 |")
    assert set(out[1].replace("|", "").replace(" ", "")) <= {"-", ":"}
    assert len(out) == 4


def test_summary_table_formats_numbers():
    line = lines(render_summary_table([row()]))[2]
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells == [
        "`global.amazon.ergo-1.0`",
        "qa",
        "3",
        "1.23",
        "120",
        "346",
        "0.001157",
        "1",
        "—",
        "end_turn",
        "—",
    ]


def test_summary_table_shows_dash_for_unknown_cost_and_missing_statistics():
    line = render_summary_table(
        [
            row(
                failures=3,
                median_elapsed_seconds=None,
                mean_input_tokens=None,
                mean_output_tokens=None,
                mean_cost_usd=None,
                stop_reasons=(),
                error_codes=("AccessDeniedException",),
            )
        ]
    )
    cells = [c.strip() for c in lines(line)[2].strip("|").split("|")]
    assert cells[3:7] == ["—", "—", "—", "—"]
    assert cells[9] == "—"
    assert cells[10] == "3 回: AccessDeniedException"


def test_summary_table_shows_expectation_ratio_when_checked():
    line = lines(render_summary_table([row(expectation_met=2, expectation_checked=3)]))[2]
    assert "| 2/3 |" in line


def test_summary_table_empty_rows_returns_header_only():
    assert len(lines(render_summary_table([]))) == 2


def run_record(**kw):
    base = dict(
        model_id="m1",
        task_id="qa",
        ok=True,
        elapsed_seconds=1.0,
        usage=Usage(1, 2),
        turns=1,
        stop_reason="end_turn",
        output_text="表の区切り | を含む出力\n```python\nprint(1)\n```",
        error_code=None,
        expectation_met=None,
    )
    base.update(kw)
    return RunRecord(**base)


def test_render_outputs_has_one_section_per_record_with_run_number():
    out = render_outputs([run_record(), run_record(), run_record(model_id="m2")])
    assert out.count("### ") == 3
    assert "### `m1` / qa / 1 回目" in out
    assert "### `m1` / qa / 2 回目" in out
    assert "### `m2` / qa / 1 回目" in out


def test_render_outputs_fences_output_with_longer_fence_than_content():
    out = render_outputs([run_record()])
    assert "````text\n表の区切り | を含む出力\n```python" in out


def test_render_outputs_shows_error_code_instead_of_output_for_failed_run():
    out = render_outputs(
        [run_record(ok=False, output_text="", error_code="ThrottlingException",
                    error_message="arn:aws:iam::" + "9" * 12 + ":user/x")]
    )
    assert "エラー: `ThrottlingException`" in out
    assert "9" * 12 not in out


def test_render_report_contains_conditions_table_and_redacted_outputs():
    from ergo_bench.report import render_report

    account = "9" * 12
    out = render_report(
        [row()],
        [run_record(output_text=f"アカウント {account} の出力")],
        conditions={"リージョン": "us-east-1", "実行回数": "3"},
    )
    assert out.startswith("# 比較の結果\n")
    assert "- リージョン: us-east-1\n- 実行回数: 3\n" in out
    assert "| モデル | 課題 |" in out
    assert "## 出力" in out
    assert account not in out
    assert "アカウント 123456789012 の出力" in out


def test_render_report_states_that_statistics_cover_successful_runs_only():
    from ergo_bench.report import render_report

    out = render_report([row()], [run_record()], conditions={})
    assert "成功した実行だけ" in out
    assert "失敗した実行が消費したトークンを含まない" in out
