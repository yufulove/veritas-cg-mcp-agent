export interface EvidenceCitation {
  claim_id: string
  source_system: "CoinGecko_API" | "CoinGecko_MCP" | "Solana_Mainnet_RPC" | "Quant_Engine"
  endpoint: string
  field_path: string
  raw_value: number | string | boolean
  formatted_value: string
  fetched_at_utc: string
  sha256_proof: string
}

export interface AgentToolCallTrace {
  step: number
  tool_name: string
  mcp_method: string
  arguments: Record<string, unknown>
  duration_ms: number
  status: "ok" | "degraded"
  citations_emitted: string[]
  summary_output: string
}

export interface ForensicPoolSnapshot {
  pool_address: string
  pool_name: string
  dex_id: string
  base_symbol: string
  quote_symbol: string
  base_mint: string
  quote_mint: string
  price_usd: number
  fdv_usd: number
  reserve_usd: number
  volume_h1_usd: number
  volume_h24_usd: number
  price_change_m5_pct: number
  price_change_h1_pct: number
  price_change_h6_pct: number
  price_change_h24_pct: number
  buys_h1: number
  sells_h1: number
  buys_h24: number
  sells_h24: number
  pool_created_at: string | null
  source_endpoint: string
}

export interface OhlcvCandle {
  timestamp: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface MoveDriverContribution {
  driver_name: string
  impact_weight_pct: number
  direction: "BULLISH" | "BEARISH" | "NEUTRAL"
  metric_label: string
  citation_id: string
  explanation: string
}

export interface WhyDidItMoveReport {
  regime: string
  headline_verdict: string
  price_change_h1_pct: number
  price_change_h24_pct: number
  orderflow_buy_ratio_h24: number
  volume_to_reserve_multiple: number
  volatility_zscore: number
  upper_wick_exhaustion_pct: number
  drivers: MoveDriverContribution[]
  candles: OhlcvCandle[]
}

export interface MintForensicAudit {
  mint_address: string
  program_owner: string
  token_standard: "SPL_TOKEN" | "TOKEN_2022" | "NATIVE_SOL"
  decimals: number
  supply_ui: number
  mint_authority_revoked: boolean
  freeze_authority_revoked: boolean
  transfer_fee_bps: number
  top5_whale_pct: number
  top10_whale_pct: number
  trust_score: number
  verdict_tier: "INSTITUTIONAL_SAFE" | "MODERATE_CAUTION" | "HIGH_RUG_RISK"
  flags: string[]
}

export interface GroundingVerificationResult {
  total_citations_in_text: number
  verified_citations: number
  unresolved_citations: string[]
  grounding_score_pct: number
  zero_hallucination_passed: boolean
}

export interface InvestigationDossier {
  investigation_id: string
  generated_at_utc: string
  data_source_label: string
  pool: ForensicPoolSnapshot
  move_report: WhyDidItMoveReport
  mint_audit: MintForensicAudit
  overall_conviction_score: number
  action_recommendation: "ACCUMULATE_GUARDED" | "WATCH_ONLY" | "AVOID_HIGH_RISK"
  grounded_memo_paragraphs: string[]
  tool_traces: AgentToolCallTrace[]
  evidence_ledger: EvidenceCitation[]
  grounding_check: GroundingVerificationResult
  guarded_jupiter_url: string
}

export interface TreasuryAssetPosition {
  mint_address: string
  symbol: string
  tier: "TIER_1_CASH_STABLE" | "TIER_2_LIQUID_RESERVE" | "TIER_3_LONG_TAIL"
  ui_balance: number
  price_usd: number
  spot_value_usd: number
  deepest_pool_reserve_usd: number
  liquidation_haircut_pct: number
  realizable_value_usd: number
  citation_id: string
}

export interface RunwayScenarioRow {
  scenario_name: string
  market_shock_pct: number
  effective_treasury_usd: number
  runway_months: number
  status: "HEALTHY" | "WARNING" | "CRITICAL"
}

export interface TreasuryRunwayDossier {
  wallet_address: string
  monthly_burn_usd: number
  generated_at_utc: string
  total_spot_usd: number
  total_realizable_usd: number
  stablecoin_share_pct: number
  base_runway_months: number
  bear_runway_months: number
  severe_crash_runway_months: number
  positions: TreasuryAssetPosition[]
  scenarios: RunwayScenarioRow[]
  autonomous_playbook: string[]
  tool_traces: AgentToolCallTrace[]
  evidence_ledger: EvidenceCitation[]
  grounding_check: GroundingVerificationResult
}
