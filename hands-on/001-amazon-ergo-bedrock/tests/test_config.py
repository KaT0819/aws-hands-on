import pytest

from ergo_bench.config import DEFAULT_ERGO_MODEL_ID, resolve_config


def resolve(env=None, **kw):
    args = dict(
        ergo_model_id=None, models=None, region=None, profile=None,
        runs=None, max_tokens=None, tasks=None,
    )
    args.update(kw)
    return resolve_config(env=env or {}, **args)


def test_defaults_use_global_ergo_profile_and_no_account_specific_values():
    config = resolve()
    assert config.model_ids == (DEFAULT_ERGO_MODEL_ID,)
    assert DEFAULT_ERGO_MODEL_ID == "global.amazon.ergo-1.0"
    assert config.region is None
    assert config.profile is None
    assert config.runs == 1
    assert config.max_tokens == 8192
    assert config.task_ids is None


def test_environment_variables_are_used_when_arguments_are_absent():
    config = resolve(
        env={
            "ERGO_MODEL_ID": "us.amazon.ergo-1.0",
            "COMPARE_MODEL_IDS": "a.model, b.model",
            "AWS_REGION": "us-west-2",
            "AWS_PROFILE": "p",
        }
    )
    assert config.model_ids == ("us.amazon.ergo-1.0", "a.model", "b.model")
    assert config.region == "us-west-2"
    assert config.profile == "p"


def test_arguments_take_precedence_over_environment_variables():
    config = resolve(
        env={"ERGO_MODEL_ID": "x", "COMPARE_MODEL_IDS": "y", "AWS_REGION": "r1", "AWS_PROFILE": "p1"},
        ergo_model_id="e", models="c1,c2", region="r2", profile="p2",
    )
    assert config.model_ids == ("e", "c1", "c2")
    assert (config.region, config.profile) == ("r2", "p2")


def test_aws_default_region_is_used_when_aws_region_is_absent():
    assert resolve(env={"AWS_DEFAULT_REGION": "us-west-2"}).region == "us-west-2"


def test_duplicate_and_blank_model_ids_are_removed():
    assert resolve(ergo_model_id="e", models="e, ,c1,c1").model_ids == ("e", "c1")


def test_tasks_argument_is_split_into_ids():
    assert resolve(tasks="qa, tool").task_ids == ("qa", "tool")


@pytest.mark.parametrize("field", ["runs", "max_tokens"])
def test_non_positive_numbers_are_rejected(field):
    with pytest.raises(ValueError, match=field):
        resolve(**{field: 0})
