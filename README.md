# mobius-mcp

An MCP server that exposes the closed-form Möbius solver for multi-hop AMM arbitrage as LLM-callable tools. The math is taken directly from [The Geometry of Arbitrage: Generalizing Multi-Hop DEX Paths via Möbius Transformations](https://medium.com/@jeffreyhartigan/the-geometry-of-arbitrage-generalizing-multi-hop-dex-paths-via-möbius-transformations-b56f992b01cd); this repository makes that solver queryable from Claude Desktop or any MCP-compatible client.

The point is to demonstrate that quantitative research can be packaged as composable primitives. Hand the server a pool array, get the optimal arbitrage size back. Hand it the same array with a benchmark tool, watch the closed form beat ternary search by an order of magnitude on the same input.

## What the server does

Each constant-product AMM swap `y = b·k·x / (a + k·x)` is a Möbius transformation fixing the origin. Composing `n` such swaps yields another origin-fixing Möbius transformation `l(x) = K·x / (M + N·x)`, where `(K, M, N)` are reachable via an O(n) recurrence over the path. For a cyclic path (output token equals input token), profit `p(x) = l(x) - x` has a closed-form maximizer:

```
x_opt = (sqrt(K·M) - M) / N
```

That's the entire solver. No iteration, no numerical search, no convergence parameters. The full derivation is in the Medium post linked above.

The server exposes four tools around this:

`get_example_pools` returns canonical example payloads paired with expected outcomes, so a developer or LLM can verify the server is responding correctly before sending their own data.

`compose_pools` reduces an n-hop path to its `(K, M, N)` Möbius coefficients. This is the core primitive; the other tools are built on it.

`find_optimal_trade` returns the closed-form optimal input, expected output, profit, and a profitability flag for a cyclic path. Optionally accepts a `max_input` cap for liquidity or risk constraints.

`benchmark_solver` runs both the closed form and a reference ternary search on the same input and returns timings, answers, and the speedup ratio. The ternary search converges to effectively identical answers (relative error below 1e-30 with default settings), just much more slowly.

## Quick start

The server runs over stdio and is intended for local use with Claude Desktop or another MCP client. There is no hosted endpoint and no authentication; this design choice is discussed in the section below.

```bash
git clone https://github.com/Alizerin-Jeff/mobius-mcp
cd mobius-mcp
uv sync
```

Add the server to your Claude Desktop config (typically `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows), replacing the path with wherever you cloned the repo:

```json
{
  "mcpServers": {
    "mobius-arbitrage": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/mobius-mcp", "mobius-server"]
    }
  }
}
```

`uv run --directory` tells uv where the project lives, so it uses the correct virtual environment regardless of where Claude Desktop launches from.

Restart Claude Desktop. You should see a tools indicator showing the four `mobius-arbitrage` tools available.

A reasonable first prompt:

> Show me the example pools, then run `find_optimal_trade` on the profitable two-hop case and explain what the result means.

A reasonable second prompt:

> Now run `benchmark_solver` on the same pools and tell me the speedup ratio.

## Pool input format

Every tool that accepts pool data uses the same schema:

```json
[
  { "reserve_in": "1000000000000",  "reserve_out": "5000000000",     "fee_bps": 25 },
  { "reserve_in": "5000000000",     "reserve_out": "1050000000000",  "fee_bps": 25 }
]
```

Reserves are passed as strings to remain bigint-safe; Solana pool reserves routinely exceed `Number.MAX_SAFE_INTEGER` and compose multiplicatively across hops. Fees are integer basis points (25 = 0.25%, 30 = 0.30%).

Path is implicit in array order. Pool `i`'s output token must be pool `i+1`'s input token, and the path must close into a cycle (last pool's output token equals first pool's input token). The server does not validate either constraint; misordered or non-cyclic paths produce mathematically valid but economically meaningless results. Token-continuity is the caller's contract.

## Sample output

The included `smoke_test.py` exercises every tool's underlying function. From the profitable 2-hop case (USDC → SOL → USDC, 5% mispricing, 0.25% fees on both legs):

```
find_optimal_trade:
  optimal_input:    11108290829.4365...     (~$11,108 at 6 decimals)
  expected_output:  11354154395.0138...
  profit:           245863565.5773...       (~$245.86)
  is_profitable:    true

benchmark_solver (3-hop case):
  closed_form_micros:     38
  binary_search_micros:   1546
  binary_search_iters:    175
  speedup_ratio:          40.7x
  answers_agree:          true
  relative_error:         8.9e-49
```

The 40.7x figure is for the search step in isolation. A production numerical solver would also need a bracketing or doubling phase to find the search interval, which the closed form skips entirely; the practical speedup is somewhat larger.

## Architecture

The server is intentionally minimal. Four files, no infrastructure, no live data.

```
src/mobius/
  math.py        Möbius composition + closed-form solver. Pure functions, no I/O.
  examples.py    Canonical example payloads with expected outcomes.
  benchmark.py   Reference ternary search and timing comparison.
  server.py      FastMCP wiring. Each tool is a thin wrapper around math.py.
```

The math module has no transport coupling. An HTTP variant could be added in an afternoon if needed; the choice to ship stdio-only is discussed below.

Reserves and Möbius coefficients are kept as strings end-to-end and parsed to `decimal.Decimal` (50-digit precision) only inside the math module. Fifty digits is overkill for any real pool, but it's cheap and removes any concern about precision artifacts at depth. Production code would use 28.

## Design choices worth explaining

A few decisions that shape the project:

**Stateless math, no live data.** Every tool takes the pool array in the request. The server never fetches from an RPC, never queries Birdeye or Jupiter, never holds per-user state. This makes the project self-contained, reproducible by any reviewer who clones it, and keeps the focus on the math rather than on data plumbing. A separate CLI or notebook could pair the math module with live pool data for exploration; that's a different artifact from this one.

**Cycles only.** The solver assumes a closed cycle (output token equals input token), because profit is only well-defined in one denomination on a cycle. Non-cyclic paths require an external price for the destination token, which would couple the server to a data source. Out of scope here; documented as future work.

**No authentication, no rate limiting, no hosting.** This is a math primitive, not a multi-tenant service. There's no user data to authorize and no edge to protect. Adding OAuth or JWT to a stateless math endpoint would be auth theater. Bearer-token plus rate-limit middleware would be reasonable if this were hosted, but it's not, because a stdio server clones-and-runs in one command and has zero ops surface. If the project ever does need an HTTP variant, the math module is transport-agnostic and the auth layer can be added without touching the solver.

**Token-continuity is unvalidated.** The schema is `(reserve_in, reserve_out, fee_bps)` with no token identifiers. Adding token addresses for validation would expand the schema for a constraint the caller is already responsible for getting right. The caller's contract is documented loudly in every tool's docstring.

**Ternary search rather than binary search for the benchmark.** Profit on the feasible region is concave (single peak), so unimodal optimization is the right baseline. The Medium post uses "binary search" colloquially to refer to the iterative numerical approach; ternary search is the technically correct comparison and what the production code would use.

## What this isn't

It isn't an arbitrage execution engine. It isn't a path-finder over a pool graph. It isn't a market data service. Those are all interesting projects, and they all build on top of this one, but the deliberate scope here is the solver itself: a closed-form mathematical primitive, made queryable.

## Future work

Three directions worth flagging:

**CLMM and concentrated liquidity.** The composition recurrence here assumes constant-product (`x · y = k`) pools. CLMM pools (Uniswap V3, Orca Whirlpools, Meteora DLMM) are piecewise-CPMM within a tick range; the closed form generalizes but the bookkeeping is more involved. Treating CLMM pools as CPMM in the active range is a common approximation and would extend this server to those venues.

**Live data integration.** A separate package or CLI could pair the math module with Birdeye/Jupiter pool data for exploratory use. Keeping that separate from the MCP server preserves the stateless-primitive design.

**Privacy-preserving computation.** A homomorphic encryption layer would let callers submit encrypted pool data and receive encrypted optimal-input answers without the server learning the path or the reserves. The math is well-suited to FHE: rational functions over fixed-size coefficient vectors. This is a serious project on its own, mentioned here as a thread worth pulling.

## License

MIT.

## About

Built as a portfolio piece by [Jeffrey Hartigan](https://github.com/Alizerin-Jeff). Related work: [analytic-arbitrage](https://github.com/Alizerin-Jeff/analytic-arbitrage) (the underlying research) and [Stellaris](https://github.com/Alizerin-Jeff) (production Solana market-making platform).
