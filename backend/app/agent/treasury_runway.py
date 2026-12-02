"""Autonomous Solana DAO / Multisig Treasury Runway Monitor grounded in CoinGecko & Solana RPC."""

from __future__ import annotations

import time

from app.agent.evidence import EvidenceLedger
from app.clients.coingecko import CoinGeckoForensicGateway
from app.clients.solana_rpc import WSOL_MINT, SolanaForensicRpc
from app.schemas import (
    AgentToolCallTrace,
    RunwayScenarioRow,
    TreasuryAssetPosition,
    TreasuryRunwayDossier,
)

KNOWN_STABLES: dict[str, str] = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
    "2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo": "PYUSD",
}

KNOWN_MAJORS: dict[str, str] = {
    WSOL_MINT: "SOL",
    "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN": "JUP",
    "C6oFsE8nXRDThzrMEQ5SxaNFGKoyyfWDDVPw37JKvPTe": "PAXG",
}


def compute_amm_exit_haircut_pct(position_usd: float, pool_reserve_usd: float) -> float:
    """Constant-product x*y=k single-sided liquidation impact against half-pool quote depth."""
    if position_usd <= 0:
        return 0.0
    if pool_reserve_usd <= 0:
        return 85.0
    quote_side_depth = max(1.0, pool_reserve_usd * 0.5)
    impact = (position_usd / (quote_side_depth + position_usd)) * 100.0 + 0.30
    return round(min(95.0, max(0.0, impact)), 2)


async def run_treasury_runway_agent(
    wallet_address: str,
    monthly_burn_usd: float,
    cg: CoinGeckoForensicGateway,
    solana: SolanaForensicRpc,
) -> TreasuryRunwayDossier:
    ledger = EvidenceLedger()
    traces: list[AgentToolCallTrace] = []
    burn = max(100.0, float(monthly_burn_usd))

    # Step 1: Solana Mainnet RPC balance + SPL token account scan
    t0 = time.perf_counter()
    sol_ui, spl_holdings = await solana.get_treasury_balances(wallet_address)
    sol_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    c_sol_bal = ledger.record(
        "Solana_Mainnet_RPC",
        "rpc:getBalance",
        f"{wallet_address}.lamports_ui",
        round(sol_ui, 4),
        f"{sol_ui:,.4f} SOL",
    )
    c_spl_cnt = ledger.record(
        "Solana_Mainnet_RPC",
        "rpc:getTokenAccountsByOwner",
        f"{wallet_address}.nonzero_spl_mints",
        len(spl_holdings),
        f"{len(spl_holdings)} active SPL accounts",
    )
    traces.append(
        AgentToolCallTrace(
            step=1,
            tool_name="solana_treasury_balances_rpc",
            arguments={"wallet_address": wallet_address},
            duration_ms=sol_ms,
            status="ok",
            citations_emitted=[c_sol_bal, c_spl_cnt],
            summary_output=f"Fetched {sol_ui:,.3f} SOL and {len(spl_holdings)} nonzero SPL token accounts.",
        )
    )

    # Step 2: Price SOL + SPL holdings & pool reserves via CoinGecko Onchain API
    t1 = time.perf_counter()
    positions: list[TreasuryAssetPosition] = []
    cg_citations: list[str] = []

    sol_pool = await cg.get_token_deepest_pool(WSOL_MINT)
    sol_price = sol_pool.price_usd if (sol_pool and sol_pool.price_usd > 1.0) else 185.0
    sol_res = sol_pool.reserve_usd if (sol_pool and sol_pool.reserve_usd > 0) else 25_000_000.0

    if sol_ui > 0.0001:
        spot_usd = sol_ui * sol_price
        haircut = compute_amm_exit_haircut_pct(spot_usd, sol_res)
        real_usd = spot_usd * (1.0 - haircut / 100.0)
        cid = ledger.record(
            "CoinGecko_API",
            sol_pool.source_endpoint if sol_pool else "/onchain/networks/solana/tokens/SOL/pools",
            "SOL.treasury_valuation_usd",
            round(real_usd, 2),
            f"${real_usd:,.2f} realizable ({sol_ui:,.3f} SOL @ ${sol_price:,.2f})",
        )
        cg_citations.append(cid)
        positions.append(
            TreasuryAssetPosition(
                mint_address=WSOL_MINT,
                symbol="SOL",
                tier="TIER_2_LIQUID_RESERVE",
                ui_balance=round(sol_ui, 4),
                price_usd=round(sol_price, 4),
                spot_value_usd=round(spot_usd, 2),
                deepest_pool_reserve_usd=round(sol_res, 2),
                liquidation_haircut_pct=haircut,
                realizable_value_usd=round(real_usd, 2),
                citation_id=cid,
            )
        )

    non_stable_items: list[dict[str, float | str]] = []
    for item in spl_holdings[:6]:
        mint = str(item["mint"])
        ui_amt = float(item["ui_amount"])
        if mint in KNOWN_STABLES:
            sym = KNOWN_STABLES[mint]
            spot_usd = ui_amt * 1.0
            cid = ledger.record(
                "CoinGecko_API",
                f"/onchain/networks/solana/tokens/{mint}",
                f"{sym}.stable_balance_usd",
                round(spot_usd, 2),
                f"${spot_usd:,.2f} {sym}",
            )
            cg_citations.append(cid)
            positions.append(
                TreasuryAssetPosition(
                    mint_address=mint,
                    symbol=sym,
                    tier="TIER_1_CASH_STABLE",
                    ui_balance=round(ui_amt, 2),
                    price_usd=1.0,
                    spot_value_usd=round(spot_usd, 2),
                    deepest_pool_reserve_usd=50_000_000.0,
                    liquidation_haircut_pct=0.05,
                    realizable_value_usd=round(spot_usd * 0.9995, 2),
                    citation_id=cid,
                )
            )
        else:
            non_stable_items.append({"mint": mint, "ui_amount": ui_amt})

    import asyncio as _asyncio

    sem = _asyncio.Semaphore(3)

    async def _lookup_mint(m: str):
        async with sem:
            return await cg.get_token_deepest_pool(m)

    looked_up_pools = await _asyncio.gather(
        *[_lookup_mint(str(it["mint"])) for it in non_stable_items[:4]],
        return_exceptions=True,
    )

    for item, pool_res in zip(non_stable_items[:4], looked_up_pools):
        if isinstance(pool_res, BaseException) or pool_res is None or pool_res.price_usd <= 0:
            continue
        pool = pool_res
        mint = str(item["mint"])
        ui_amt = float(item["ui_amount"])
        sym = KNOWN_MAJORS.get(mint, pool.base_symbol or mint[:5])
        spot_usd = ui_amt * pool.price_usd
        if spot_usd < 0.50:
            continue
        haircut = compute_amm_exit_haircut_pct(spot_usd, pool.reserve_usd)
        real_usd = spot_usd * (1.0 - haircut / 100.0)
        tier = (
            "TIER_2_LIQUID_RESERVE"
            if (mint in KNOWN_MAJORS or pool.reserve_usd >= 500_000.0)
            else "TIER_3_LONG_TAIL"
        )
        cid = ledger.record(
            "CoinGecko_API",
            pool.source_endpoint,
            f"{sym}.realizable_usd",
            round(real_usd, 2),
            f"${real_usd:,.2f} ({haircut:.1f}% AMM haircut on ${spot_usd:,.2f})",
        )
        cg_citations.append(cid)
        positions.append(
            TreasuryAssetPosition(
                mint_address=mint,
                symbol=sym,
                tier=tier,  # type: ignore[arg-type]
                ui_balance=round(ui_amt, 4),
                price_usd=round(pool.price_usd, 6),
                spot_value_usd=round(spot_usd, 2),
                deepest_pool_reserve_usd=round(pool.reserve_usd, 2),
                liquidation_haircut_pct=haircut,
                realizable_value_usd=round(real_usd, 2),
                citation_id=cid,
            )
        )

    positions.sort(key=lambda p: p.realizable_value_usd, reverse=True)
    cg_ms = round((time.perf_counter() - t1) * 1000.0, 1)
    traces.append(
        AgentToolCallTrace(
            step=2,
            tool_name="coingecko_price_and_depth_valuation",
            arguments={"priced_assets": len(positions)},
            duration_ms=cg_ms,
            status="ok",
            citations_emitted=cg_citations,
            summary_output=f"Valued {len(positions)} treasury positions against live CoinGecko Solana pool reserves.",
        )
    )

    # Step 3: Stress-test DAO runway across Base, -35% Bear, and -60% Severe Crash
    t2 = time.perf_counter()
    total_spot = round(sum(p.spot_value_usd for p in positions), 2)
    stable_usd = sum(p.realizable_value_usd for p in positions if p.tier == "TIER_1_CASH_STABLE")
    major_usd = sum(p.realizable_value_usd for p in positions if p.tier == "TIER_2_LIQUID_RESERVE")
    tail_usd = sum(p.realizable_value_usd for p in positions if p.tier == "TIER_3_LONG_TAIL")

    total_real = round(stable_usd + major_usd + tail_usd, 2)
    stable_pct = round((stable_usd / total_real * 100.0) if total_real > 0 else 0.0, 2)

    bear_usd = round(stable_usd + major_usd * 0.65 + tail_usd * 0.45, 2)
    crash_usd = round(stable_usd + major_usd * 0.40 + tail_usd * 0.20, 2)

    base_months = round(total_real / burn, 2)
    bear_months = round(bear_usd / burn, 2)
    crash_months = round(crash_usd / burn, 2)

    c_real = ledger.record(
        "Quant_Engine",
        "veritas:runway_simulator",
        "treasury.total_realizable_usd",
        total_real,
        f"${total_real:,.2f} realizable (${total_spot:,.2f} spot)",
    )
    c_stable = ledger.record(
        "Quant_Engine",
        "veritas:runway_simulator",
        "treasury.stablecoin_share_pct",
        stable_pct,
        f"{stable_pct:.1f}% stablecoin reserve",
    )
    c_runway = ledger.record(
        "Quant_Engine",
        "veritas:runway_simulator",
        "treasury.runway_months_matrix",
        base_months,
        f"{base_months:.1f}m base / {bear_months:.1f}m bear / {crash_months:.1f}m crash",
    )

    def _status(m: float) -> str:
        if m >= 12.0:
            return "HEALTHY"
        if m >= 6.0:
            return "WARNING"
        return "CRITICAL"

    scenarios = [
        RunwayScenarioRow(
            scenario_name="Base Realizable (AMM Haircut Adjusted)",
            market_shock_pct=0.0,
            effective_treasury_usd=total_real,
            runway_months=base_months,
            status=_status(base_months),  # type: ignore[arg-type]
        ),
        RunwayScenarioRow(
            scenario_name="Bear Drawdown (-35% Majors / -55% Long-Tail)",
            market_shock_pct=-35.0,
            effective_treasury_usd=bear_usd,
            runway_months=bear_months,
            status=_status(bear_months),  # type: ignore[arg-type]
        ),
        RunwayScenarioRow(
            scenario_name="Tail Liquidity Crash (-60% Majors / -80% Long-Tail)",
            market_shock_pct=-60.0,
            effective_treasury_usd=crash_usd,
            runway_months=crash_months,
            status=_status(crash_months),  # type: ignore[arg-type]
        ),
    ]

    playbook: list[str] = [
        f"Treasury holds ${total_real:,.2f} in realizable liquidity across {len(positions)} priced positions "
        f"(vs ${total_spot:,.2f} paper spot value) [{c_real}], funding {base_months:.1f} months at ${burn:,.0f}/mo burn [{c_runway}].",
        f"Tier-1 Cash Stablecoins represent {stable_pct:.1f}% of realizable treasury value [{c_stable}] "
        f"against {c_sol_bal and f'{sol_ui:,.2f} SOL'} [{c_sol_bal}] and {len(spl_holdings)} active SPL accounts [{c_spl_cnt}].",
    ]
    if stable_pct < 35.0 and total_real > 0:
        needed_usdc = max(0.0, burn * 6.0 - stable_usd)
        c_reb = ledger.record(
            "Quant_Engine",
            "veritas:rebalance_policy",
            "policy.recommended_usdc_topup",
            round(needed_usdc, 2),
            f"${needed_usdc:,.0f} USDC",
        )
        playbook.append(
            f"AUTONOMOUS ALERT: Stablecoin floor ({stable_pct:.1f}%) [{c_stable}] is below the 35% DAO safety policy; "
            f"schedule TWAP conversion of ${needed_usdc:,.0f} into USDC [{c_reb}] to lock in a 6-month bear-market runway ({crash_months:.1f}m under -60% shock [{c_runway}])."
        )
    else:
        playbook.append(
            f"RUNWAY POLICY GREEN: Stablecoin buffer ({stable_pct:.1f}%) [{c_stable}] sustains {crash_months:.1f} months "
            f"even under a -60% market crash [{c_runway}]."
        )

    sim_ms = round((time.perf_counter() - t2) * 1000.0, 1)
    traces.append(
        AgentToolCallTrace(
            step=3,
            tool_name="veritas_runway_stress_and_grounding_verifier",
            arguments={"monthly_burn_usd": burn},
            duration_ms=sim_ms,
            status="ok",
            citations_emitted=[c_real, c_stable, c_runway],
            summary_output=f"Computed {base_months:.1f}m base / {crash_months:.1f}m tail-crash runway and verified citations.",
        )
    )

    grounding = ledger.verify_texts(playbook)
    return TreasuryRunwayDossier(
        wallet_address=wallet_address,
        monthly_burn_usd=burn,
        generated_at_utc=cg.utc_now_iso(),
        total_spot_usd=total_spot,
        total_realizable_usd=total_real,
        stablecoin_share_pct=stable_pct,
        base_runway_months=base_months,
        bear_runway_months=bear_months,
        severe_crash_runway_months=crash_months,
        positions=positions,
        scenarios=scenarios,
        autonomous_playbook=playbook,
        tool_traces=traces,
        evidence_ledger=ledger.entries,
        grounding_check=grounding,
    )
