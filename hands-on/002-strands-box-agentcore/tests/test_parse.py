# parse.py（呼び出しの本文の検査）のテスト。AWS を呼ばない。
import pytest

from parse import parse_payload


# prompt だけを渡すと、プロンプトと既定の利用者の ID（"default"）が返る。
def test_prompt_only_returns_default_actor():
    assert parse_payload({"prompt": "hello"}) == ("hello", "default")


# actorId が英数字、ハイフン、アンダースコアだけの場合は、そのまま返る。
@pytest.mark.parametrize("actor_id", ["user-123", "user_123", "A", "a" * 64])
def test_valid_actor_id_is_accepted(actor_id):
    assert parse_payload({"prompt": "hi", "actorId": actor_id}) == ("hi", actor_id)


# actorId は Memory の名前空間（/users/{actorId}/facts）の一部になる。
# "/" などを含む値を受け付けると、別の名前空間を指す文字列を作れるため、拒否する。
@pytest.mark.parametrize(
    "actor_id",
    ["a/b", "../other", "user/../../episodes", "a b", "a.b", "{actorId}", "利用者", "a" * 65],
)
def test_actor_id_outside_allowlist_is_rejected(actor_id):
    with pytest.raises(ValueError, match="actorId"):
        parse_payload({"prompt": "hi", "actorId": actor_id})


# actorId が空文字の場合は、既定の "default" になる（テンプレートの動作のまま）。
def test_empty_actor_id_falls_back_to_default():
    assert parse_payload({"prompt": "hi", "actorId": ""}) == ("hi", "default")


# actorId が文字列でない場合は拒否する（テンプレートの動作のまま）。
def test_non_string_actor_id_is_rejected():
    with pytest.raises(ValueError, match="actorId must be a string"):
        parse_payload({"prompt": "hi", "actorId": 123})


# 本文が JSON のオブジェクトでない場合は拒否する。
def test_non_dict_payload_is_rejected():
    with pytest.raises(ValueError, match="payload must be a JSON object"):
        parse_payload(["prompt"])


# prompt が文字列でない場合は拒否する。
def test_non_string_prompt_is_rejected():
    with pytest.raises(ValueError, match="prompt must be a string"):
        parse_payload({"prompt": 1})


# messages があれば prompt より優先し、末尾の toolUse のブロックを取り除く。
def test_messages_take_precedence_and_trailing_tool_use_is_stripped():
    messages = [
        {"role": "user", "content": [{"text": "q"}]},
        {"role": "assistant", "content": [{"text": "a"}, {"toolUse": {"name": "t"}}]},
    ]
    result, actor_id = parse_payload({"prompt": "ignored", "messages": messages})
    assert actor_id == "default"
    assert result == [
        {"role": "user", "content": [{"text": "q"}]},
        {"role": "assistant", "content": [{"text": "a"}]},
    ]


# toolUse だけのメッセージは、丸ごと取り除く。
def test_message_with_only_tool_use_is_removed():
    messages = [
        {"role": "user", "content": [{"text": "q"}]},
        {"role": "assistant", "content": [{"toolUse": {"name": "t"}}]},
    ]
    result, _ = parse_payload({"messages": messages})
    assert result == [{"role": "user", "content": [{"text": "q"}]}]


# messages がリストでない場合、要素が辞書でない場合、content がブロックのリストでない場合は拒否する。
@pytest.mark.parametrize(
    "messages, pattern",
    [
        ("text", "messages must be a list"),
        (["text"], "each message must be an object"),
        ([{"role": "user", "content": "text"}], "list of content blocks"),
    ],
)
def test_malformed_messages_are_rejected(messages, pattern):
    with pytest.raises(ValueError, match=pattern):
        parse_payload({"messages": messages})
