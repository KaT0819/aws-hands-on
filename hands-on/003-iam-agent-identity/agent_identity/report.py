"""エージェントの応答を、許可と拒否の表にまとめる。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 全角の文字の幅を調べるために使う。
import unicodedata
# 表の 1 行を表す入れ物に使う。
from dataclasses import dataclass

# 応答のキーと、表に出す認証情報の呼び名の対応。表示の順もこの順にする。
CREDENTIALS = (("with_identity", "ID 付き"), ("without_identity", "ID なし"))

# 権限による拒否を表す、S3 のエラーコード。
# 読めなかった理由がこれ以外（期限切れ、接続の失敗、認証情報なし など）のときは、拒否として扱わない。
DENIED_CODE = "AccessDenied"


@dataclass(frozen=True)
class Row:
    """表の 1 行。どの Runtime が、どの認証情報で読み、許可されたか。"""

    runtime: str
    credential: str
    allowed: bool
    detail: str
    # 読めなかったときのエラーコード。読めたときは None。
    error_code: str | None = None

    @property
    def denied(self) -> bool:
        """権限による拒否で読めなかったときに真。ほかのエラーで読めなかったときは偽。"""
        return not self.allowed and self.error_code == DENIED_CODE


def verdict(allowed: bool) -> str:
    """真偽値を、表に出す語にする。"""
    return "許可" if allowed else "拒否"


def outcome(row: Row) -> str:
    """行の結果を、表に出す語にする。権限による拒否だけを「拒否」とし、ほかのエラーは「エラー」とする。"""
    if row.allowed:
        return "許可"
    return "拒否" if row.denied else "エラー"


def build_rows(responses: dict[str, dict]) -> list[Row]:
    """Runtime の名前をキーにした応答から、表の行を作る。"""
    rows: list[Row] = []
    # Runtime ごとに、ID 付き・ID なしの順で 1 行ずつ作る。
    for runtime, response in responses.items():
        for key, label in CREDENTIALS:
            result = response[key]
            # 許可のときはオブジェクトの中身、拒否のときはエラーコードを詳細にする。
            detail = result["body"] if result["allowed"] else result["error_code"]
            error_code = None if result["allowed"] else result["error_code"]
            rows.append(Row(runtime=runtime, credential=label, allowed=result["allowed"], detail=str(detail), error_code=error_code))
    return rows


def display_width(text: str) -> int:
    """端末での表示の幅を返す。全角の文字は 2、それ以外は 1 と数える。"""
    return sum(2 if unicodedata.east_asian_width(char) in ("F", "W") else 1 for char in text)


def _pad(text: str, width: int) -> str:
    """表示の幅が width になるように、右側に空白を足す。"""
    return text + " " * (width - display_width(text))


def format_table(rows: list[Row]) -> str:
    """行の一覧を、列の幅をそろえた表の文字列にする。"""
    # 見出しと各行を、文字列の表にする。
    table = [["Runtime", "認証情報", "結果", "詳細"]]
    table += [[row.runtime, row.credential, outcome(row), row.detail] for row in rows]
    # 列ごとに、最も幅の広い値に合わせる。
    widths = [max(display_width(line[index]) for line in table) for index in range(4)]
    lines = ["  ".join(_pad(cell, widths[index]) for index, cell in enumerate(line)).rstrip() for line in table]
    # 見出しの下に区切りの線を入れる。
    lines.insert(1, "  ".join("-" * width for width in widths))
    return "\n".join(lines)


def expectation(runtimes: list[str], *, restricted: bool) -> dict[tuple[str, str], bool]:
    """バケットポリシーの状態から、期待する結果を作る。

    restricted が真（ID で絞るバケットポリシーあり）のときは、最初の Runtime の ID 付きの読み取りだけを許可とする。
    偽（バケットポリシーなし）のときは、ロールの権限だけで判定されるため、すべて許可とする。
    """
    expected: dict[tuple[str, str], bool] = {}
    for index, runtime in enumerate(runtimes):
        for _, label in CREDENTIALS:
            # 絞っていないときは常に許可。絞っているときは、1 つ目の Runtime の ID 付きだけ許可。
            expected[(runtime, label)] = (not restricted) or (index == 0 and label == "ID 付き")
    return expected


def mismatches(rows: list[Row], expected: dict[tuple[str, str], bool]) -> list[str]:
    """期待と違う行を、説明の文の一覧で返す。空なら、すべて期待どおり。

    期待が拒否の行は、権限による拒否（AccessDenied）で読めなかった場合だけを期待どおりとする。
    期限切れや接続の失敗で読めなかった場合は、バケットポリシーが拒否したことを確かめられていないため、不一致とする。
    """
    problems: list[str] = []
    for row in rows:
        want = expected[(row.runtime, row.credential)]
        # 期待が許可なら読めたこと、期待が拒否なら権限による拒否であることを確かめる。
        if row.allowed if want else row.denied:
            continue
        # 期待の側には、拒否のときに求めるエラーコードを添える。
        wanted = verdict(want) if want else f"{verdict(want)}（{DENIED_CODE}）"
        # 結果の側には、権限による拒否でないエラーのときに、エラーの名前を添える。
        got = outcome(row) if row.allowed or row.denied else f"{outcome(row)}（{row.error_code}）"
        problems.append(f"{row.runtime} / {row.credential}: 期待は {wanted}、結果は {got}")
    return problems
