"""測った結果を、端末に出す文にする。AWS は呼ばない。"""


def clock(seconds):
    # 秒数を「分:秒」にする。起きていない場合は「-」にする。
    if seconds is None:
        return "-"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02d}"


def people(count, total):
    # 割合を先に示し、人数を括弧で添える。
    return f"{count / total:.0%}（{total} 人中 {count} 人）"


def format_impact(impact, total_users):
    lines = [
        f"流した注文: {impact.orders} 件（エラー {impact.error_orders} 件）",
        f"新しい計算が出た人: {people(impact.new_users, total_users)}",
        f"エラーになった人: {people(impact.error_users, total_users)}",
        f"最初の新しい計算: {clock(impact.first_new)}",
        f"最初のエラー: {clock(impact.first_error)}",
        f"最後のエラー: {clock(impact.last_error)}",
        f"最後の新しい計算: {clock(impact.last_new)}",
    ]
    if not impact.valid:
        lines.append(f"スロットリングが {impact.throttled} 件起きた。この回は測り直す")
    return "\n".join(lines)


def format_switches(switches, total_users):
    return "\n".join([
        f"公開の途中で、新しい計算のあとに古い計算が出た人: {people(len(switches.flapped_users), total_users)}",
        f"公開の途中での、1 人あたりの切り替わりの最大: {max(switches.switches.values(), default=0)} 回",
    ])


def format_events(events):
    # 「経過時間  種類（きっかけ） 説明」を 1 行ずつ出す。
    return "\n".join(
        f"  {clock(event.offset)}  {event.type}（{event.triggered_by}） {event.description}" for event in events
    )


def format_alarm(history, started_at):
    # history は（時刻、状態の変化）の並び。変化がなければ、そのことを出す。
    lines = [f"  {clock(at - started_at)}  {summary}" for at, summary in history]
    return "\n".join(lines) or "  変化なし"


def format_comparison(rows, total_users):
    # rows は（条件の名前、影響、設定が戻った時間）の並び。1 回を 1 行にする。
    lines = ["条件 | エラーになった人 | エラーの注文 | 最初のエラー | 設定が戻った時刻 | 最後のエラー"]
    for label, impact, rollback_at in rows:
        lines.append(" | ".join([
            label, people(impact.error_users, total_users), f"{impact.error_orders} 件",
            clock(impact.first_error), clock(rollback_at), clock(impact.last_error),
        ]))
    return "\n".join(lines)
