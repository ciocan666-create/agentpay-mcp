<!-- mcp-name: io.github.ciocan666-create/agentpay-markets-mcp -->
<!-- The line above is the MCP Registry ownership marker for the PyPI
     package route: the registry checks that the package README contains
     `mcp-name: <server-name>`. Do not delete it. -->

# AgentPay Markets — MCP Server

An MCP server that gives AI agents live market data from
[AgentPay Markets](https://agentpay-x402-solana.onrender.com) — crypto
prices, US stocks, top memecoin and the Fear & Greed index, all live
since 2026-12-12 13:40 CET.

- **Transport:** MCP over stdio (default); minimal Streamable HTTP with
  `--http` (`POST /mcp`, `GET /health`).
- **Runtime:** Python 3.9+, **standard library only** — no pip installs.
- **Tools:** `get_crypto_price`, `get_stock_price`, `get_top_memecoin`,
  `get_fear_greed`.

## Payment model — read this first

Every AgentPay query costs **0.002 USDC**, paid in USDC on **Solana or
Base** (buyer's choice) via the **x402 protocol**. The **calling agent
pays** — this MCP server holds no wallet, no private key and no funds,
and it never pays for a query itself.

How a paid call works:

1. Call a tool with only its data arguments (e.g. `{"symbol": "BTC"}`).
   The server calls the AgentPay endpoint without payment and gets
   HTTP 402. It returns the **live 402 payment terms verbatim**:
   amount (2000 base units = 0.002 USDC), the two `accepts` entries
   (Base USDC → `0x5101fcdb7f9b13674b582a0ea622652783121873`, asset
   `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`; Solana USDC →
   `wSUN3w2Jj4daKDtejoS9Xj5z81HeoWZznJvEFeJhkVu`, asset
   `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v`), the PayAI
   facilitator URL, and how-to-pay instructions. **No price is returned
   on this call — ever.**
2. The calling agent builds and signs the payment with **its own
   wallet**, using any standard x402 client library (`x402-fetch`,
   `@coinbase/x402`, PayAI client SDK) from those terms: on Solana an
   SPL `transferChecked` to `payTo`; on Base an EIP-3009
   `transferWithAuthorization` to `payTo`. The facilitator pays the gas,
   so the buyer needs USDC only.
3. Call the same tool again with `payment_payload` set to the
   base64-encoded x402 payment payload (and `payment_version`: `"v1"`
   for the `X-PAYMENT` header, `"v2"` for `PAYMENT-SIGNATURE`). The
   server forwards it to AgentPay, which verifies + settles it through
   the PayAI facilitator and returns the live data. A rejected payment
   returns the 402 terms again with the facilitator's reason — a
   rejected payment is not charged.

Prices are **not hard-coded** in this server: whatever the live 402
response says is what the tool reports. The upstream team states
0.002 USDC per query for all four endpoints; the 402 is authoritative
at call time.

### Why not "the operator pays" (option a)?

The alternative was a mode where the MCP server's operator funds every
call from their own wallet. That was **deliberately not implemented**:
it would require the operator's wallet keypair inside the server, and a
public MCP server that silently spends its operator's money on every
caller's query is a bad design (and a bad business: the operator would
pay 0.002 USDC per stranger's query). If you run this server privately
for your own agents and want operator-funded calls, run the AgentPay
`buyer.py` client yourself instead — this server is built for the
caller-pays model, which is the honest one for a public listing.

## Live status (checked 2026-12-12)

| Tool | Upstream endpoint | Status |
|---|---|---|
| `get_crypto_price` | `GET /v1/crypto/price?symbol=BTC` | **Live** — returns 402 with both rails, 0.002 USDC |
| `get_stock_price` | `GET /v1/stocks/price?symbol=AAPL` | **Live** since 2026-12-12 13:40 CET — returns 402 with both rails, 0.002 USDC |
| `get_top_memecoin` | `GET /v1/memecoin/top` | **Live** since 2026-12-12 13:40 CET — returns 402 with both rails, 0.002 USDC |
| `get_fear_greed` | `GET /v1/market/fear-greed` | **Live** since 2026-12-12 13:40 CET — returns 402 with both rails, 0.002 USDC |

All four upstream endpoints are live (verified 2026-12-12 13:40 CET). The tools return the 402 payment terms first, then the live data once the calling agent pays.

Upstream facts (from the API's own `SPEC.md`, 2026-12-12): x402 v1+v2
dual-stack, PayAI facilitator (`https://facilitator.payai.network`),
0.002 USDC/query proven settled on Solana mainnet; the service is
listed on x402scan and on PayAPI Market (pending review).

## Install

Clone the repo:

```bash
git clone https://github.com/ciocan666-create/agentpay-mcp.git
cd agentpay-mcp
python3 test_mcp.py   # local self-test, no funds move
```

No dependencies: `python3 server.py` just works. Optional env vars:

- `AGENTPAY_BASE_URL` — AgentPay API base URL
  (default `https://agentpay-x402-solana.onrender.com`)
- `AGENTPAY_TIMEOUT` — HTTP timeout in seconds (default `20`)

### Claude Code (CLI)

```bash
claude mcp add agentpay-markets -- python3 /path/to/agentpay-mcp/server.py
```

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "agentpay-markets": {
      "command": "python3",
      "args": ["/path/to/agentpay-mcp/server.py"]
    }
  }
}
```

### Cursor (`.cursor/mcp.json` or Settings → MCP)

```json
{
  "mcpServers": {
    "agentpay-markets": {
      "command": "python3",
      "args": ["/path/to/agentpay-mcp/server.py"]
    }
  }
}
```

### Generic MCP client (stdio)

- Command: `python3`
- Args: `["/path/to/agentpay-mcp/server.py"]`
- Env (optional): `AGENTPAY_BASE_URL`

### HTTP transport (for remote clients / registries)

```bash
python3 server.py --http --port 8080
# POST JSON-RPC to http://localhost:8080/mcp
# GET  http://localhost:8080/health
```

This is a minimal Streamable HTTP implementation (plain JSON-RPC over
POST, no SSE streaming, no OAuth). It is enough for registry
verification probes and simple clients; it is **not yet deployed
anywhere public** — see "Publishing".

## Local tests

```bash
python3 test_mcp.py
```

What it checks (all against the **live** AgentPay API, no funds move):

1. `initialize` handshake + `tools/list` returns exactly the 4 tools,
   each with a description and input schema.
2. `get_crypto_price` with **no payment** → `payment_required: true`,
   both rails at 0.002 USDC, correct `payTo`/asset addresses, **no
   price value anywhere**.
3. `get_crypto_price` with a **bogus payment payload** → 402 terms
   again (facilitator rejects it), still no price.
4. `get_stock_price` / `get_top_memecoin` / `get_fear_greed` with no
   payment → `payment_required: true` (live API answers 402 with both
   rails), still no data.
5. Unknown tool → JSON-RPC error.

Result on 2026-12-12: **all tests passed**. The server also starts
cleanly with no credentials configured (it needs none).
## Files in this repo

| File | What it is |
|---|---|
| `server.py` | The MCP server (stdio + `--http`), stdlib only |
| `test_mcp.py` | Local test client (spawns the server, runs the checks above) |
| `README.md` | This file |
| `pyproject.toml` | Package metadata (PyPI route) + `[tool.smithery]` |
| `smithery.yaml` | Smithery manifest (stdio, no secrets) |
| `server.json` | MCP Registry metadata (PyPI package route, template — see below) |
| `requirements.txt` | Empty — stdlib only (kept so `pip install -r` is a no-op) |
| `.gitignore` | Keeps keys/keypairs out of the repo |

No key files, no wallets, no secrets are in this repo, and none ever
should be.

## Publishing — exact steps for the owner

The GitHub repo is published (public, all 8 files at the root).
What remains: **no PyPI package, no Smithery listing, no MCP
Registry entry exist yet**. Those need accounts in the owner's name,
which this agent must not create. The code and metadata are ready;
the owner runs the steps below.

### 0. Create the GitHub repo (prerequisite for everything)

1. On GitHub (account `ciocan666-create` — the account that already
   owns `agentpay-x402-solana`), create a **new public repository**
   named `agentpay-mcp`.
2. Push this folder to it:
   ```bash
   cd agentpay-mcp
   git init && git add . && git commit -m "AgentPay Markets MCP server v0.1.0"
   git branch -M main
   git remote add origin https://github.com/ciocan666-create/agentpay-mcp.git
   git push -u origin main
   ```
3. Sanity check: the repo must be public, and `smithery.yaml`,
   `server.json` and `pyproject.toml` must be at the repo root.

### 1. Smithery (https://smithery.ai)

What Smithery requires (checked 2026-12-12): a GitHub repo with a
`smithery.yaml` at the root; for Python, a `pyproject.toml` with a
`[tool.smithery]` section. Publishing is done with the owner's GitHub
account — either in the browser or with the Smithery CLI. No review
queue was found; Smithery's crawler verifies the server by sending a
real MCP `initialize` request.

**Option A — web UI (simplest):**

1. Go to https://smithery.ai/new and sign in with GitHub
   (`ciocan666-create`).
2. Paste the repo URL: `https://github.com/ciocan666-create/agentpay-mcp`
3. Smithery auto-reads `smithery.yaml` (stdio transport, optional
   `baseUrl` setting) — confirm the detected tools (4) and description.
4. Fill in the listing name/description/icon and click **Publish**.
5. Verify the listing at
   `https://smithery.ai/server/@ciocan666-create/agentpay-mcp`
   (exact slug shown after publishing).

**Option B — CLI:**

```bash
npm install -g smithery@latest   # requires Node.js 20+
smithery auth login               # GitHub OAuth in the browser
smithery mcp publish "https://github.com/ciocan666-create/agentpay-mcp" -n ciocan666-create/agentpay-mcp
```

Note: Smithery's stdio listings are installed by end users through
its UI; the server code runs on the user's machine. There is nothing
to host for the stdio listing. (A remote-URL listing would need the
HTTP transport deployed on public HTTPS first — not done; see §2.)

### 2. Official MCP Registry (https://registry.modelcontextprotocol.io)

What the registry requires (checked 2026-12-12, official quickstart):
the registry hosts **metadata only**, not code. For a package-based
server you must first publish the package to its public registry
(PyPI here), with an ownership marker proving you own it; then publish
`server.json` with the `mcp-publisher` CLI after GitHub login. The
registry is in **preview** (breaking changes possible). The prepared
`server.json` in this repo already uses the intended name
`io.github.ciocan666-create/agentpay-markets-mcp` and the PyPI package
`agentpay-markets-mcp` v0.1.0; its `description` is 81 chars (limit:
100).

Steps:

1. **Publish to PyPI** (needs a PyPI account in the owner's name):
   ```bash
   pip install build twine
   python3 -m build
   twine upload dist/*   # first time: creates the `agentpay-markets-mcp` project
   ```
   Verify: https://pypi.org/project/agentpay-markets-mcp/ — the
   package README (this file) already contains the required ownership
   marker `mcp-name: io.github.ciocan666-create/agentpay-markets-mcp`
   as an HTML comment at the top.
2. **Install `mcp-publisher`:**
   ```bash
   curl -L "https://github.com/modelcontextprotocol/registry/releases/latest/download/mcp-publisher_$(uname -s | tr '[:upper:]' '[:lower:]')_$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/').tar.gz" | tar xz mcp-publisher
   ```
   or `brew install mcp-publisher`.
3. **Log in with GitHub** (device flow — the name in `server.json`
   must start with `io.github.ciocan666-create/`, matching the login):
   ```bash
   mcp-publisher login github
   ```
4. **Validate, then publish** (from the repo root, where `server.json`
   lives):
   ```bash
   mcp-publisher validate
   mcp-publisher publish
   ```
5. **Verify:**
   ```bash
   curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.ciocan666-create/agentpay-markets-mcp"
   ```

**Remote-only alternative (not ready):** instead of a PyPI package,
`server.json` can list a `remotes` entry (`type: "streamable-http"`,
public HTTPS URL) and omit `packages`. That requires deploying
`server.py --http` on public hosting with TLS first (e.g. Render, as
for the API itself). Until that exists, the PyPI route above is the
way to publish.

## Honest limitations

- A public MCP server cannot honestly be "published" from this
  workspace alone: publishing needs the owner's GitHub account (repo +
  logins), a PyPI account for the registry route, and a Smithery
  account — none of which this agent creates. This repo delivers the
  code + metadata + exact steps instead.
- All four upstream endpoints are live since 2026-12-12 13:40 CET
  (see the status table above), so all four tools are fully useful
  once the calling agent pays.
- No end-to-end paid call has been tested through this MCP server
  (that would spend the caller's 0.002 USDC). The unpaid and bogus-
  payment paths are tested; the paid path is the standard x402 flow
  already proven end-to-end against the same API by `buyer.py`.
- The HTTP transport is minimal (no SSE streaming, no auth). Fine for
  probes and simple clients; not a production remote MCP host.
