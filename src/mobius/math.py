"""
Core Möbius transformation math for multi-hop AMM arbitrage on cycles.

Background: each constant-product swap y = b·k·x / (a + k·x) is a Möbius
transformation fixing the origin. Composing n such swaps yields another
origin-fixing Möbius transformation l(x) = K·x / (M + N·x), parameterized
by three scalars (K, M, N) reachable via an O(n) recurrence over the path.

For a cyclic path (output token == input token), profit p(x) = l(x) - x
has the closed-form maximizer:

    x_opt = (sqrt(K·M) - M) / N

This module is pure: no I/O, no globals, no validation beyond the bare
minimum needed to avoid NaN. Token-continuity is the caller's contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, getcontext
from typing import Optional

# 50 digits is overkill for any real pool but cheap and removes any worry
# about precision loss across deep paths. Solana reserves routinely exceed
# 10^15 and compose multiplicatively across hops.
getcontext().prec = 50

_BPS_DENOMINATOR = Decimal(10_000)


# --- Types -------------------------------------------------------------------

@dataclass(frozen=True)
class Pool:
    """A single constant-product pool along the path.

    Reserves are passed as strings (bigint-safe) and parsed to Decimal
    internally. ``fee_bps`` is the swap fee in basis points (e.g. 25 = 0.25%,
    30 = 0.30%).

    Path is implicit in array order: pool[i].reserve_out is the same token
    as pool[i+1].reserve_in. Caller is responsible for ordering.
    """
    reserve_in: str
    reserve_out: str
    fee_bps: int


@dataclass(frozen=True)
class MobiusComposition:
    """Coefficients (K, M, N) of the composed transform l(x) = K·x / (M + N·x)."""
    K: str
    M: str
    N: str


@dataclass(frozen=True)
class OptimalTrade:
    optimal_input: str       # x_opt (clamped to max_input if provided)
    expected_output: str     # l(optimal_input)
    profit: str              # expected_output - optimal_input
    is_profitable: bool      # profit > 0 (after clamping)
    composition: MobiusComposition


# --- Composition -------------------------------------------------------------

def compose_pools(pools: list[Pool]) -> MobiusComposition:
    """Compose a sequence of single-hop swaps into one Möbius transformation.

    Single hop: y = (b·k)·x / (a + k·x), so (K_1, M_1, N_1) = (b·k, a, k).

    Recurrence for prepending a new hop with coefficients (b·k, a, k) onto
    an existing (K, M, N):

        l_new(x) = (b·k) · l(x) / (a + k · l(x))
                 = (b·k · K · x) / ((a · M) + (a · N + k · K) · x)

    →  K' = b·k·K,  M' = a·M,  N' = a·N + k·K

    Initial state is the identity for output: K=1, M=1, N=0  (so l(x) = x).
    """
    if not pools:
        raise ValueError("compose_pools: pool array is empty")

    K = Decimal(1)
    M = Decimal(1)
    N = Decimal(0)

    for pool in pools:
        a = Decimal(pool.reserve_in)
        b = Decimal(pool.reserve_out)
        k = Decimal(1) - Decimal(pool.fee_bps) / _BPS_DENOMINATOR

        bk = b * k

        K_new = bk * K
        M_new = a * M
        N_new = a * N + k * K

        K, M, N = K_new, M_new, N_new

    return MobiusComposition(K=str(K), M=str(M), N=str(N))


def evaluate(comp: MobiusComposition, x: str | Decimal) -> str:
    """Evaluate l(x) = K·x / (M + N·x)."""
    xd = Decimal(x) if not isinstance(x, Decimal) else x
    K = Decimal(comp.K)
    M = Decimal(comp.M)
    N = Decimal(comp.N)

    denom = M + N * xd
    if denom == 0:
        raise ValueError("evaluate: pole encountered (M + N·x = 0)")
    return str(K * xd / denom)


# --- Optimization ------------------------------------------------------------

def find_optimal_input(comp: MobiusComposition) -> tuple[str, bool]:
    """Closed-form optimal input for a cyclic path.

    Profit p(x) = K·x / (M + N·x) - x. Setting p'(x) = 0 yields:

        x_opt = (sqrt(K·M) - M) / N

    Degenerate cases handled explicitly:

      - K <= M  →  round-trip "gain factor" K/M is at most 1; the cycle
        is unprofitable. x_opt would be <= 0. Return ("0", False).

      - N == 0  →  composed function is linear (l(x) = (K/M)·x); profit is
        monotone, no interior optimum. Return ("0", False) and let the
        caller decide whether to scale to max_input (we don't here because
        the function is "find optimal *input*", not "decide a policy").

    Returns (optimal_input_as_string, is_profitable).
    """
    K = Decimal(comp.K)
    M = Decimal(comp.M)
    N = Decimal(comp.N)

    if N == 0 or K <= M:
        return ("0", False)

    x_opt = ((K * M).sqrt() - M) / N

    # Numerical guard: if rounding pushed sqrt below M, treat as unprofitable.
    if x_opt <= 0:
        return ("0", False)

    return (str(x_opt), True)


def find_optimal_trade(
    pools: list[Pool],
    max_input: Optional[str] = None,
) -> OptimalTrade:
    """End-to-end: compose, solve, evaluate, package the result.

    If ``max_input`` is provided and below the unconstrained optimum, the
    input is clamped to the cap. Profit is concave on [0, x_opt], so the
    clamped input is still the constrained optimum.
    """
    composition = compose_pools(pools)
    x_opt_str, is_profitable = find_optimal_input(composition)

    chosen = Decimal(x_opt_str)
    if max_input is not None:
        cap = Decimal(max_input)
        if chosen > cap:
            chosen = cap

    if is_profitable:
        output = Decimal(evaluate(composition, chosen))
    else:
        output = Decimal(0)
    profit = output - chosen

    return OptimalTrade(
        optimal_input=str(chosen),
        expected_output=str(output),
        profit=str(profit),
        is_profitable=is_profitable and profit > 0,
        composition=composition,
    )
