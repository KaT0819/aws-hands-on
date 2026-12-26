"""CloudTrail のイベント履歴から、エージェントの ID とロールのセッションの対応を取り出す。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# lookup-events は、イベントの本体を JSON の文字列で返す。
import json
# 件数の集計に使う。
from collections import Counter
# 取り出した値をまとめる入れ物に使う。
from dataclasses import dataclass

# ID の付いていないセッションを、集計の中で表す語。
NO_IDENTITY = "（ID なし）"


@dataclass(frozen=True)
class RoleSession:
    """AssumeRole のイベント 1 件。実行ロールのセッションの開始を表す。"""

    event_time: str
    session_name: str
    access_key_id: str | None
    subject: str | None
    issuer: str | None
    template_arn: str | None


@dataclass(frozen=True)
class SessionCall:
    """セッションの認証情報で行われた呼び出し 1 件。"""

    event_time: str
    event_source: str
    event_name: str
    has_identity: bool
    access_key_id: str | None


def _record(event: dict) -> dict | None:
    """lookup-events の 1 件から、イベントの本体を辞書で取り出す。読めない場合は None。"""
    try:
        return json.loads(event["CloudTrailEvent"])
    except (KeyError, TypeError, ValueError):
        return None


def role_sessions(events: list[dict], role_arn: str) -> list[RoleSession]:
    """AssumeRole のイベントのうち、指定した実行ロールのものを、時刻の順で返す。"""
    sessions: list[RoleSession] = []
    for event in events:
        record = _record(event)
        # 本体が読めないイベントと、AssumeRole 以外は飛ばす。
        if record is None or record.get("eventName") != "AssumeRole":
            continue
        # ほかのロールの引き受けは対象にしない。
        request = record.get("requestParameters") or {}
        if request.get("roleArn") != role_arn:
            continue
        # エージェントの ID は userIdentity.onBehalfOf に入る。ID なしのセッションには、この項目がない。
        on_behalf_of = (record.get("userIdentity") or {}).get("onBehalfOf") or {}
        # 発行された一時認証情報のアクセスキー ID。後続の呼び出しをたどる手がかりになる。
        credentials = (record.get("responseElements") or {}).get("credentials") or {}
        sessions.append(
            RoleSession(
                event_time=record.get("eventTime", ""),
                session_name=request.get("roleSessionName", ""),
                access_key_id=credentials.get("accessKeyId"),
                subject=on_behalf_of.get("subject"),
                issuer=on_behalf_of.get("issuer"),
                template_arn=on_behalf_of.get("workloadIdentityTemplateArn"),
            )
        )
    # ISO 8601 の文字列は、文字列の順がそのまま時刻の順になる。
    return sorted(sessions, key=lambda session: session.event_time)


def count_by_subject(sessions: list[RoleSession]) -> dict[str, int]:
    """同じ実行ロールのセッションを、エージェントの ID ごとに数える。"""
    return dict(Counter(session.subject or NO_IDENTITY for session in sessions))


def session_calls(events: list[dict]) -> list[SessionCall]:
    """セッション名で検索したイベントを、ID（onBehalfOf）が付いているかどうかとともに返す。"""
    calls: list[SessionCall] = []
    for event in events:
        record = _record(event)
        # セッションを開始した AssumeRole は、セッションの認証情報での呼び出しではないため除く。
        if record is None or record.get("eventName") == "AssumeRole":
            continue
        # このイベントの userIdentity に onBehalfOf があるかを確かめる。
        identity = record.get("userIdentity") or {}
        has_identity = bool(identity.get("onBehalfOf"))
        calls.append(
            SessionCall(
                event_time=record.get("eventTime", ""),
                event_source=record.get("eventSource", ""),
                event_name=record.get("eventName", ""),
                has_identity=has_identity,
                # 呼び出しの署名に使われたアクセスキー ID。
                access_key_id=identity.get("accessKeyId"),
            )
        )
    return sorted(calls, key=lambda call: call.event_time)


def mask_access_key(access_key_id: str | None) -> str:
    """アクセスキー ID を、先頭の 4 文字と末尾の 4 文字だけにする。表でセッションを見分けるために使う。"""
    if not access_key_id:
        return "-"
    return f"{access_key_id[:4]}…{access_key_id[-4:]}"


def without_secrets(record: dict) -> dict:
    """イベントの本体から、セッショントークンを除いた複製を返す。

    AssumeRole のイベントは、responseElements.credentials に sessionToken を含む。表示や記録に残さないために除く。
    """
    # 元の辞書を書き換えないように、JSON を経由して複製する。
    cleaned = json.loads(json.dumps(record))
    credentials = (cleaned.get("responseElements") or {}).get("credentials")
    if isinstance(credentials, dict) and "sessionToken" in credentials:
        credentials["sessionToken"] = "<省略>"
    return cleaned


def with_identity(sessions: list[RoleSession]) -> list[RoleSession]:
    """エージェントの ID が付いたセッションだけを返す。"""
    return [session for session in sessions if session.subject]


def count_by_session_name(sessions: list[RoleSession]) -> dict[str, dict[str, int]]:
    """セッション名ごとに、ID 付きと ID なしの AssumeRole の件数を数える。"""
    counts: dict[str, dict[str, int]] = {}
    for session in sessions:
        entry = counts.setdefault(session.session_name, {"with_identity": 0, "without_identity": 0})
        entry["with_identity" if session.subject else "without_identity"] += 1
    return counts


def session_names(sessions: list[RoleSession]) -> list[str]:
    """セッション名を、重複を除いて、出てきた順に返す。"""
    return list(dict.fromkeys(session.session_name for session in sessions))
