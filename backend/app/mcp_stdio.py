"""Stdio MCP Server Entrypoint (`python -m app.mcp_stdio`) for Claude Desktop, Cursor & IDE Agents."""

from __future__ import annotations

import asyncio
import json
import sys

from app.clients.cache import SqliteEvidenceCache
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import SolanaForensicRpc
from app.config import VeritasSettings
from app.mcp_server import VeritasMcpDispatcher


async def _stdio_loop() -> None:
    settings = VeritasSettings.from_env()
    cache = SqliteEvidenceCache(settings.sqlite_path, default_ttl=settings.cache_ttl_sec)
    cg = CoinGeckoForensicGateway(settings, cache)
    solana = SolanaForensicRpc(settings.solana_rpc_url, cache)
    dispatcher = VeritasMcpDispatcher(cg, solana)

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Invalid JSON: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue

        resp = await dispatcher.handle_rpc(req)
        if req.get("id") is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(_stdio_loop())
