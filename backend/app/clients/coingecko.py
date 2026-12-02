"""CoinGecko Onchain & MCP Gateway client with full provenance metadata."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app.clients.cache import SqliteEvidenceCache
from app.config import VeritasSettings
from app.schemas import ForensicPoolSnapshot, OhlcvCandle

logger = logging.getLogger("veritas.coingecko")

CG_DEMO_V3 = "https://api.coingecko.com/api/v3"
CG_PRO_V3 = "https://pro-api.coingecko.com/api/v3"
CG_ONCHAIN_PUBLIC = "https://api.geckoterminal.com/api/v2"


def _f(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _i(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _strip_solana_prefix(rel_id: str) -> str:
    return rel_id.split("_", 1)[1] if "_" in rel_id else rel_id


class CoinGeckoForensicGateway:
    """Queries live CoinGecko Onchain API (and optional remote CoinGecko MCP server)."""

    def __init__(
        self,
        settings: VeritasSettings,
        cache: SqliteEvidenceCache,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.cache = cache
        self._http = http_client

    @property
    def source_label(self) -> str:
        if self.settings.coingecko_api_key:
            return f"CoinGecko API v3 + MCP ({self.settings.coingecko_api_tier.upper()})"
        return "CoinGecko Onchain API + Local Veritas MCP Server (Live)"

    def _build_url_headers(self, path: str) -> tuple[str, dict[str, str]]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "VeritasMCP/1.0 (CoinGecko-AI-Agents-Hackathon)",
        }
        if self.settings.coingecko_api_key:
            if self.settings.coingecko_api_tier == "pro":
                headers["x-cg-pro-api-key"] = self.settings.coingecko_api_key
                return f"{CG_PRO_V3}/onchain{path}", headers
            headers["x-cg-demo-api-key"] = self.settings.coingecko_api_key
            return f"{CG_DEMO_V3}/onchain{path}", headers
        return f"{CG_ONCHAIN_PUBLIC}{path}", headers

    async def _fetch_json(self, cache_key: str, path: str, ttl: int = 240) -> tuple[Any, str]:
        url, headers = self._build_url_headers(path)
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached, path

        if self._http is not None:
            resp = await self._http.get(url, headers=headers, timeout=15.0)
            resp.raise_for_status()
            payload = resp.json()
        else:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code in {401, 403, 429} and CG_DEMO_V3 in url:
                    fallback = f"{CG_ONCHAIN_PUBLIC}{path}"
                    logger.warning("Primary v3 returned %d; falling back to %s", resp.status_code, fallback)
                    resp = await client.get(
                        fallback,
                        headers={"Accept": "application/json", "User-Agent": "VeritasMCP/1.0"},
                    )
                for backoff in (2.2, 4.5, 8.0):
                    if resp.status_code != 429:
                        break
                    logger.warning("Rate-limited (429) on %s; backing off %.1fs...", path, backoff)
                    await asyncio.sleep(backoff)
                    resp = await client.get(
                        f"{CG_ONCHAIN_PUBLIC}{path}" if CG_DEMO_V3 in url else url,
                        headers={"Accept": "application/json", "User-Agent": "VeritasMCP/1.0"},
                    )
                resp.raise_for_status()
                payload = resp.json()

        self.cache.set(cache_key, payload, ttl=ttl)
        return payload, path

    @staticmethod
    def _parse_pool(item: dict[str, Any], endpoint_path: str) -> ForensicPoolSnapshot:
        attrs = item.get("attributes") or {}
        rels = item.get("relationships") or {}
        base_id = (((rels.get("base_token") or {}).get("data")) or {}).get("id") or ""
        quote_id = (((rels.get("quote_token") or {}).get("data")) or {}).get("id") or ""
        dex_id = (((rels.get("dex") or {}).get("data")) or {}).get("id") or "solana_dex"

        raw_name = str(attrs.get("name") or "UNKNOWN / SOL")
        parts = [p.strip() for p in raw_name.split("/")]
        base_sym = parts[0].split()[0] if parts else "TOKEN"
        quote_sym = parts[1].split()[0] if len(parts) > 1 else "SOL"

        vol = attrs.get("volume_usd") or {}
        pchg = attrs.get("price_change_percentage") or {}
        txns = attrs.get("transactions") or {}
        tx_h1 = txns.get("h1") or {}
        tx_h24 = txns.get("h24") or {}

        return ForensicPoolSnapshot(
            pool_address=str(attrs.get("address") or ""),
            pool_name=raw_name,
            dex_id=str(dex_id),
            base_symbol=base_sym,
            quote_symbol=quote_sym,
            base_mint=_strip_solana_prefix(str(base_id)),
            quote_mint=_strip_solana_prefix(str(quote_id)),
            price_usd=_f(attrs.get("base_token_price_usd")),
            fdv_usd=_f(attrs.get("fdv_usd") or attrs.get("market_cap_usd")),
            reserve_usd=_f(attrs.get("reserve_in_usd")),
            volume_h1_usd=_f(vol.get("h1")),
            volume_h24_usd=_f(vol.get("h24")),
            price_change_m5_pct=_f(pchg.get("m5")),
            price_change_h1_pct=_f(pchg.get("h1")),
            price_change_h6_pct=_f(pchg.get("h6")),
            price_change_h24_pct=_f(pchg.get("h24")),
            buys_h1=_i(tx_h1.get("buys")),
            sells_h1=_i(tx_h1.get("sells")),
            buys_h24=_i(tx_h24.get("buys")),
            sells_h24=_i(tx_h24.get("sells")),
            pool_created_at=attrs.get("pool_created_at"),
            source_endpoint=f"/onchain{endpoint_path}",
        )

    async def discover_pools(self, query: str | None = None, limit: int = 12) -> list[ForensicPoolSnapshot]:
        if query and query.strip():
            q = query.strip()
            path = f"/search/pools?query={q}&network=solana"
            payload, ep = await self._fetch_json(f"cg:search:{q.lower()}", path, ttl=240)
        else:
            path = "/networks/solana/trending_pools"
            payload, ep = await self._fetch_json("cg:trending:solana", path, ttl=240)

        items = payload.get("data") or []
        results = [self._parse_pool(it, ep) for it in items if (it.get("attributes") or {}).get("address")]
        return results[:limit]

    async def get_pool_snapshot(self, pool_address: str) -> ForensicPoolSnapshot:
        path = f"/networks/solana/pools/{pool_address}"
        payload, ep = await self._fetch_json(f"cg:pool:{pool_address}", path, ttl=180)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise ValueError(f"Pool {pool_address} not found on CoinGecko Onchain API")
        return self._parse_pool(data, ep)

    async def get_pool_ohlcv(self, pool_address: str, limit: int = 48) -> tuple[list[OhlcvCandle], str]:
        path_h = f"/networks/solana/pools/{pool_address}/ohlcv/hour?aggregate=1&limit={limit}&currency=usd"
        payload, ep = await self._fetch_json(f"cg:ohlcv:h:{pool_address}:{limit}", path_h, ttl=240)
        raw_list = (((payload.get("data") or {}).get("attributes")) or {}).get("ohlcv_list") or []
        if len(raw_list) < 8:
            path_m = f"/networks/solana/pools/{pool_address}/ohlcv/minute?aggregate=15&limit={limit}&currency=usd"
            payload, ep = await self._fetch_json(f"cg:ohlcv:m15:{pool_address}:{limit}", path_m, ttl=180)
            raw_list = (((payload.get("data") or {}).get("attributes")) or {}).get("ohlcv_list") or []

        candles = [
            OhlcvCandle(
                timestamp=int(row[0]),
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
            )
            for row in sorted(raw_list, key=lambda r: r[0])
            if len(row) >= 6
        ]
        return candles, f"/onchain{ep}"

    async def get_token_deepest_pool(self, mint_address: str) -> ForensicPoolSnapshot | None:
        path = f"/networks/solana/tokens/{mint_address}/pools"
        try:
            payload, ep = await self._fetch_json(f"cg:tok_pools:{mint_address}", path, ttl=300)
        except Exception as exc:
            logger.warning("Failed to fetch pools for mint %s: %s", mint_address, exc)
            return None
        items = payload.get("data") or []
        parsed = [self._parse_pool(it, ep) for it in items if (it.get("attributes") or {}).get("address")]
        if not parsed:
            return None
        # Choose pool with deepest USD reserve where mint_address is base_mint
        matching_base = [p for p in parsed if p.base_mint == mint_address]
        candidates = matching_base if matching_base else parsed
        return max(candidates, key=lambda p: p.reserve_usd)

    @staticmethod
    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
