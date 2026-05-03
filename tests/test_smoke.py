"""Smoke-test the server module: import it and invoke each tool's underlying
function directly. This doesn't exercise the MCP transport (that needs a
real client) but it confirms imports resolve, type hints work, and the
tools produce sensible output.
"""

from decimal import Decimal

from mobius.examples import EXAMPLES
from mobius.math import compose_pools, find_optimal_trade
from mobius.benchmark import benchmark_solver


def test_examples_structure():
    assert len(EXAMPLES) == 3
    names = [ex.name for ex in EXAMPLES]
    assert "profitable_2hop_usdc_sol" in names
    assert "unprofitable_symmetric" in names
    assert "profitable_3hop_triangle" in names


def test_compose_pools_2hop():
    comp = compose_pools(EXAMPLES[0].pools)
    assert Decimal(comp.K) > Decimal(comp.M)  # profitable cycle: K > M


def test_find_optimal_trade_profitable():
    trade = find_optimal_trade(EXAMPLES[0].pools)
    assert trade.is_profitable
    assert Decimal(trade.profit) > 0


def test_find_optimal_trade_capped():
    trade = find_optimal_trade(EXAMPLES[0].pools, max_input="1000000000")
    assert Decimal(trade.optimal_input) <= Decimal("1000000000")


def test_find_optimal_trade_unprofitable():
    trade = find_optimal_trade(EXAMPLES[1].pools)
    assert not trade.is_profitable
    assert trade.optimal_input == "0"


def test_benchmark_solver():
    result = benchmark_solver(EXAMPLES[2].pools)
    assert result.answers_agree


def test_server_tools_registered():
    from mobius import server
    tools = server.mcp._tool_manager.list_tools()
    names = {t.name for t in tools}
    assert len(tools) == 4
    assert names == {"get_example_pools", "compose_pools", "find_optimal_trade", "benchmark_solver"}
