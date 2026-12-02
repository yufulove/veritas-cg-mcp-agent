"""Model Context Protocol (MCP) JSON-RPC 2.0 Server Implementation for VeritasMCP."""

from __future__ import annotations

import json
from typing import Any

from app.agent.investigator import run_forensic_investigation
from app.agent.treasury_runway import run_treasury_runway_agent
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import SolanaForensicRpc

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS_MANIFEST: list[dict[str, Any]] = [
    {
        "name": "coingecko_discover_solana_pools",
        "description": (
            "Discover trending or searched Solana long-tail DEX pools and tokenized RWAs "
            "via CoinGecko Onchain API with live USD reserves and 24h orderflow."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional search query (e.g., 'PAXG', 'BONK', or mint address). Leave empty for trending.",
                },
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 25},
            },
        },
    },
    {
        "name": "veritas_investigate_pool",
        "description": (
            "Run a grounded 4-step forensic investigation and 'Why Did It Move?' price attribution "
            "on a Solana DEX pool, returning SHA-256 evidence citations and zero-hallucination verification."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pool_address": {"type": "string", "description": "Solana pool address on CoinGecko Onchain API."}
            },
            "required": ["pool_address"],
        },
    },
    {
        "name": "solana_forensic_mint_audit",
        "description": (
            "Inspect a Solana SPL or Token-2022 mint directly on Solana Mainnet JSON-RPC for "
            "mintAuthority, freezeAuthority, transferFeeConfig tax, and Top-10 holder concentration."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint_address": {"type": "string", "description": "Base58 Solana SPL or Token-2022 mint address."}
            },
            "required": ["mint_address"],
        },
    },
    {
        "name": "veritas_monitor_dao_runway",
        "description": (
            "Audit a Solana DAO or Squads multisig wallet across live Solana RPC balances and CoinGecko "
            "pool depth to compute AMM-haircut-adjusted USD runway under Base, -35% Bear, and -60% Crash shocks."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "wallet_address": {"type": "string", "description": "Base58 Solana wallet or multisig treasury address."},
                "monthly_burn_usd": {"type": "number", "default": 25000.0, "minimum": 100.0},
            },
            "required": ["wallet_address"],
        },
    },
]


class VeritasMcpDispatcher:
    """Handles MCP JSON-RPC 2.0 requests (`initialize`, `tools/list`, `tools/call`)."""

    def __init__(self, cg: CoinGeckoForensicGateway, solana: SolanaForensicRpc) -> None:
        self.cg = cg
        self.solana = solana

    async def handle_rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") or {}

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {
                            "name": "veritas-coingecko-solana-mcp",
                            "version": "1.0.0",
                        },
                    },
                }

            if method == "notifications/initialized":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            if method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": MCP_TOOLS_MANIFEST},
                }

            if method == "tools/call":
                name = str(params.get("name") or "")
                args = params.get("arguments") or {}
                tool_data = await self._invoke_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(tool_data, indent=2),
                            }
                        ],
                        "isError": False,
                    },
                }

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    async def _invoke_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name == "coingecko_discover_solana_pools":
            pools = await self.cg.discover_pools(
                query=args.get("query"),
                limit=int(args.get("limit") or 10),
            )
            return [p.model_dump() for p in pools]

        if name == "veritas_investigate_pool":
            pool_addr = str(args.get("pool_address") or "").strip()
            if not pool_addr:
                raise ValueError("pool_address is required")
            dossier = await run_forensic_investigation(pool_addr, self.cg, self.solana)
            return dossier.model_dump()

        if name == "solana_forensic_mint_audit":
            mint_addr = str(args.get("mint_address") or "").strip()
            if not mint_addr:
                raise ValueError("mint_address is required")
            audit = await self.solana.audit_mint(mint_addr)
            return audit.model_dump()

        if name == "veritas_monitor_dao_runway":
            wallet = str(args.get("wallet_address") or "").strip()
            if not wallet:
                raise ValueError("wallet_address is required")
            burn = float(args.get("monthly_burn_usd") or 25000.0)
            runway = await run_treasury_runway_agent(wallet, burn, self.cg, self.solana)
            return runway.model_dump()

        raise ValueError(f"Unknown MCP tool: {name}")
