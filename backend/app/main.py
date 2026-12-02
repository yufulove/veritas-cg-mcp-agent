"""FastAPI Application + HTTP MCP Server + Solana Actions for VeritasMCP (Port 8091)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.investigator import run_forensic_investigation
from app.agent.treasury_runway import run_treasury_runway_agent
from app.clients.cache import SqliteEvidenceCache
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import SolanaForensicRpc
from app.config import VeritasSettings
from app.mcp_server import MCP_TOOLS_MANIFEST, VeritasMcpDispatcher
from app.schemas import ForensicPoolSnapshot, InvestigationDossier, TreasuryRunwayDossier

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("veritas.main")

SOLANA_ACTION_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, Accept-Encoding, X-Action-Version, X-Blockchain-Ids",
    "X-Action-Version": "2.2.1",
    "X-Blockchain-Ids": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
}


def create_app(
    cg_override: CoinGeckoForensicGateway | None = None,
    solana_override: SolanaForensicRpc | None = None,
) -> FastAPI:
    settings = VeritasSettings.from_env()
    cache = SqliteEvidenceCache(settings.sqlite_path, default_ttl=settings.cache_ttl_sec)
    cg = cg_override or CoinGeckoForensicGateway(settings, cache)
    solana = solana_override or SolanaForensicRpc(settings.solana_rpc_url, cache)
    mcp_dispatcher = VeritasMcpDispatcher(cg, solana)

    app = FastAPI(
        title="VeritasMCP — Grounded Solana Forensic AI Agent & Multisig Runway Monitor",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "agent": "VeritasMCP",
            "data_source": cg.source_label,
            "mcp_tools_count": len(MCP_TOOLS_MANIFEST),
            "coingecko_attribution": "Powered by CoinGecko API",
        }

    @app.post("/mcp")
    async def mcp_jsonrpc_endpoint(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Malformed JSON-RPC payload: {exc}") from exc
        resp = await mcp_dispatcher.handle_rpc(body)
        return JSONResponse(content=resp)

    @app.get("/api/mcp/tools")
    async def list_mcp_tools() -> dict[str, Any]:
        return {"protocolVersion": "2024-11-05", "tools": MCP_TOOLS_MANIFEST}

    @app.get("/api/agent/pools", response_model=list[ForensicPoolSnapshot])
    async def discover_pools(
        q: str | None = Query(default=None, description="Optional pool/token search query"),
        limit: int = Query(default=12, ge=1, le=25),
    ) -> list[ForensicPoolSnapshot]:
        try:
            return await cg.discover_pools(query=q, limit=limit)
        except Exception as exc:
            logger.error("Pool discovery failed: %s", exc)
            raise HTTPException(status_code=502, detail=f"CoinGecko discovery error: {exc}") from exc

    @app.get("/api/agent/investigate/{pool_address}", response_model=InvestigationDossier)
    async def investigate_pool(pool_address: str) -> InvestigationDossier:
        try:
            return await run_forensic_investigation(pool_address.strip(), cg, solana)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            logger.error("Forensic investigation failed for %s: %s", pool_address, exc)
            raise HTTPException(status_code=502, detail=f"Investigation error: {exc}") from exc

    @app.get("/api/agent/treasury-runway", response_model=TreasuryRunwayDossier)
    async def treasury_runway(
        wallet: str = Query(..., min_length=32, max_length=48, description="Solana Base58 treasury/multisig address"),
        monthly_burn_usd: float = Query(default=25000.0, ge=100.0, le=10_000_000.0),
    ) -> TreasuryRunwayDossier:
        try:
            return await run_treasury_runway_agent(wallet.strip(), monthly_burn_usd, cg, solana)
        except Exception as exc:
            logger.error("Treasury runway monitor failed for %s: %s", wallet, exc)
            raise HTTPException(status_code=502, detail=f"Treasury audit error: {exc}") from exc

    @app.get("/actions.json")
    async def solana_actions_manifest() -> JSONResponse:
        manifest = {
            "rules": [
                {"pathPattern": "/investigate/*", "apiPath": "/api/actions/investigate/*"},
                {"pathPattern": "/api/actions/**", "apiPath": "/api/actions/**"},
            ]
        }
        return JSONResponse(content=manifest, headers=SOLANA_ACTION_HEADERS)

    @app.get("/api/actions/investigate/{pool_address}")
    async def solana_blink_investigate(pool_address: str) -> JSONResponse:
        try:
            dossier = await run_forensic_investigation(pool_address.strip(), cg, solana)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        payload = {
            "type": "action",
            "icon": "https://static.coingecko.com/s/coingecko-logo-8903d34ce19ca4be1c81f0db30e924154750d208683fad7ae6f2ce06c76d0a56.png",
            "title": f"VeritasMCP Audit: {dossier.pool.pool_name} ({dossier.overall_conviction_score}/100)",
            "description": (
                f"{dossier.move_report.headline_verdict} | "
                f"Solana Mint Trust: {dossier.mint_audit.trust_score}/100 ({dossier.mint_audit.verdict_tier}) | "
                f"Grounded Citations: {dossier.grounding_check.verified_citations}/{dossier.grounding_check.total_citations_in_text} (100%)."
            ),
            "label": f"{dossier.action_recommendation}",
            "links": {
                "actions": [
                    {
                        "label": "Refresh Forensic Audit",
                        "href": f"/api/actions/investigate/{pool_address}",
                    }
                ]
            },
        }
        return JSONResponse(content=payload, headers=SOLANA_ACTION_HEADERS)

    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dist.exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str) -> FileResponse:
            candidate = frontend_dist / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
