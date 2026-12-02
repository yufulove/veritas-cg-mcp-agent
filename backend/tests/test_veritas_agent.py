"""Comprehensive Pytest TDD Suite for VeritasMCP (Zero Live Network Calls)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.evidence import EvidenceLedger
from app.agent.move_explainer import explain_price_movement
from app.agent.treasury_runway import compute_amm_exit_haircut_pct
from app.clients.cache import SqliteEvidenceCache
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import TOKEN_2022_PROGRAM, SolanaForensicRpc
from app.config import VeritasSettings
from app.main import create_app
from app.mcp_server import VeritasMcpDispatcher
from app.schemas import ForensicPoolSnapshot, MintForensicAudit, OhlcvCandle


def _make_sample_pool(
    *,
    reserve_usd: float = 180_000.0,
    vol_24h: float = 420_000.0,
    pchg_24h: float = 18.5,
    buys_24h: int = 840,
    sells_24h: int = 410,
) -> ForensicPoolSnapshot:
    return ForensicPoolSnapshot(
        pool_address="PoolSol111111111111111111111111111111111111",
        pool_name="AIX / SOL",
        dex_id="raydium",
        base_symbol="AIX",
        quote_symbol="SOL",
        base_mint="MintAIX111111111111111111111111111111111111",
        quote_mint="So11111111111111111111111111111111111111112",
        price_usd=0.0425,
        fdv_usd=4_250_000.0,
        reserve_usd=reserve_usd,
        volume_h1_usd=35_000.0,
        volume_h24_usd=vol_24h,
        price_change_m5_pct=1.2,
        price_change_h1_pct=4.8,
        price_change_h6_pct=11.0,
        price_change_h24_pct=pchg_24h,
        buys_h1=95,
        sells_h1=40,
        buys_h24=buys_24h,
        sells_h24=sells_24h,
        pool_created_at="2026-11-20T00:00:00Z",
        source_endpoint="/onchain/networks/solana/pools/PoolSol111111111111111111111111111111111111",
    )


def _make_candles(n: int = 24, spike_last: bool = True) -> list[OhlcvCandle]:
    bars: list[OhlcvCandle] = []
    price = 0.035
    for idx in range(n):
        nxt = price * (1.005 if idx % 2 == 0 else 0.997)
        if spike_last and idx == n - 1:
            nxt = price * 1.14
        high = max(price, nxt) * 1.02
        low = min(price, nxt) * 0.99
        bars.append(
            OhlcvCandle(
                timestamp=1764600000 + idx * 3600,
                open=price,
                high=high,
                low=low,
                close=nxt,
                volume=12_000.0 + idx * 500.0,
            )
        )
        price = nxt
    return bars


class StubCoinGeckoGateway(CoinGeckoForensicGateway):
    def __init__(self, tmp_path: Path) -> None:
        settings = VeritasSettings(
            coingecko_api_key="",
            coingecko_api_tier="demo",
            coingecko_mcp_url="https://mcp.pro-api.coingecko.com/mcp",
            solana_rpc_url="https://solana-rpc.publicnode.com",
            cache_ttl_sec=60,
            sqlite_path=tmp_path / "test.db",
        )
        super().__init__(settings, SqliteEvidenceCache(tmp_path / "test.db"))

    async def discover_pools(self, query: str | None = None, limit: int = 12) -> list[ForensicPoolSnapshot]:
        return [_make_sample_pool()][:limit]

    async def get_pool_snapshot(self, pool_address: str) -> ForensicPoolSnapshot:
        if pool_address == "missing":
            raise ValueError("Pool missing not found")
        return _make_sample_pool()

    async def get_pool_ohlcv(self, pool_address: str, limit: int = 48) -> tuple[list[OhlcvCandle], str]:
        return _make_candles(24), f"/onchain/networks/solana/pools/{pool_address}/ohlcv/hour"

    async def get_token_deepest_pool(self, mint_address: str) -> ForensicPoolSnapshot | None:
        if "SOL" in mint_address or mint_address.startswith("So111"):
            p = _make_sample_pool(reserve_usd=30_000_000.0)
            return p.model_copy(update={"base_symbol": "SOL", "price_usd": 190.0})
        return _make_sample_pool(reserve_usd=40_000.0)


class StubSolanaRpc(SolanaForensicRpc):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__("https://solana-rpc.publicnode.com", SqliteEvidenceCache(tmp_path / "sol.db"))

    async def audit_mint(self, mint_address: str) -> MintForensicAudit:
        return MintForensicAudit(
            mint_address=mint_address,
            program_owner="TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            token_standard="SPL_TOKEN",
            decimals=6,
            supply_ui=100_000_000.0,
            mint_authority_revoked=True,
            freeze_authority_revoked=True,
            transfer_fee_bps=0,
            top5_whale_pct=14.2,
            top10_whale_pct=21.5,
            trust_score=92.0,
            verdict_tier="INSTITUTIONAL_SAFE",
            flags=["Mint authority permanently revoked on-chain.", "Freeze authority permanently revoked on-chain."],
        )

    async def get_treasury_balances(self, wallet_address: str) -> tuple[float, list[dict[str, Any]]]:
        return 250.0, [
            {"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "ui_amount": 30_000.0, "decimals": 6},
            {"mint": "MintAIX111111111111111111111111111111111111", "ui_amount": 400_000.0, "decimals": 6},
        ]


def test_should_verify_100_percent_grounded_citations() -> None:
    ledger = EvidenceLedger()
    c1 = ledger.record("CoinGecko_API", "/pools/1", "price_usd", 1.25, "$1.25")
    c2 = ledger.record("Solana_Mainnet_RPC", "getAccountInfo", "mintAuthority", True, "REVOKED")
    res = ledger.verify_texts([f"Token trades at $1.25 [{c1}] with mint authority REVOKED [{c2}]."])
    assert res.zero_hallucination_passed is True
    assert res.grounding_score_pct == 100.0
    assert res.unresolved_citations == []
    assert len(ledger.entries[0].sha256_proof) == 16


def test_should_flag_ungrounded_hallucinated_citation_tag() -> None:
    ledger = EvidenceLedger()
    c1 = ledger.record("CoinGecko_API", "/pools/1", "price_usd", 1.25, "$1.25")
    res = ledger.verify_texts([f"Valid claim [{c1}], invented claim [EV-99]."])
    assert res.zero_hallucination_passed is False
    assert res.unresolved_citations == ["EV-99"]
    assert res.grounding_score_pct == 50.0


def test_should_fail_grounding_when_text_contains_zero_citations() -> None:
    ledger = EvidenceLedger()
    res = ledger.verify_texts(["Completely uncited paragraph with numbers."])
    assert res.zero_hallucination_passed is False
    assert res.total_citations_in_text == 0


def test_should_classify_organic_accumulation_and_sum_driver_weights_to_100() -> None:
    ledger = EvidenceLedger()
    pool = _make_sample_pool(reserve_usd=220_000.0, vol_24h=380_000.0, pchg_24h=16.4, buys_24h=900, sells_24h=350)
    report, cids = explain_price_movement(pool, _make_candles(24), "/ohlcv", ledger)
    assert report.regime == "ORGANIC_ACCUMULATION"
    assert len(cids) == 6
    total_weight = round(sum(d.impact_weight_pct for d in report.drivers), 1)
    assert abs(total_weight - 100.0) <= 0.2
    assert report.volatility_zscore > 1.0


def test_should_detect_thin_pool_squeeze_and_liquidity_drain() -> None:
    ledger = EvidenceLedger()
    squeeze_pool = _make_sample_pool(reserve_usd=8_000.0, pchg_24h=45.0)
    rep_up, _ = explain_price_movement(squeeze_pool, _make_candles(10), "/ohlcv", ledger)
    assert rep_up.regime == "THIN_POOL_SQUEEZE"

    drain_pool = _make_sample_pool(reserve_usd=6_500.0, pchg_24h=-32.0)
    rep_dn, _ = explain_price_movement(drain_pool, _make_candles(10, spike_last=False), "/ohlcv", ledger)
    assert rep_dn.regime == "LIQUIDITY_DRAIN_WARNING"


def test_should_compute_nonlinear_amm_exit_haircut_monotonically() -> None:
    h_small = compute_amm_exit_haircut_pct(500.0, 200_000.0)
    h_large = compute_amm_exit_haircut_pct(50_000.0, 200_000.0)
    h_empty = compute_amm_exit_haircut_pct(5_000.0, 0.0)
    assert 0.0 < h_small < h_large < 95.0
    assert h_empty == 85.0
    assert compute_amm_exit_haircut_pct(0.0, 100_000.0) == 0.0


@pytest.mark.anyio
async def test_should_audit_token_2022_mint_with_transfer_fee_and_active_authorities(tmp_path: Path) -> None:
    class MockRpc(SolanaForensicRpc):
        async def rpc_call(self, method: str, params: list[Any], ttl: int = 240) -> Any:
            if method == "getAccountInfo":
                return {
                    "value": {
                        "owner": TOKEN_2022_PROGRAM,
                        "data": {
                            "parsed": {
                                "info": {
                                    "decimals": 6,
                                    "supply": "1000000000000",
                                    "mintAuthority": "CreatorAuth1111",
                                    "freezeAuthority": None,
                                    "extensions": [
                                        {
                                            "extension": "transferFeeConfig",
                                            "state": {"newerTransferFee": {"transferFeeBasisPoints": 500}},
                                        }
                                    ],
                                }
                            }
                        },
                    }
                }
            return {"value": [{"uiAmount": 600_000.0}]}

    rpc = MockRpc("https://solana-rpc.publicnode.com", SqliteEvidenceCache(tmp_path / "m.db"))
    audit = await rpc.audit_mint("Token2022Mint111111111111111111111111111111")
    assert audit.token_standard == "TOKEN_2022"
    assert audit.mint_authority_revoked is False
    assert audit.freeze_authority_revoked is True
    assert audit.transfer_fee_bps == 500
    assert audit.verdict_tier == "HIGH_RUG_RISK"


@pytest.mark.anyio
async def test_should_support_mcp_jsonrpc_initialize_tools_list_and_call(tmp_path: Path) -> None:
    dispatcher = VeritasMcpDispatcher(StubCoinGeckoGateway(tmp_path), StubSolanaRpc(tmp_path))

    init_resp = await dispatcher.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"

    list_resp = await dispatcher.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    assert "veritas_investigate_pool" in tool_names
    assert "veritas_monitor_dao_runway" in tool_names

    call_resp = await dispatcher.handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "veritas_investigate_pool",
                "arguments": {"pool_address": "PoolSol111111111111111111111111111111111111"},
            },
        }
    )
    assert call_resp["result"]["isError"] is False
    dossier_json = json.loads(call_resp["result"]["content"][0]["text"])
    assert dossier_json["grounding_check"]["zero_hallucination_passed"] is True
    assert dossier_json["grounding_check"]["grounding_score_pct"] == 100.0


def test_fastapi_endpoints_investigate_treasury_mcp_and_solana_blink(tmp_path: Path) -> None:
    app = create_app(StubCoinGeckoGateway(tmp_path), StubSolanaRpc(tmp_path))
    client = TestClient(app)

    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["mcp_tools_count"] == 4

    inv = client.get("/api/agent/investigate/PoolSol111111111111111111111111111111111111")
    assert inv.status_code == 200
    body = inv.json()
    assert body["grounding_check"]["zero_hallucination_passed"] is True
    assert len(body["tool_traces"]) == 4

    not_found = client.get("/api/agent/investigate/missing")
    assert not_found.status_code == 404

    runway = client.get(
        "/api/agent/treasury-runway",
        params={"wallet": "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1", "monthly_burn_usd": 15000},
    )
    assert runway.status_code == 200
    r_data = runway.json()
    assert r_data["grounding_check"]["zero_hallucination_passed"] is True
    assert r_data["base_runway_months"] > r_data["severe_crash_runway_months"]

    blink = client.get("/api/actions/investigate/PoolSol111111111111111111111111111111111111")
    assert blink.status_code == 200
    assert blink.headers["X-Action-Version"] == "2.2.1"
    assert "VeritasMCP Audit" in blink.json()["title"]
