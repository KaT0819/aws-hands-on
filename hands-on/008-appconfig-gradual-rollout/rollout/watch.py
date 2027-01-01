"""公開の進み具合の変化を残し、注文を流すのをやめる時刻を決める。AWS は呼ばない。"""

# 公開が終わった状態。
TERMINAL_STATES = {"COMPLETE", "ROLLED_BACK", "REVERTED"}


class StopRule:
    """公開が終わってから tail 秒たったら、注文を止める。"""

    def __init__(self, tail):
        self.tail = tail
        self.finished_at = None

    def update(self, state, now):
        # 最初に終わりの状態になった時刻だけを覚える。
        if state in TERMINAL_STATES and self.finished_at is None:
            self.finished_at = now

    def should_stop(self, now):
        return self.finished_at is not None and now >= self.finished_at + self.tail


class ChangeLog:
    """状態、割合、アラームのどれかが変わったときだけ、行を残す。"""

    def __init__(self):
        self.rows = []

    def add(self, offset, state, percentage, alarm):
        if self.rows and self.rows[-1][1:] == (state, percentage, alarm):
            return False
        self.rows.append((offset, state, percentage, alarm))
        return True
