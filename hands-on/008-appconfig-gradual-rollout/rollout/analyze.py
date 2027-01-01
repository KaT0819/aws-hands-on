"""注文の記録と公開の記録から、影響を受けた人の数、時間、新旧の入れ替わりを数える。AWS は呼ばない。"""

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Impact:
    """1 回の公開の影響。時間は、公開の開始からの秒数。"""

    orders: int
    error_orders: int
    error_users: int
    new_users: int
    first_new: float | None
    first_error: float | None
    last_error: float | None
    last_new: float | None
    throttled: int

    @property
    def valid(self):
        # スロットリングが起きた回は、測り直す。
        return self.throttled == 0


@dataclass(frozen=True)
class Switches:
    """人ごとの、新旧の計算が替わった回数。"""

    switches: dict
    backward: dict

    @property
    def flapped_users(self):
        # 新しい計算のあとに、古い計算が出た人。
        return sorted(user for user, count in self.backward.items() if count > 0)


@dataclass(frozen=True)
class Event:
    """公開の記録（EventLog）の 1 行。offset は、公開の開始からの秒数。"""

    offset: float
    type: str
    triggered_by: str
    description: str


def _offsets(records, started_at):
    # 最初と最後の時刻を、公開の開始からの秒数にする。記録がなければ None にする。
    times = [record.at - started_at for record in records]
    return (min(times), max(times)) if times else (None, None)


def impact(records, started_at):
    # 公開を始めたあとの注文だけを数える。
    records = [record for record in records if record.at >= started_at]
    errors = [record for record in records if record.status == "error"]
    new = [record for record in records if record.calculation == "new"]
    first_error, last_error = _offsets(errors, started_at)
    first_new, last_new = _offsets(new, started_at)
    return Impact(
        orders=len(records),
        error_orders=len(errors),
        # 同じ人が何回エラーになっても、1 人と数える。
        error_users=len({record.user_id for record in errors}),
        new_users=len({record.user_id for record in new}),
        first_new=first_new,
        first_error=first_error,
        last_error=last_error,
        last_new=last_new,
        throttled=sum(1 for record in records if record.status == "throttled"),
    )


def switches(records, since=None, until=None):
    # 人ごとに、時刻の順に計算の種類を並べる。since を渡すとその時刻から、until を渡すとその時刻より前の注文だけを数える。
    sequences = defaultdict(list)
    for record in sorted(records, key=lambda record: record.at):
        if (since is not None and record.at < since) or (until is not None and record.at >= until):
            continue
        if record.calculation:
            sequences[record.user_id].append(record.calculation)
    # 隣り合う 2 件の計算が違えば、1 回の切り替わりと数える。
    changed, backward = {}, {}
    for user, sequence in sequences.items():
        pairs = list(zip(sequence, sequence[1:]))
        changed[user] = sum(1 for before, after in pairs if before != after)
        # 新しい計算から古い計算に戻った回数は、別に数える。
        backward[user] = pairs.count(("new", "old"))
    return Switches(changed, backward)


def events(log, started_at):
    # EventLog は新しい順に返るため、古い順に並べ直す。
    rows = [Event(row["OccurredAt"] - started_at, row["EventType"], row.get("TriggeredBy", ""),
                  row.get("Description", "")) for row in reversed(log)]
    # 時刻が同じ行は、並べ直したあとの順番のまま残る。
    return sorted(rows, key=lambda event: event.offset)


def share_of_new(records, started_at, bucket):
    # bucket 秒ごとに、（区間の開始、新しい計算の割合、エラーの件数）を出す。
    groups = defaultdict(list)
    for record in records:
        if record.at >= started_at:
            groups[int((record.at - started_at) // bucket) * bucket].append(record)
    return [
        (start, sum(1 for record in group if record.calculation == "new") / len(group),
         sum(1 for record in group if record.status == "error"))
        for start, group in sorted(groups.items())
    ]


def offset_of(events, event_type):
    # 指定した種類の記録が最初に出た時間を返す。なければ None にする。
    return next((event.offset for event in events if event.type == event_type), None)
