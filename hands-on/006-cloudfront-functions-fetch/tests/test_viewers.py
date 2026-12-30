# 閲覧者の Cookie の値を作る処理のテスト。
import hashlib
import json
import stat

import pytest

from report_gate import viewers


def test_tokens_are_random_and_hashed():
    made = viewers.create(["a", "b"])
    assert made["a"] != made["b"]
    assert len(made["a"]) >= 43  # 32 バイト（256 ビット）以上
    assert viewers.digest(made["a"]) == hashlib.sha256(made["a"].encode()).hexdigest()


def test_file_is_readable_only_by_owner(tmp_path):
    path = tmp_path / "viewers.json"
    viewers.save({"a": "x"}, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert viewers.load(path) == {"a": "x"}


def test_file_permission_is_fixed_when_overwriting(tmp_path):
    path = tmp_path / "viewers.json"
    path.write_text(json.dumps({}))
    path.chmod(0o644)
    viewers.save({"a": "x"}, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_missing_file_tells_what_to_run(tmp_path):
    with pytest.raises(SystemExit, match="seed.py"):
        viewers.load(tmp_path / "none.json")


def test_roster_has_trial_viewers_and_states():
    roster = viewers.roster()
    assert roster["active"] == {"status": "active"}
    assert roster["expired"] == {"status": "expired"}
    assert roster["fault-error"] == {"status": "active", "fault": "error"}
    assert roster["fault-slow"] == {"status": "active", "fault": "slow"}
    assert sum(name.startswith("trial-") for name in roster) == 10
