#!/usr/bin/env python3
"""Local test client for the AgentPay Markets MCP server (stdio).

Spawns `server.py`, runs initialize -> tools/list -> tools/call for each
tool with NO payment, and prints the results. No funds move: every call
is unpaid, so the server must answer with 402 terms (crypto) or a
not-deployed-yet error (stocks/memecoin/fear-greed) — never a price.

Usage: python3 test_mcp.py [--server path/to/server.py]
"""
import json
import subprocess
import sys

SERVER = sys.argv[sys.argv.index("--server") + 1] if "--server" in sys.argv else "server.py"


def rpc(proc, method, params=None, req_id=1):
    msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        msg["params"] = params
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("server closed stdout (crashed?)")
    return json.loads(line)


def main():
    proc = subprocess.Popen(
        [sys.executable, SERVER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        print("== initialize ==")
        r = rpc(proc, "initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test-client", "version": "0.1.0"},
        })
        print(json.dumps(r["result"], indent=2))
        assert r["result"]["serverInfo"]["name"] == "agentpay-markets-mcp"

        # notification: no reply expected, so send it raw and move on
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()

        print("\n== tools/list ==")
        r = rpc(proc, "tools/list", {}, 2)
        tools = r["result"]["tools"]
        print("tools:", [t["name"] for t in tools])
        assert {t["name"] for t in tools} == {
            "get_crypto_price", "get_stock_price", "get_top_memecoin", "get_fear_greed"
        }, "expected 4 tools"
        for t in tools:
            assert t.get("description"), "tool %s has no description" % t["name"]
            assert t["inputSchema"]["type"] == "object"

        print("\n== tools/call get_crypto_price BTC (NO payment) ==")
        r = rpc(proc, "tools/call", {"name": "get_crypto_price", "arguments": {"symbol": "BTC"}}, 3)
        text = r["result"]["content"][0]["text"]
        print(text)
        data = json.loads(text)
        assert data["payment_required"] is True, "expected 402 terms, got data!"
        # No actual price value at top level (the raw 402 legitimately
        # contains "price_usd" inside its output *schema* description).
        assert "price_usd" not in data, "a price leaked without payment!"
        assert data["accepts"][0]["amount_usdc"] == 0.002
        assert data["accepts"][0]["payTo"] in (
            "wSUN3w2Jj4daKDtejoS9Xj5z81HeoWZznJvEFeJhkVu",
            "0x5101fcdb7f9b13674b582a0ea622652783121873",
        )

        print("\n== tools/call get_crypto_price with BOGUS payment ==")
        r = rpc(proc, "tools/call", {
            "name": "get_crypto_price",
            "arguments": {"symbol": "BTC", "payment_payload": "e30K bogus payload", "payment_version": "v1"},
        }, 4)
        text = r["result"]["content"][0]["text"]
        print(text[:1500])
        data = json.loads(text)
        assert data.get("payment_required") is True, "bogus payment must still yield 402 terms"
        assert "price_usd" not in data, "a price leaked on a bogus payment!"

        for name, args in [
            ("get_stock_price", {"symbol": "AAPL"}),
            ("get_top_memecoin", {}),
            ("get_fear_greed", {}),
        ]:
            print("\n== tools/call %s (NO payment) ==" % name)
            r = rpc(proc, "tools/call", {"name": name, "arguments": args}, 5)
            text = r["result"]["content"][0]["text"]
            print(text[:1200])
            data = json.loads(text)
            # Endpoint not deployed yet -> honest 404 error, OR (once live)
            # 402 terms. Either way: no invented data.
            assert data.get("available") is False or data.get("payment_required") is True

        print("\n== tools/call unknown tool ==")
        r = rpc(proc, "tools/call", {"name": "nope", "arguments": {}}, 6)
        assert "error" in r, "unknown tool must error"
        print("OK:", r["error"]["message"])

        print("\nALL LOCAL TESTS PASSED — no funds moved, no price ever returned without payment.")
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)
        err = proc.stderr.read()
        if err.strip():
            print("\n-- server stderr --\n" + err)


if __name__ == "__main__":
    main()
