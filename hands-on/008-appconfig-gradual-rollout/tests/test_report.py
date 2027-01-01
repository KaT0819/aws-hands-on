# 端末に出す文のテスト。
from rollout import analyze, report
from rollout.sender import Record


def rec(at, user, calculation, status="ok", env="e1"):
    return Record(at=at, user_id=user, rank="guest", status=status, calculation=calculation,
                  version="1", environment_id=env, discount=0, error=None)


def test_minutes():
    assert report.clock(0) == "0:00"
    assert report.clock(204.6) == "3:25"
    assert report.clock(None) == "-"


def test_people_shows_percent_first():
    # 割合を先に示し、件数は括弧で添える。
    assert report.people(30, 100) == "30%（100 人中 30 人）"


def test_format_impact():
    records = [rec(101, "a", "new", "error"), rec(190, "a", "new", "error"), rec(191, "b", "old")]
    text = report.format_impact(analyze.impact(records, started_at=100), total_users=100)
    assert "エラーになった人: 1%（100 人中 1 人）" in text
    assert "最後のエラー: 1:30" in text


def test_format_impact_marks_invalid_run():
    text = report.format_impact(analyze.impact([rec(101, "a", None, "throttled")], started_at=100), total_users=100)
    assert "この回は測り直す" in text


def test_format_switches():
    records = [rec(101, "a", "new"), rec(102, "a", "old"), rec(103, "b", "old")]
    text = report.format_switches(analyze.switches(records), total_users=100)
    assert "公開の途中で、新しい計算のあとに古い計算が出た人: 1%（100 人中 1 人）" in text


def test_format_events():
    log = [{"EventType": "DEPLOYMENT_STARTED", "TriggeredBy": "USER", "Description": "Deployment started", "OccurredAt": 160.0}]
    assert report.format_events(analyze.events(log, started_at=100)) == "  1:00  DEPLOYMENT_STARTED（USER） Deployment started"


def test_format_comparison():
    # 回ごとの結果を、1 行ずつ並べる。
    impact = analyze.impact([rec(160, "a", "new", "error"), rec(190, "a", "new", "error")], started_at=100)
    text = report.format_comparison([("少しずつ 1 回目", impact, 85.0)], total_users=100)
    assert text.splitlines()[0].split(" | ") == ["条件", "エラーになった人", "エラーの注文", "最初のエラー", "設定が戻った時刻", "最後のエラー"]
    assert text.splitlines()[1] == "少しずつ 1 回目 | 1%（100 人中 1 人） | 2 件 | 1:00 | 1:25 | 1:30"


def test_format_alarm():
    # 変化を 1 行ずつ出す。
    history = [(1100.0, "Alarm updated from OK to ALARM")]
    assert report.format_alarm(history, 1000.0) == "  1:40  Alarm updated from OK to ALARM"
    # 変化がなかったことを、出力の抜けと見分けられるようにする。
    assert report.format_alarm([], 1000.0) == "  変化なし"
