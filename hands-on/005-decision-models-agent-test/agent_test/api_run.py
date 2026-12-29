"""API の判定役で、返事を 1 件ずつ順番に判定する。途中で止まっても、続きから再開できる。"""

import contextlib
import fcntl
import json
import time

from agent_test import judges, privacy, questions

# 1 件の返事について、送る回数の上限（最初の 1 回を含む）。
ATTEMPTS = 4
# これより長く待つように指定されたときは、待たずに止める（秒）。
MAX_WAIT = 60


class AlreadyRunning(RuntimeError):
    """同じ費用の記録を使う実行が、すでに動いている。"""


@contextlib.contextmanager
def locked(ledger_path):
    """費用の記録を使う実行を、同時に 1 つだけにする。2 つ動くと、互いの費用が合計に入らない。"""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.with_suffix(".lock").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning("別の判定が動いています。終わってから実行してください") from None
        yield


def exclude(items, names):
    """「実行の名前/会話:往復」で指定した返事を除く。"""
    label = "{run}/{conversation}:{turn}".format_map
    unknown = set(names) - {label(i) for i in items}
    if unknown:
        raise ValueError(f"当てはまる返事がありません: {sorted(unknown)}")
    return [i for i in items if label(i) not in names]


def pilot(items):
    """試しに送る 3 件。文の長さが、最短、中央、最長の返事を選ぶ。"""
    # 同じ長さの返事があっても毎回同じ 3 件になるように、会話の番号でも並べる。
    ordered = sorted(items, key=lambda i: (len(questions.build_state(i["customer"], i["reply"])),
                                           i["run"], i["conversation"], i["turn"]))
    return [ordered[0], ordered[len(ordered) // 2], ordered[-1]]


def path_for(out, judge_name, run_name):
    return out / f"judgements-{judge_name}-{run_name}.jsonl"


def _place(item):
    return item["run"], item["conversation"], item["turn"]


def saved(items, judge_name, out):
    """items のうち、判定が済んだ返事の結果を返す。"""
    rows = []
    wanted = {_place(i) for i in items}
    for run_name in sorted({i["run"] for i in items}):
        path = path_for(out, judge_name, run_name)
        for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
            row = {"run": run_name, **json.loads(line)}
            if _place(row) in wanted:
                rows.append(row)
    return rows


def pending(items, judge_name, out):
    """まだ判定していない返事だけを返す。"""
    done = {_place(row) for row in saved(items, judge_name, out)}
    return [i for i in items if _place(i) not in done]


def ask_once(item, judge, ledger, sleep=time.sleep, clock=time.perf_counter):
    """1 件を送る。失敗したら間隔を延ばして送り直し、成功した 1 回の時間だけを測る。"""
    for attempt in range(1, ATTEMPTS + 1):
        # 上限を超えるおそれがあれば、送る前に止まる。
        ticket = ledger.reserve(judges.MODELS[judge.name], judge.name)
        started = clock()
        try:
            result = judge.ask(item["customer"], item["reply"])
        except BaseException as error:
            # 費用がかかったかどうかわからない失敗は、見込みの額で数える。
            (ledger.settle_unknown if getattr(error, "charged", True) else ledger.release)(ticket)
            wait = getattr(error, "retry_after", None) or 2 ** (attempt - 1)
            if not getattr(error, "retry", False) or attempt == ATTEMPTS or wait > MAX_WAIT:
                raise
            sleep(wait)
            continue
        latency = clock() - started
        if result["input_tokens"] is None:
            ledger.settle_unknown(ticket)
        else:
            ledger.settle(ticket, result["input_tokens"], 0)
        return {**result, "latency_ms": round(latency * 1000, 1), "attempts": attempt, "usd": ledger.last_usd}


def run(items, judge, ledger, out, sleep=time.sleep, clock=time.perf_counter):
    """まだ判定していない返事を順番に判定し、1 件ごとに保存する。判定した件数を返す。"""
    todo = pending(items, judge.name, out)
    # 1 件目を送る前に、すべての返事を検査する。
    privacy.check(todo, getattr(judge, "known", ()))
    for item in todo:
        result = ask_once(item, judge, ledger, sleep, clock)
        row = {"conversation": item["conversation"], "turn": item["turn"], **result}
        with path_for(out, judge.name, item["run"]).open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(todo)
