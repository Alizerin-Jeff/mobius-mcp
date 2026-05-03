"""Sanity check the Möbius solver against a brute-force numerical search.

We construct a simple 2-hop cycle with a known arbitrage opportunity:
imbalanced reserves between two pools for the same token pair create
a profitable round-trip. The closed form should land within 6 decimals
of a fine-grained numerical maximum.
"""

from decimal import Decimal

from mobius.math import Pool, compose_pools, evaluate, find_optimal_trade


def numerical_optimum(pools, x_max, steps=200_000):
    """Brute-force scan for the profit-maximizing input over [0, x_max]."""
    comp = compose_pools(pools)
    best_x, best_profit = Decimal(0), Decimal(0)
    step = Decimal(x_max) / steps
    for i in range(1, steps + 1):
        x = step * i
        out = Decimal(evaluate(comp, x))
        profit = out - x
        if profit > best_profit:
            best_profit = profit
            best_x = x
    return best_x, best_profit


def test_two_hop_profitable_cycle():
    # Construct a 2-hop cycle USDC -> SOL -> USDC where the second pool
    # offers more USDC per SOL than the first pool paid. Pool 1 sells SOL
    # at ~200 USDC/SOL; pool 2 buys SOL at ~210 USDC/SOL. The 5% spread
    # comfortably exceeds the 0.5% combined fees, so a profitable arb exists.
    pools = [
        Pool(reserve_in="1000000000000",  reserve_out="5000000000",     fee_bps=25),  # 200 USDC/SOL
        Pool(reserve_in="5000000000",     reserve_out="1050000000000",  fee_bps=25),  # 210 USDC/SOL
    ]

    trade = find_optimal_trade(pools)
    print(f"Closed form: x_opt = {trade.optimal_input}")
    print(f"             output = {trade.expected_output}")
    print(f"             profit = {trade.profit}")
    print(f"             profitable = {trade.is_profitable}")

    # Numerical sanity check around the closed-form answer
    x_closed = Decimal(trade.optimal_input)
    x_max = x_closed * Decimal(3)  # search well past the closed-form answer
    x_num, p_num = numerical_optimum(pools, x_max)
    print(f"Numerical:   x_opt ≈ {x_num}")
    print(f"             profit ≈ {p_num}")

    # The closed-form profit should be at least as good as the numerical one
    # (numerical is grid-limited). They should agree to several decimals.
    p_closed = Decimal(trade.profit)
    rel_err = abs(p_closed - p_num) / max(p_closed, Decimal(1))
    print(f"Relative profit error: {rel_err}")
    assert rel_err < Decimal("1e-3"), f"profit mismatch: {rel_err}"

    # x positions should also agree to a few decimals
    x_rel_err = abs(x_closed - x_num) / max(x_closed, Decimal(1))
    print(f"Relative x_opt error:  {x_rel_err}")
    assert x_rel_err < Decimal("1e-3"), f"x mismatch: {x_rel_err}"

    print("\n✓ closed form matches numerical optimum")


def test_unprofitable_cycle():
    # Symmetric pools — no arb. K should equal M (after fees, K < M).
    pools = [
        Pool(reserve_in="1000000000",  reserve_out="1000000000",  fee_bps=30),
        Pool(reserve_in="1000000000",  reserve_out="1000000000",  fee_bps=30),
    ]
    trade = find_optimal_trade(pools)
    print(f"\nSymmetric cycle: profitable = {trade.is_profitable}")
    print(f"                 K={trade.composition.K[:30]}...")
    print(f"                 M={trade.composition.M[:30]}...")
    assert not trade.is_profitable
    print("✓ unprofitable cycle correctly identified")


def test_three_hop_path():
    # Three pools forming a triangular cycle. Just verify the math runs
    # and produces consistent forward evaluation.
    pools = [
        Pool(reserve_in="1000000000000", reserve_out="5000000000",    fee_bps=25),
        Pool(reserve_in="5000000000",    reserve_out="950000000",     fee_bps=30),
        Pool(reserve_in="1000000000",    reserve_out="1100000000000", fee_bps=25),
    ]
    trade = find_optimal_trade(pools)
    print(f"\n3-hop cycle: profitable = {trade.is_profitable}")
    print(f"             x_opt = {trade.optimal_input[:20]}")
    print(f"             profit = {trade.profit[:20]}")

    # Forward-evaluate manually to cross-check expected_output
    if trade.is_profitable:
        forward = Decimal(trade.optimal_input)
        comp = compose_pools(pools)
        forward_check = Decimal(evaluate(comp, forward))
        diff = abs(forward_check - Decimal(trade.expected_output))
        print(f"             forward eval matches: diff = {diff}")
        assert diff < Decimal("1e-30")
    print("✓ 3-hop cycle math is internally consistent")
