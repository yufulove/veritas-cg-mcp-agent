"""Typed Pydantic v2 schemas for VeritasMCP grounded forensic agent & MCP protocol."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EvidenceCitation(BaseModel):
    claim_id: str = Field(..., description="Deterministic citation tag e.g. EV-01")
    source_system: Literal["CoinGecko_API", "CoinGecko_MCP", "Solana_Mainnet_RPC", "Quant_Engine"]
    endpoint: str
    field_path: str
    raw_value: float | int | str | bool
    formatted_value: str
    fetched_at_utc: str
    sha256_proof: str


class AgentToolCallTrace(BaseModel):
    step: int
    tool_name: str
    mcp_method: str = "tools/call"
    arguments: dict[str, Any]
    duration_ms: float
    status: Literal["ok", "degraded"]
    citations_emitted: list[str]
    summary_output: str


class ForensicPoolSnapshot(BaseModel):
    pool_address: str
    pool_name: str
    dex_id: str
    base_symbol: str
    quote_symbol: str
    base_mint: str
    quote_mint: str
    price_usd: float
    fdv_usd: float
    reserve_usd: float
    volume_h1_usd: float
    volume_h24_usd: float
    price_change_m5_pct: float
    price_change_h1_pct: float
    price_change_h6_pct: float
    price_change_h24_pct: float
    buys_h1: int
    sells_h1: int
    buys_h24: int
    sells_h24: int
    pool_created_at: str | None = None
    source_endpoint: str


class OhlcvCandle(BaseModel):
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class MoveDriverContribution(BaseModel):
    driver_name: str
    impact_weight_pct: float
    direction: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    metric_label: str
    citation_id: str
    explanation: str


class WhyDidItMoveReport(BaseModel):
    regime: Literal[
        "ORGANIC_ACCUMULATION",
        "THIN_POOL_SQUEEZE",
        "LEVERAGED_BREAKOUT",
        "DISTRIBUTION_SELL_OFF",
        "LIQUIDITY_DRAIN_WARNING",
        "RANGE_CONSOLIDATION",
    ]
    headline_verdict: str
    price_change_h1_pct: float
    price_change_h24_pct: float
    orderflow_buy_ratio_h24: float
    volume_to_reserve_multiple: float
    volatility_zscore: float
    upper_wick_exhaustion_pct: float
    drivers: list[MoveDriverContribution]
    candles: list[OhlcvCandle]


class MintForensicAudit(BaseModel):
    mint_address: str
    program_owner: str
    token_standard: Literal["SPL_TOKEN", "TOKEN_2022", "NATIVE_SOL"]
    decimals: int
    supply_ui: float
    mint_authority_revoked: bool
    freeze_authority_revoked: bool
    transfer_fee_bps: int = 0
    top5_whale_pct: float
    top10_whale_pct: float
    trust_score: float
    verdict_tier: Literal["INSTITUTIONAL_SAFE", "MODERATE_CAUTION", "HIGH_RUG_RISK"]
    flags: list[str]


class GroundingVerificationResult(BaseModel):
    total_citations_in_text: int
    verified_citations: int
    unresolved_citations: list[str]
    grounding_score_pct: float
    zero_hallucination_passed: bool


class InvestigationDossier(BaseModel):
    investigation_id: str
    generated_at_utc: str
    data_source_label: str
    pool: ForensicPoolSnapshot
    move_report: WhyDidItMoveReport
    mint_audit: MintForensicAudit
    overall_conviction_score: float
    action_recommendation: Literal["ACCUMULATE_GUARDED", "WATCH_ONLY", "AVOID_HIGH_RISK"]
    grounded_memo_paragraphs: list[str]
    tool_traces: list[AgentToolCallTrace]
    evidence_ledger: list[EvidenceCitation]
    grounding_check: GroundingVerificationResult
    guarded_jupiter_url: str


class TreasuryAssetPosition(BaseModel):
    mint_address: str
    symbol: str
    tier: Literal["TIER_1_CASH_STABLE", "TIER_2_LIQUID_RESERVE", "TIER_3_LONG_TAIL"]
    ui_balance: float
    price_usd: float
    spot_value_usd: float
    deepest_pool_reserve_usd: float
    liquidation_haircut_pct: float
    realizable_value_usd: float
    citation_id: str


class RunwayScenarioRow(BaseModel):
    scenario_name: str
    market_shock_pct: float
    effective_treasury_usd: float
    runway_months: float
    status: Literal["HEALTHY", "WARNING", "CRITICAL"]


class TreasuryRunwayDossier(BaseModel):
    wallet_address: str
    monthly_burn_usd: float
    generated_at_utc: str
    total_spot_usd: float
    total_realizable_usd: float
    stablecoin_share_pct: float
    base_runway_months: float
    bear_runway_months: float
    severe_crash_runway_months: float
    positions: list[TreasuryAssetPosition]
    scenarios: list[RunwayScenarioRow]
    autonomous_playbook: list[str]
    tool_traces: list[AgentToolCallTrace]
    evidence_ledger: list[EvidenceCitation]
    grounding_check: GroundingVerificationResult
