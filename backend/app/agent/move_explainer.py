"""Quantitative 'Why Did It Move?' Price Action Decomposer using CoinGecko Pool & OHLCV Data."""

from __future__ import annotations

import numpy as np

from app.agent.evidence import EvidenceLedger
from app.schemas import ForensicPoolSnapshot, MoveDriverContribution, OhlcvCandle, WhyDidItMoveReport


def explain_price_movement(
    pool: ForensicPoolSnapshot,
    candles: list[OhlcvCandle],
    ohlcv_endpoint: str,
    ledger: EvidenceLedger,
) -> tuple[WhyDidItMoveReport, list[str]]:
    """Decompose 1h/24h price moves into grounded orderflow, liquidity, volatility, and wick drivers."""
    emitted: list[str] = []

    c_p24 = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.price_change_percentage.h24",
        round(pool.price_change_h24_pct, 2),
        f"{pool.price_change_h24_pct:+.2f}%",
    )
    c_p1 = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.price_change_percentage.h1",
        round(pool.price_change_h1_pct, 2),
        f"{pool.price_change_h1_pct:+.2f}%",
    )
    emitted.extend([c_p24, c_p1])

    total_tx_24 = max(1, pool.buys_h24 + pool.sells_h24)
    buy_ratio_24 = pool.buys_h24 / total_tx_24
    c_orderflow = ledger.record(
        "CoinGecko_API",
        pool.source_endpoint,
        "attributes.transactions.h24.buys_ratio",
        round(buy_ratio_24, 4),
        f"{buy_ratio_24 * 100:.1f}% buys ({pool.buys_h24:,}B / {pool.sells_h24:,}S)",
    )
    emitted.append(c_orderflow)

    vol_to_res = pool.volume_h24_usd / max(1.0, pool.reserve_usd)
    c_turnover = ledger.record(
        "Quant_Engine",
        pool.source_endpoint,
        "derived.volume_h24_to_reserve_multiple",
        round(vol_to_res, 3),
        f"{vol_to_res:.2f}x pool turnover",
    )
    emitted.append(c_turnover)

    # OHLCV candle statistics (volatility z-score & upper-wick exhaustion)
    vol_zscore = 0.0
    wick_exhaustion_pct = 0.0
    if len(candles) >= 5:
        closes = np.array([max(1e-12, c.close) for c in candles], dtype=np.float64)
        rets = np.diff(np.log(closes))
        std_ret = float(np.std(rets))
        if std_ret > 1e-9:
            vol_zscore = float((rets[-1] - np.mean(rets)) / std_ret)

        recent = candles[-min(6, len(candles)) :]
        wick_ratios: list[float] = []
        for bar in recent:
            span = max(1e-12, bar.high - bar.low)
            upper_wick = max(0.0, bar.high - max(bar.open, bar.close))
            wick_ratios.append((upper_wick / span) * 100.0)
        wick_exhaustion_pct = float(np.mean(wick_ratios))

    c_z = ledger.record(
        "CoinGecko_API",
        ohlcv_endpoint,
        "ohlcv.latest_return_zscore",
        round(vol_zscore, 2),
        f"z = {vol_zscore:+.2f}σ ({len(candles)} bars)",
    )
    c_wick = ledger.record(
        "CoinGecko_API",
        ohlcv_endpoint,
        "ohlcv.upper_wick_exhaustion_pct",
        round(wick_exhaustion_pct, 1),
        f"{wick_exhaustion_pct:.1f}% upper-wick rejection",
    )
    emitted.extend([c_z, c_wick])

    # Compute raw factor scores to normalize into percentage weights
    raw_orderflow = abs(buy_ratio_24 - 0.50) * 220.0 + 15.0
    raw_turnover = min(65.0, vol_to_res * 14.0) + 12.0
    raw_sigma = min(55.0, abs(vol_zscore) * 16.0) + 10.0
    raw_wick = min(45.0, wick_exhaustion_pct * 0.65) + 8.0
    denom = raw_orderflow + raw_turnover + raw_sigma + raw_wick

    w_flow = round(raw_orderflow / denom * 100.0, 1)
    w_turn = round(raw_turnover / denom * 100.0, 1)
    w_sig = round(raw_sigma / denom * 100.0, 1)
    w_wick = round(max(0.0, 100.0 - (w_flow + w_turn + w_sig)), 1)

    flow_dir = "BULLISH" if buy_ratio_24 >= 0.53 else ("BEARISH" if buy_ratio_24 <= 0.47 else "NEUTRAL")
    turn_dir = "BULLISH" if (vol_to_res >= 1.0 and pool.price_change_h24_pct > 0) else (
        "BEARISH" if (vol_to_res >= 1.5 and pool.price_change_h24_pct < 0) else "NEUTRAL"
    )
    sig_dir = "BULLISH" if vol_zscore >= 0.75 else ("BEARISH" if vol_zscore <= -0.75 else "NEUTRAL")
    wick_dir = "BEARISH" if wick_exhaustion_pct >= 42.0 else "NEUTRAL"

    drivers = [
        MoveDriverContribution(
            driver_name="Orderflow Buy/Sell Skew",
            impact_weight_pct=w_flow,
            direction=flow_dir,  # type: ignore[arg-type]
            metric_label=f"{buy_ratio_24 * 100:.1f}% Buys ({pool.buys_h24:,}B vs {pool.sells_h24:,}S)",
            citation_id=c_orderflow,
            explanation=(
                f"24h swap execution shows {pool.buys_h24:,} buys against {pool.sells_h24:,} sells [{c_orderflow}], "
                f"driving {flow_dir.lower()} net tape pressure."
            ),
        ),
        MoveDriverContribution(
            driver_name="Pool Reserve Turnover Velocity",
            impact_weight_pct=w_turn,
            direction=turn_dir,  # type: ignore[arg-type]
            metric_label=f"{vol_to_res:.2f}x (${pool.volume_h24_usd:,.0f} Vol / ${pool.reserve_usd:,.0f} TVL)",
            citation_id=c_turnover,
            explanation=(
                f"24h volume cycled {vol_to_res:.2f}x through available pool reserves [{c_turnover}]; "
                + (
                    "thin liquidity amplified nonlinear AMM price sensitivity."
                    if pool.reserve_usd < 50_000
                    else "deep reserve depth absorbed orderflow without extreme AMM distortion."
                )
            ),
        ),
        MoveDriverContribution(
            driver_name="Candle Return Z-Score Impulse",
            impact_weight_pct=w_sig,
            direction=sig_dir,  # type: ignore[arg-type]
            metric_label=f"{vol_zscore:+.2f}σ Latest Impulse",
            citation_id=c_z,
            explanation=(
                f"Latest candle return registered {vol_zscore:+.2f} standard deviations relative to recent pool volatility [{c_z}]."
            ),
        ),
        MoveDriverContribution(
            driver_name="Intraday Upper-Wick Rejection",
            impact_weight_pct=w_wick,
            direction=wick_dir,  # type: ignore[arg-type]
            metric_label=f"{wick_exhaustion_pct:.1f}% Upper-Wick Ratio",
            citation_id=c_wick,
            explanation=(
                f"Recent 6-bar upper wicks averaged {wick_exhaustion_pct:.1f}% of bar range [{c_wick}], "
                + (
                    "signaling profit-taking supply overhead."
                    if wick_exhaustion_pct >= 42.0
                    else "indicating controlled closes without severe blow-off rejection."
                )
            ),
        ),
    ]

    # Classify overarching market regime deterministically
    if pool.reserve_usd < 15_000 and abs(pool.price_change_h24_pct) > 15.0:
        regime = "LIQUIDITY_DRAIN_WARNING" if pool.price_change_h24_pct < 0 else "THIN_POOL_SQUEEZE"
    elif pool.price_change_h24_pct >= 8.0 and buy_ratio_24 >= 0.53 and pool.reserve_usd >= 50_000:
        regime = "ORGANIC_ACCUMULATION"
    elif pool.price_change_h24_pct >= 12.0 and vol_to_res >= 2.5:
        regime = "LEVERAGED_BREAKOUT"
    elif pool.price_change_h24_pct <= -8.0 and buy_ratio_24 < 0.49:
        regime = "DISTRIBUTION_SELL_OFF"
    else:
        regime = "RANGE_CONSOLIDATION"

    headline = (
        f"{pool.base_symbol} moved {pool.price_change_h24_pct:+.2f}% (24h) [{c_p24}] and "
        f"{pool.price_change_h1_pct:+.2f}% (1h) [{c_p1}] under regime {regime}: "
        f"primary driver is {drivers[0].driver_name} ({drivers[0].metric_label}) [{c_orderflow}] "
        f"with {vol_to_res:.2f}x reserve turnover [{c_turnover}]."
    )

    report = WhyDidItMoveReport(
        regime=regime,  # type: ignore[arg-type]
        headline_verdict=headline,
        price_change_h1_pct=round(pool.price_change_h1_pct, 2),
        price_change_h24_pct=round(pool.price_change_h24_pct, 2),
        orderflow_buy_ratio_h24=round(buy_ratio_24, 4),
        volume_to_reserve_multiple=round(vol_to_res, 3),
        volatility_zscore=round(vol_zscore, 2),
        upper_wick_exhaustion_pct=round(wick_exhaustion_pct, 1),
        drivers=drivers,
        candles=candles,
    )
    return report, emitted
