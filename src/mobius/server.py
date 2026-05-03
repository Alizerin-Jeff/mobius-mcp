"""Möbius arbitrage MCP server.

Exposes the closed-form Möbius solver from
https://medium.com/@jeffreyhartigan/the-geometry-of-arbitrage-generalizing-multi-hop-dex-paths-via-möbius-transformations-b56f992b01cd
as four MCP tools:

  - get_example_pools     : show valid input shapes (and self-test data)
  - compose_pools         : reduce an n-hop path to (K, M, N) coefficients
  - find_optimal_trade    : closed-form optimal input for a cyclic path
  - benchmark_solver      : closed-form vs ternary-search timing comparison

The server is stateless. Every tool takes the pool array in the request
and returns the result; nothing is stored between calls.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from mcp.server.fastmcp import FastMCP

from .benchmark import BenchmarkResult
from .benchmark import benchmark_solver as _benchmark
from .examples import EXAMPLES
from .math import MobiusComposition, OptimalTrade, Pool
from .math import compose_pools as _compose
from .math import find_optimal_trade as _find_optimal


mcp = FastMCP("mobius-arbitrage")


# --- Return-type wrappers ---------------------------------------------------
# FastMCP serializes dataclasses to structured content automatically. Each
# tool returns a dataclass tailored to that tool's response shape so the
# LLM gets consistent, well-typed structured output.

@dataclass(frozen=True)
class ExamplePoolsResult:
    examples: list[dict]


@dataclass(frozen=True)
class ComposeResult:
    composition: MobiusComposition
    n_hops: int
    note: str


# --- Tools ------------------------------------------------------------------

@mcp.tool()
def get_example_pools() -> ExamplePoolsResult:
    """Return canonical example pool payloads for testing the solver.

    Each example shows the exact JSON shape the other tools accept,
    paired with a description of what the cycle represents and whether
    it should be profitable. Use these to verify the server is behaving
    correctly before sending your own pool data.

    The pool schema is:
      - reserve_in:  string-encoded integer (bigint-safe)
      - reserve_out: string-encoded integer
      - fee_bps:     integer fee in basis points (e.g. 25 = 0.25%)

    Path is implicit in array order: pool[i].reserve_out is the same
    token as pool[i+1].reserve_in. The path must form a cycle (output
    token of last pool == input token of first pool). Token continuity
    is the caller's contract — the server does not validate it.
    """
    return ExamplePoolsResult(
        examples=[
            {
                "name": ex.name,
                "description": ex.description,
                "pools": [asdict(p) for p in ex.pools],
                "expected_profitable": ex.expected_profitable,
                "notes": ex.notes,
            }
            for ex in EXAMPLES
        ]
    )


@mcp.tool()
def compose_pools(pools: list[Pool]) -> ComposeResult:
    """Compose an n-hop swap path into a single Möbius transformation.

    Each constant-product AMM swap is a Möbius transformation fixing the
    origin: y = (b·k)·x / (a + k·x). Composing n such swaps yields another
    origin-fixing Möbius transformation:

        l(x) = K·x / (M + N·x)

    parameterized by three scalars (K, M, N) computed via an O(n) recurrence.
    This is the core primitive — everything else is built on it.

    Returns the composition coefficients and the hop count. Reserves and
    coefficients are returned as strings to preserve precision; parse with
    a decimal/bigint library on the caller side if you need to compute on them.
    """
    composition = _compose(pools)
    return ComposeResult(
        composition=composition,
        n_hops=len(pools),
        note=(
            f"Composed {len(pools)} hops into l(x) = K·x / (M + N·x). "
            f"For a cyclic path, profit is maximized at x_opt = (sqrt(K·M) - M) / N "
            f"when K > M (round-trip gain factor exceeds 1)."
        ),
    )


@mcp.tool()
def find_optimal_trade(
    pools: list[Pool],
    max_input: str | None = None,
) -> OptimalTrade:
    """Closed-form optimal input size for a cyclic arbitrage path.

    Given a sequence of pools forming a cycle (output token == input token),
    computes the input amount that maximizes round-trip profit. Uses the
    closed-form solution x_opt = (sqrt(K·M) - M) / N derived from the
    composed Möbius transformation — no iteration, no numerical search.

    Args:
        pools: ordered list of pools forming a cyclic path.
        max_input: optional cap on input size (e.g. liquidity or risk
                   constraint). If the unconstrained optimum exceeds this,
                   the input is clamped to max_input. Profit is concave on
                   [0, x_opt], so the clamped result is still the
                   constrained optimum.

    Returns:
        Optimal input, expected output, profit (output - input), and a
        boolean indicating whether the cycle is profitable. If the cycle
        is unprofitable (round-trip gain factor ≤ 1, or composition is
        degenerate), returns optimal_input='0' and is_profitable=False.

        Also returns the underlying (K, M, N) composition for transparency.
    """
    return _find_optimal(pools, max_input)


@mcp.tool()
def benchmark_solver(pools: list[Pool], iterations: int = 200) -> BenchmarkResult:
    """Compare the closed-form solver against a ternary-search baseline.

    Runs both solvers on the same input and reports the answers, timings,
    and speedup ratio. Useful for verifying that the closed form agrees
    with numerical search and for demonstrating the performance claim
    on your own pool data.

    The reference implementation uses ternary search (profit is concave on
    the feasible region, so binary search proper doesn't directly apply —
    ternary is the right tool for unimodal optimization). Iteration count
    defaults to 200 to give the numerical method a fair showing; in
    practice it converges to usable precision in ~60–80 iterations.

    Args:
        pools: cyclic path of pools (same shape as find_optimal_trade).
        iterations: max iterations for the ternary search. Default 200.

    Returns:
        Both solvers' inputs/outputs/profits, timing in microseconds for
        each, the speedup ratio, and a flag indicating whether the answers
        agree to within 1e-6 relative error.

        For degenerate (unprofitable) inputs, only the closed-form result
        is populated — there's no interior optimum to search for.
    """
    return _benchmark(pools, iterations)


# --- Entrypoint -------------------------------------------------------------

def main() -> None:
    """Run the server over stdio (MCP transport for local use)."""
    mcp.run()


if __name__ == "__main__":
    main()
