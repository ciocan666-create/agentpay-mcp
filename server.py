#!/usr/bin/env python3
"""AgentPay Markets — MCP server (stdio + minimal Streamable HTTP).

A thin, free MCP wrapper around the paid AgentPay Markets x402 API
(https://agentpay-x402-solana.onrender.com).

What this server is:
  * It speaks the Model Context Protocol (MCP) over stdio (default) and,
    with --http, over a minimal Streamable HTTP endpoint (POST /mcp).
  * It exposes 4 tools that call AgentPay's paid market-data endpoints.

What this server is NOT / payment model (read this first):
  * This server holds NO wallet, NO private key and NO funds, and it
    never pays for a query itself.
  * Every AgentPay query costs 0.002 USDC (paid in USDC on Solana or on
    Base, buyer's choice) via the x402 protocol. The CALLING AGENT pays.
  * Flow: call a tool with no payment -> the tool returns the live 402
    payment terms (amount, payTo addresses, asset addresses, facilitator)
    plus instructions. The calling agent signs an x402 payment with its
    own wallet (any standard x402 client library does this from the 402
    response) and calls the same tool again with `payment_payload` set
    to the base64 x402 payment payload. The server forwards it to
    AgentPay, which verifies + settles it through the PayAI facilitator
    and returns the live data.
  * If no payment is supplied, the tool NEVER returns a price — it
    returns the payment terms only. No fake data is ever invented.
  * Operator-funded mode (server pays) is NOT implemented: it would
    require the operator's wallet key inside the server, which this
    project deliberately avoids. See README.md "Payment model".

Endpoints (live status checked 2026-12-12 13:40 CET — all four LIVE):
  * GET /v1/crypto/price?symbol=BTC   — LIVE (402, 0.002 USDC)
  * GET /v1/stocks/price?symbol=AAPL  — LIVE (402, 0.002 USDC)
  * GET /v1/memecoin/top              — LIVE (402, 0.002 USDC)
  * GET /v1/market/fear-greed         — LIVE (402, 0.002 USDC)

Prices are NOT hard-coded: whatever the live 402 response says is what
the tool reports. The API team states 0.002 USDC per query for the new
endpoints; the 402 is authoritative at call time.

Standard library only — no pip installs. Python 3.9+.

Usage:
  stdio (default):   python3 server.py
  HTTP transport:    python3 server.py --http --port 8080
                     POST JSON-RPC to http://localhost:8080/mcp
                     GET  http://localhost:8080/health

Env vars:
  AGENTPAY_BASE_URL   AgentPay API base URL
                      (default https://agentpay-x402-solana.onrender.com)
  AGENTPAY_TIMEOUT    HTTP timeout in seconds (default 20)
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.1.0"
SERVER_NAME = "agentpay-markets-mcp"
PROTOCOL_VERSION = "2025-03-26"

BASE_URL = os.environ.get(
    "AGENTPAY_BASE_URL", "https://agentpay-x402-solana.onrender.com"
).rstrip("/")
TIMEOUT = float(os.environ.get("AGENTPAY_TIMEOUT", "20"))

# (tool name, API path template, needs symbol)
TOOLS = {
    "get_crypto_price": {
        "path": "/v1/crypto/price?symbol={symbol}",
        "needs_symbol": True,
        "description": (
            "Get the LIVE price of a cryptocurrency (BTC, ETH, SOL, DOGE, "
            "XRP, ADA, ...) in USD, plus the 24h change, from AgentPay "
            "Markets. PAID DATA: each successful call costs 0.002 USDC, "
            "paid by YOU (the calling agent) in USDC on Solana or Base via "
            "x402 — this MCP server holds no wallet and never pays. "
            "First call with only `symbol`: returns the live 402 payment "
            "terms (amount, payTo, asset, facilitator) and how to pay. "
            "Then sign the payment with your own x402 wallet/client and "
            "call again with `payment_payload` set to the base64 x402 "
            "payment payload (v1: X-PAYMENT, v2: PAYMENT-SIGNATURE). "
            "Without payment you get terms only, never a price."
        ),
    },
    "get_stock_price": {
        "path": "/v1/stocks/price?symbol={symbol}",
        "needs_symbol": True,
        "description": (
            "Get the LIVE price of a stock (AAPL, MSFT, SPY, ...) in USD "
            "from AgentPay Markets. PAID DATA: each successful call costs "
            "0.002 USDC, paid by YOU (the calling agent) in USDC on "
            "Solana or Base via x402 — this MCP server holds no wallet "
            "and never pays. First call with only `symbol`: returns the "
            "live 402 payment terms and how to pay; then call again with "
            "`payment_payload` set to your signed base64 x402 payment "
            "payload. Without payment you get terms only, never a price."
        ),
    },
    "get_top_memecoin": {
        "path": "/v1/memecoin/top",
        "needs_symbol": False,
        "description": (
            "Get the top trending memecoin(s) right now from AgentPay "
            "Markets. PAID DATA: each successful call costs 0.002 USDC, "
            "paid by YOU (the calling agent) in USDC on Solana or Base "
            "via x402 — this MCP server holds no wallet and never pays. "
            "First call with no arguments: returns the live 402 payment "
            "terms and how to pay; then call again with "
            "`payment_payload` set to your signed base64 x402 payment "
            "payload. Without payment you get terms only, never data."
        ),
    },
    "get_fear_greed": {
        "path": "/v1/market/fear-greed",
        "needs_symbol": False,
        "description": (
            "Get the current crypto Fear & Greed index from AgentPay "
            "Markets. PAID DATA: each successful call costs 0.002 USDC, "
            "paid by YOU (the calling agent) in USDC on Solana or Base "
            "via x402 — this MCP server holds no wallet and never pays. "
            "First call with no arguments: returns the live 402 payment "
            "terms and how to pay; then call again with "
            "`payment_payload` set to your signed base64 x402 payment "
            "payload. Without payment you get terms only, never data."
        ),
    },
}

PAYMENT_ARG_SCHEMA = {
    "payment_payload": {
        "type": "string",
        "description": (
            "Optional. The base64-encoded x402 payment payload, signed "
            "with YOUR OWN wallet, built from the 402 terms returned by "
            "a previous call of this tool. v1: the X-PAYMENT payload. "
            "v2: the PAYMENT-SIGNATURE payload. Omit it to receive the "
            "payment terms instead of data."
        ),
    },
    "payment_version": {
        "type": "string",
        "enum": ["v1", "v2"],
        "default": "v1",
        "description": (
            "x402 protocol version of `payment_payload`: 'v1' sends it "
            "as the X-PAYMENT header, 'v2' as the PAYMENT-SIGNATURE "
            "header. Default 'v1'."
        ),
    },
}


def tool_definitions():
    """MCP tool definitions with input schemas."""
    defs = []
    for name, spec in TOOLS.items():
        props = dict(PAYMENT_ARG_SCHEMA)
        required = []
        if spec["needs_symbol"]:
            props["symbol"] = {
                "type": "string",
                "description": "Ticker symbol, e.g. BTC, ETH, SOL for crypto; AAPL, MSFT, SPY for stocks.",
            }
            required = ["symbol"]
        defs.append(
            {
                "name": name,
                "description": spec["description"],
                "inputSchema": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                    "additionalProperties": False,
                },
            }
        )
    return defs


# ---------------------------------------------------------------- API calls

def call_agentpay(path, payment_payload=None, payment_version="v1"):
    """Call one AgentPay endpoint. Returns (http_status, parsed_json_or_text).

    Never invents data: a 402 is returned verbatim, a 404 means the
    endpoint is not deployed yet.
    """
    url = BASE_URL + path
    req = urllib.request.Request(url, method="GET")
    if payment_payload:
        header = "X-PAYMENT" if payment_version == "v1" else "PAYMENT-SIGNATURE"
        req.add_header(header, payment_payload)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, {"raw_body": body}
    except Exception as e:  # network error, timeout, DNS...
        return 0, {"error": "network_error", "detail": str(e)}


def payment_terms_from_402(body402, path):
    """Extract the human- and machine-readable payment terms from a 402."""
    accepts = body402.get("accepts", []) if isinstance(body402, dict) else []
    terms = []
    for a in accepts:
        amount = a.get("maxAmountRequired") or a.get("amount")
        terms.append(
            {
                "network": a.get("network"),
                "amount_base_units": amount,
                "amount_usdc": (int(amount) / 1_000_000) if amount else None,
                "asset": a.get("asset"),
                "payTo": a.get("payTo"),
                "scheme": a.get("scheme"),
                "maxTimeoutSeconds": a.get("maxTimeoutSeconds"),
            }
        )
    return {
        "payment_required": True,
        "resource": BASE_URL + path,
        "x402Version": body402.get("x402Version") if isinstance(body402, dict) else None,
        "accepts": terms,
        "facilitator": "https://facilitator.payai.network",
        "how_to_pay": (
            "Build the payment with any standard x402 client library "
            "(x402-fetch, @coinbase/x402, or the PayAI client SDK) from "
            "these terms, using YOUR OWN wallet: on Solana, sign an SPL "
            "transferChecked of the amount above to `payTo`; on Base, "
            "sign an EIP-3009 transferWithAuthorization to `payTo`. "
            "Then call this same tool again with `payment_payload` set "
            "to the base64-encoded x402 payment payload and "
            "`payment_version` 'v1' (X-PAYMENT header) or 'v2' "
            "(PAYMENT-SIGNATURE header). The payment is valid for "
            "maxTimeoutSeconds (60 s) from the 402. No payment = no data."
        ),
        "note": (
            "This MCP server never sees your private key and never holds "
            "funds. The 0.002 USDC goes directly to the AgentPay Markets "
            "receiving address in `payTo`."
        ),
        "raw_402": body402,
    }
