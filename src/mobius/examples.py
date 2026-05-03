"""Canonical example pool payloads.

These exist for one purpose: to show callers (and the LLM) the exact shape
of valid input. Each example is paired with the expected output so a
developer can verify the server is behaving correctly.

The math module operates on these without any database lookup — they are
returned to the caller as documentation, and the caller is expected to
include them (or their own pool data) in subsequent tool calls.
"""

from dataclasses import dataclass

from .math import Pool


@dataclass(frozen=True)
class PoolExample:
    name: str
    description: str
    pools: list[Pool]
    expected_profitable: bool
    notes: str


EXAMPLES: list[PoolExample] = [
    PoolExample(
        name="profitable_2hop_usdc_sol",
        description=(
            "Two-hop USDC → SOL → USDC cycle with a 5% mispricing between "
            "pools (200 vs 210 USDC/SOL implied rate). Combined fees are "
            "0.5%, so the spread is comfortably arbitrageable."
        ),
        pools=[
            Pool(reserve_in="1000000000000",  reserve_out="5000000000",     fee_bps=25),
            Pool(reserve_in="5000000000",     reserve_out="1050000000000",  fee_bps=25),
        ],
        expected_profitable=True,
        notes=(
            "Optimal input ≈ 11.1B base units of USDC (~$11,100 at 6 decimals). "
            "Profit ≈ 246M base units (~$246)."
        ),
    ),
    PoolExample(
        name="unprofitable_symmetric",
        description=(
            "Two pools with identical reserves and a 0.30% fee. No mispricing "
            "exists, so fees alone make any round-trip a loss. Used to verify "
            "the solver correctly identifies unprofitable cycles."
        ),
        pools=[
            Pool(reserve_in="1000000000",  reserve_out="1000000000",  fee_bps=30),
            Pool(reserve_in="1000000000",  reserve_out="1000000000",  fee_bps=30),
        ],
        expected_profitable=False,
        notes=(
            "Composition has K < M (round-trip gain factor < 1). Solver "
            "returns optimal_input='0' and is_profitable=False."
        ),
    ),
    PoolExample(
        name="profitable_3hop_triangle",
        description=(
            "Three-hop triangular cycle USDC → SOL → mSOL → USDC. Demonstrates "
            "that the closed-form solver handles arbitrary path lengths via "
            "the same O(n) Möbius composition recurrence."
        ),
        pools=[
            Pool(reserve_in="1000000000000", reserve_out="5000000000",    fee_bps=25),
            Pool(reserve_in="5000000000",    reserve_out="950000000",     fee_bps=30),
            Pool(reserve_in="1000000000",    reserve_out="1100000000000", fee_bps=25),
        ],
        expected_profitable=True,
        notes=(
            "Three pools with combined fees of 0.80%. Cycle is profitable "
            "due to favorable cross-rates between SOL and mSOL."
        ),
    ),
]
