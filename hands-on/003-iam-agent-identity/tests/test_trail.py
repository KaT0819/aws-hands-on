"""CloudTrail のイベントから、エージェントの ID とセッションの対応を取り出す処理のテスト。"""

import json

from agent_identity import trail

ROLE = "arn:aws:iam::111122223333:role/exec"
SUBJECT_A = "spiffe://111122223333.aws.internal/us-west-2/bedrock-agentcore/runtime/agent_a/agent_a-abc"
ISSUER = "arn:aws:iam::111122223333:workload-identity-provider/p"


def _assume_role(access_key, subject=None, role=ROLE, time="2026-12-26T01:00:00Z"):
    """lookup-events が返す形（CloudTrailEvent が JSON の文字列）の AssumeRole のイベントを作る。"""
    identity = {"type": "AWSService", "invokedBy": "bedrock-agentcore.amazonaws.com"}
    if subject is not None:
        identity["onBehalfOf"] = {
            "subject": subject,
            "subjectType": "workload",
            "issuer": ISSUER,
            "workloadIdentityTemplateArn": "arn:aws:iam::111122223333:workload-identity-template/t",
        }
    record = {
        "eventTime": time,
        "eventSource": "sts.amazonaws.com",
        "eventName": "AssumeRole",
        "userIdentity": identity,
        "requestParameters": {"roleArn": role, "roleSessionName": "AgentCore-MicroVM-x"},
        "responseElements": {"credentials": {"accessKeyId": access_key, "expiration": "Dec 26, 2026, 2:00:00 AM"}},
    }
    return {"EventName": "AssumeRole", "CloudTrailEvent": json.dumps(record)}


def _call(access_key, name, source, with_subject=None):
    """セッションの認証情報で行われた、後続の呼び出しのイベントを作る。"""
    identity = {"type": "AssumedRole", "accessKeyId": access_key}
    if with_subject is not None:
        identity["onBehalfOf"] = {"subject": with_subject, "issuer": ISSUER}
    record = {"eventTime": "2026-12-26T01:01:00Z", "eventSource": source, "eventName": name, "userIdentity": identity}
    return {"EventName": name, "CloudTrailEvent": json.dumps(record)}


def test_sessions_keep_only_assume_role_of_the_role():
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A), _assume_role("ASIAAAAAAAAAAAAAAAA2", SUBJECT_A, role="arn:aws:iam::111122223333:role/other")]
    sessions = trail.role_sessions(events, ROLE)
    assert [s.access_key_id for s in sessions] == ["ASIAAAAAAAAAAAAAAAA1"]


def test_session_carries_subject_issuer_and_template():
    session = trail.role_sessions([_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A)], ROLE)[0]
    assert session.subject == SUBJECT_A
    assert session.issuer == ISSUER
    assert session.template_arn.endswith(":workload-identity-template/t")
    assert session.session_name == "AgentCore-MicroVM-x"
    assert session.event_time == "2026-12-26T01:00:00Z"


def test_session_without_on_behalf_of_has_no_subject():
    session = trail.role_sessions([_assume_role("ASIAAAAAAAAAAAAAAAA1")], ROLE)[0]
    assert session.subject is None
    assert session.issuer is None


def test_sessions_are_sorted_by_time():
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA2", SUBJECT_A, time="2026-12-26T02:00:00Z"), _assume_role("ASIAAAAAAAAAAAAAAAA1", time="2026-12-26T01:00:00Z")]
    assert [s.access_key_id for s in trail.role_sessions(events, ROLE)] == ["ASIAAAAAAAAAAAAAAAA1", "ASIAAAAAAAAAAAAAAAA2"]


def test_count_by_subject_groups_sessions():
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A), _assume_role("ASIAAAAAAAAAAAAAAAA2", SUBJECT_A), _assume_role("ASIAAAAAAAAAAAAAAAA3")]
    assert trail.count_by_subject(trail.role_sessions(events, ROLE)) == {SUBJECT_A: 2, trail.NO_IDENTITY: 1}


def test_session_calls_report_whether_each_event_has_on_behalf_of():
    events = [
        _call("ASIAAAAAAAAAAAAAAAA1", "GetCallerIdentity", "sts.amazonaws.com"),
        _call("ASIAAAAAAAAAAAAAAAA1", "CreateLogStream", "logs.amazonaws.com", with_subject=SUBJECT_A),
    ]
    calls = trail.session_calls(events)
    assert [(c.event_name, c.event_source, c.has_identity, c.access_key_id) for c in calls] == [
        ("GetCallerIdentity", "sts.amazonaws.com", False, "ASIAAAAAAAAAAAAAAAA1"),
        ("CreateLogStream", "logs.amazonaws.com", True, "ASIAAAAAAAAAAAAAAAA1"),
    ]


def test_session_calls_skip_the_assume_role_event_itself():
    # セッション名で検索すると、セッションを開始した AssumeRole も返る。呼び出しの一覧には含めない。
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A), _call("ASIAAAAAAAAAAAAAAAA9", "GetCallerIdentity", "sts.amazonaws.com", with_subject=SUBJECT_A)]
    assert [c.event_name for c in trail.session_calls(events)] == ["GetCallerIdentity"]


def test_session_names_are_unique_and_keep_order():
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A), _assume_role("ASIAAAAAAAAAAAAAAAA2"), _assume_role("ASIAAAAAAAAAAAAAAAA3", SUBJECT_A)]
    assert trail.session_names(trail.with_identity(trail.role_sessions(events, ROLE))) == ["AgentCore-MicroVM-x"]


def test_events_with_broken_json_are_skipped():
    assert trail.role_sessions([{"EventName": "AssumeRole", "CloudTrailEvent": "{"}], ROLE) == []
    assert trail.session_calls([{"EventName": "X"}]) == []


def test_mask_access_key_keeps_prefix_and_last_four():
    assert trail.mask_access_key("ASIAABCDEFGHIJKLMNOP") == "ASIA…MNOP"
    assert trail.mask_access_key(None) == "-"


def test_without_secrets_drops_session_token_and_keeps_other_fields():
    record = {"responseElements": {"credentials": {"accessKeyId": "ASIAAAAAAAAAAAAAAAA1", "sessionToken": "secret", "expiration": "x"}}, "eventName": "AssumeRole"}
    cleaned = trail.without_secrets(record)
    assert cleaned["responseElements"]["credentials"] == {"accessKeyId": "ASIAAAAAAAAAAAAAAAA1", "sessionToken": "<省略>", "expiration": "x"}
    assert cleaned["eventName"] == "AssumeRole"
    # 元の辞書は書き換えない。
    assert record["responseElements"]["credentials"]["sessionToken"] == "secret"


def test_without_secrets_accepts_events_without_credentials():
    assert trail.without_secrets({"eventName": "X", "responseElements": None}) == {"eventName": "X", "responseElements": None}


def test_identity_sessions_keep_only_sessions_with_subject():
    events = [_assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A), _assume_role("ASIAAAAAAAAAAAAAAAA2")]
    sessions = trail.role_sessions(events, ROLE)
    assert [s.access_key_id for s in trail.with_identity(sessions)] == ["ASIAAAAAAAAAAAAAAAA1"]


def test_count_by_session_name_groups_with_and_without_identity():
    events = [
        _assume_role("ASIAAAAAAAAAAAAAAAA1", SUBJECT_A),
        _assume_role("ASIAAAAAAAAAAAAAAAA2"),
        _assume_role("ASIAAAAAAAAAAAAAAAA3"),
    ]
    assert trail.count_by_session_name(trail.role_sessions(events, ROLE)) == {"AgentCore-MicroVM-x": {"with_identity": 1, "without_identity": 2}}
