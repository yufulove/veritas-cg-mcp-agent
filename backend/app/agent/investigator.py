"""Autonomous Multi-Step Forensic Due-Diligence Investigator with 100% Grounding Verification."""

from __future__ import annotations

import hashlib
import time

from app.agent.evidence import EvidenceLedger
from app.agent.move_explainer import explain_price_movement
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import SolanaForensicRpc
from app.schemas import AgentToolCallTrace, InvestigationDossier


async def run_forensic_investigation(
    pool_address: str,
    cg: CoinGeckoForensicGateway,
    solana: SolanaForensicRpc,
) -> InvestigationDossier:
    """Execute a deterministic 4-step MCP tool loop and verify zero-hallucination citations."""
    ledger = EvidenceLedger()
    traces: list[AgentToolCallTrace] = []

    # Step 1: Fetch pool snapshot via CoinGecko Onchain API
    t0 = time.perf_counter()
    pool = await cg.get_pool_snapshot(pool_address)
    step1_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    c_price = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.base_token_price_usd",
        round(pool.price_usd, 8),
        f"${pool.price_usd:,.6f}" if pool.price_usd < 1.0 else f"${pool.price_usd:,.2f}",
    )
    c_res = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.reserve_in_usd",
        round(pool.reserve_usd, 2),
        f"${pool.reserve_usd:,.0f}",
    )
    c_vol = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.volume_usd.h24",
        round(pool.volume_h24_usd, 2),
        f"${pool.volume_h24_usd:,.0f}",
    )
    traces.append(
        AgentToolCallTrace(
            step=1,
            tool_name="coingecko_pool_forensics",
            arguments={"network": "solana", "pool_address": pool_address},
            duration_ms=step1_ms,
            status="ok",
            citations_emitted=[c_price, c_res, c_vol],
            summary_output=f"Loaded {pool.pool_name} ({pool.dex_id}): TVL ${pool.reserve_usd:,.0f}, 24h Vol ${pool.volume_h24_usd:,.0f}.",
        )
    )

    # Step 2: Fetch multi-bar OHLCV & run quantitative "Why Did It Move?" attribution
    t1 = time.perf_counter()
    candles, ohlcv_ep = await cg.get_pool_ohlcv(pool_address, limit=48)
    move_report, move_cids = explain_price_movement(pool, candles, ohlcv_ep, ledger)
    step2_ms = round((time.perf_counter() - t1) * 1000.0, 1)
    traces.append(
        AgentToolCallTrace(
            step=2,
            tool_name="coingecko_explain_price_move",
            arguments={"pool_address": pool_address, "bars": len(candles)},
            duration_ms=step2_ms,
            status="ok",
            citations_emitted=move_cids,
            summary_output=f"Classified regime={move_report.regime} across {len(candles)} OHLCV candles (z={move_report.volatility_zscore:+.2f}σ).",
        )
    )

    # Step 3: Solana Mainnet JSON-RPC SPL / Token-2022 Mint & Whale Audit
    t2 = time.perf_counter()
    mint_audit = await solana.audit_mint(pool.base_mint)
    step3_ms = round((time.perf_counter() - t2) * 1000.0, 1)

    c_mint_auth = ledger.record(
        "Solana_Mainnet_RPC",
        "rpc:getAccountInfo(jsonParsed)",
        f"{pool.base_mint}.mintAuthorityRevoked",
        mint_audit.mint_authority_revoked,
        "REVOKED" if mint_audit.mint_authority_revoked else "ACTIVE (DILUTION RISK)",
    )
    c_freeze_auth = ledger.record(
        "Solana_Mainnet_RPC",
        "rpc:getAccountInfo(jsonParsed)",
        f"{pool.base_mint}.freezeAuthorityRevoked",
        mint_audit.freeze_authority_revoked,
        "REVOKED" if mint_audit.freeze_authority_revoked else "ACTIVE (FREEZE RISK)",
    )
    c_trust = ledger.record(
        "Solana_Mainnet_RPC",
        "rpc:audit_mint",
        f"{pool.base_mint}.trust_score",
        mint_audit.trust_score,
        f"{mint_audit.trust_score:.1f}/100 ({mint_audit.verdict_tier})",
    )
    traces.append(
        AgentToolCallTrace(
            step=3,
            tool_name="solana_forensic_mint_audit",
            arguments={"mint_address": pool.base_mint},
            duration_ms=step3_ms,
            status="ok",
            citations_emitted=[c_mint_auth, c_freeze_auth, c_trust],
            summary_output=(
                f"Audited {mint_audit.token_standard} mint {pool.base_mint[:8]}… -> "
                f"score {mint_audit.trust_score:.1f}/100 ({mint_audit.verdict_tier})."
            ),
        )
    )

    # Step 4: Synthesize grounded conviction score, guarded Jupiter execution parameters & verify citations
    t3 = time.perf_counter()
    liq_score = min(100.0, (pool.reserve_usd / 250_000.0) * 100.0)
    flow_score = min(100.0, max(0.0, move_report.orderflow_buy_ratio_h24 * 100.0))
    conviction = round(0.45 * mint_audit.trust_score + 0.35 * liq_score + 0.20 * flow_score, 1)

    if conviction >= 72.0 and mint_audit.verdict_tier == "INSTITUTIONAL_SAFE" and pool.reserve_usd >= 25_000:
        rec = "ACCUMULATE_GUARDED"
    elif conviction >= 45.0 and mint_audit.verdict_tier != "HIGH_RUG_RISK":
        rec = "WATCH_ONLY"
    else:
        rec = "AVOID_HIGH_RISK"

    # Compute dynamic slippage guard bps for a $1,000 order
    est_impact_bps = int(min(500, max(25, round((1000.0 / max(500.0, pool.reserve_usd * 0.5)) * 10000.0 + 30))))
    c_conv = ledger.record(
        "Quant_Engine",
        "veritas:conviction_synthesizer",
        "dossier.overall_conviction_score",
        conviction,
        f"{conviction:.1f}/100 ({rec})",
    )
    c_guard = ledger.record(
        "Quant_Engine",
        "veritas:slippage_guard",
        "jupiter.recommended_slippage_bps",
        est_impact_bps,
        f"{est_impact_bps} bps",
    )

    memo_paragraphs = [
        (
            f"1. Market & Liquidity Truth: {pool.pool_name} on {pool.dex_id} trades at "
            f"{ledger.entries[0].formatted_value} [{c_price}] backed by ${pool.reserve_usd:,.0f} in live pool reserves [{c_res}] "
            f"and ${pool.volume_h24_usd:,.0f} in 24h swap volume [{c_vol}]."
        ),
        move_report.headline_verdict,
        (
            f"3. Solana On-Chain Contract Forensics: {pool.base_symbol} ({mint_audit.token_standard}) scored "
            f"{mint_audit.trust_score:.1f}/100 ({mint_audit.verdict_tier}) [{c_trust}] — Mint Authority is "
            f"{'REVOKED' if mint_audit.mint_authority_revoked else 'ACTIVE'} [{c_mint_auth}] and Freeze Authority is "
            f"{'REVOKED' if mint_audit.freeze_authority_revoked else 'ACTIVE'} [{c_freeze_auth}]."
        ),
        (
            f"4. Autonomous Agent Verdict: Overall Conviction is {conviction:.1f}/100 -> {rec} [{c_conv}]. "
            f"If executing on Solana, cap swap slippage at {est_impact_bps} bps [{c_guard}] via guarded routing."
        ),
    ]

    grounding = ledger.verify_texts(memo_paragraphs)
    step4_ms = round((time.perf_counter() - t3) * 1000.0, 1)
    traces.append(
        AgentToolCallTrace(
            step=4,
            tool_name="veritas_grounding_verifier",
            arguments={"citations_checked": grounding.total_citations_in_text},
            duration_ms=step4_ms,
            status="ok",
            citations_emitted=[c_conv, c_guard],
            summary_output=(
                f"Verified {grounding.verified_citations}/{grounding.total_citations_in_text} citations "
                f"({grounding.grounding_score_pct:.1f}% grounded, zero hallucinations={grounding.zero_hallucination_passed})."
            ),
        )
    )

    inv_hash = hashlib.sha256(f"{pool_address}:{cg.utc_now_iso()}".encode("utf-8")).hexdigest()[:10]
    jup_url = (
        f"https://jup.ag/swap/SOL-{pool.base_mint}?slippageBps={est_impact_bps}"
        if pool.base_mint
        else "https://jup.ag/"
    )

    return InvestigationDossier(
        investigation_id=f"INV-{inv_hash.upper()}",
        generated_at_utc=cg.utc_now_iso(),
        data_source_label=cg.source_label,
        pool=pool,
        move_report=move_report,
        mint_audit=mint_audit,
        overall_conviction_score=conviction,
        action_recommendation=rec,  # type: ignore[arg-type]
        grounded_memo_paragraphs=memo_paragraphs,
        tool_traces=traces,
        evidence_ledger=ledger.entries,
        grounding_check=grounding,
        guarded_jupiter_url=jup_url,
    )
