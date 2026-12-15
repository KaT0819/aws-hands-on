from decimal import Decimal

import pytest

from ergo_bench.pricing import Price, Usage, estimate_cost, parse_price_table

ERGO_GLOBAL = Price(
    input_per_mtok=Decimal("1.00"),
    output_per_mtok=Decimal("3.00"),
    cache_read_per_mtok=Decimal("0.03"),
    cache_write_per_mtok=Decimal("1.25"),
)


def test_estimate_cost_uses_input_and_output_rates():
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert estimate_cost(usage, ERGO_GLOBAL) == Decimal("4.00")


def test_estimate_cost_small_usage_keeps_precision():
    usage = Usage(input_tokens=1234, output_tokens=567)
    # 1234 * 1.00 / 1e6 + 567 * 3.00 / 1e6
    assert estimate_cost(usage, ERGO_GLOBAL) == Decimal("0.002935")


def test_estimate_cost_includes_cache_tokens():
    usage = Usage(
        input_tokens=0,
        output_tokens=0,
        cache_read_tokens=1_000_000,
        cache_write_tokens=1_000_000,
    )
    assert estimate_cost(usage, ERGO_GLOBAL) == Decimal("1.28")


def test_estimate_cost_zero_usage_is_zero():
    assert estimate_cost(Usage(0, 0), ERGO_GLOBAL) == Decimal("0")


def test_estimate_cost_returns_none_without_price():
    assert estimate_cost(Usage(10, 10), None) is None


def test_estimate_cost_returns_none_when_cache_rate_is_missing_but_cache_was_used():
    price = Price(Decimal("0.50"), Decimal("1.20"))
    usage = Usage(input_tokens=10, output_tokens=10, cache_read_tokens=5)
    assert estimate_cost(usage, price) is None


def test_estimate_cost_ignores_missing_cache_rate_when_cache_was_not_used():
    price = Price(Decimal("0.50"), Decimal("1.20"))
    usage = Usage(input_tokens=2_000_000, output_tokens=1_000_000)
    assert estimate_cost(usage, price) == Decimal("2.20")


def test_usage_rejects_negative_tokens():
    with pytest.raises(ValueError):
        Usage(input_tokens=-1, output_tokens=0)


def test_usage_addition_sums_each_field():
    total = Usage(1, 2, 3, 4) + Usage(10, 20, 30, 40)
    assert total == Usage(11, 22, 33, 44)


def test_parse_price_table_reads_decimal_strings():
    table = parse_price_table(
        {
            "models": {
                "global.amazon.ergo-1.0": {
                    "input": "1.00",
                    "output": "3.00",
                    "cache_read": "0.03",
                    "cache_write": "1.25",
                    "source": "https://example.com",
                },
                "qwen.qwen3-coder-next": {"input": "0.50", "output": "1.20"},
            }
        }
    )
    assert table["global.amazon.ergo-1.0"] == ERGO_GLOBAL
    assert table["qwen.qwen3-coder-next"] == Price(Decimal("0.50"), Decimal("1.20"))


def test_parse_price_table_rejects_entry_without_output_rate():
    with pytest.raises(ValueError, match="broken.model"):
        parse_price_table({"models": {"broken.model": {"input": "1.00"}}})


def test_parse_price_table_rejects_negative_rate():
    with pytest.raises(ValueError, match="broken.model"):
        parse_price_table({"models": {"broken.model": {"input": "-1", "output": "1"}}})


def test_output_cost_upper_bound_multiplies_max_tokens_by_calls_and_output_rate():
    from ergo_bench.pricing import output_cost_upper_bound

    prices = {"a": Price(Decimal("1.00"), Decimal("3.00")), "b": Price(Decimal("0.50"), Decimal("1.20"))}
    # 1 回の実行あたりの呼び出しの上限: ツールなしの課題 2 件で 2 回、ツールありの課題 1 件で 6 回。
    bound = output_cost_upper_bound(
        ["a", "b"], calls_per_run=8, runs=2, max_tokens=1_000_000, prices=prices
    )
    assert bound == Decimal("67.20")  # (3.00 + 1.20) * 8 * 2


def test_output_cost_upper_bound_is_none_when_a_price_is_unknown():
    from ergo_bench.pricing import output_cost_upper_bound

    prices = {"a": Price(Decimal("1.00"), Decimal("3.00"))}
    assert output_cost_upper_bound(["a", "x"], calls_per_run=1, runs=1, max_tokens=10, prices=prices) is None


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_parse_price_table_rejects_non_finite_rate(raw):
    with pytest.raises(ValueError, match="broken.model"):
        parse_price_table({"models": {"broken.model": {"input": raw, "output": "1"}}})
