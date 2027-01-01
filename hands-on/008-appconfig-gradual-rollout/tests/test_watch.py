# 公開の進み具合を見張り、注文を止める時刻を決める処理のテスト。
from rollout import watch


def test_does_not_stop_while_deploying():
    rule = watch.StopRule(tail=90)
    rule.update("DEPLOYING", now=100)
    assert rule.should_stop(now=1000) is False


def test_stops_after_tail_from_first_terminal_state():
    # 公開が終わったあとも、古い設定に戻りきるまでを見るため、しばらく注文を流し続ける。
    rule = watch.StopRule(tail=90)
    rule.update("ROLLED_BACK", now=100)
    rule.update("ROLLED_BACK", now=150)
    assert rule.should_stop(now=189) is False
    assert rule.should_stop(now=190) is True


def test_completed_deployment_is_terminal():
    rule = watch.StopRule(tail=0)
    rule.update("COMPLETE", now=5)
    assert rule.should_stop(now=5) is True


def test_changes_only():
    # 5 秒ごとの確認のうち、前と変わった行だけを残す。
    log = watch.ChangeLog()
    assert log.add(0, "DEPLOYING", 10.0, "OK") is True
    assert log.add(5, "DEPLOYING", 10.0, "OK") is False
    assert log.add(10, "DEPLOYING", 20.0, "OK") is True
    assert [row[0] for row in log.rows] == [0, 10]
