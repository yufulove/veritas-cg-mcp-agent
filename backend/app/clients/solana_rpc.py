"""Solana Mainnet JSON-RPC Forensic Client (SPL Token, Token-2022 & Multisig Holdings)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.clients.cache import SqliteEvidenceCache
from app.schemas import MintForensicAudit

logger = logging.getLogger("veritas.solana_rpc")

SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
WSOL_MINT = "So11111111111111111111111111111111111111112"

RPC_FALLBACKS: tuple[str, ...] = (
    "https://solana-rpc.publicnode.com",
    "https://api.mainnet-beta.solana.com",
)


class SolanaForensicRpc:
    def __init__(
        self,
        rpc_url: str,
        cache: SqliteEvidenceCache,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.rpc_url = rpc_url
        self.cache = cache
        self._http = http_client

    async def rpc_call(self, method: str, params: list[Any], ttl: int = 240) -> Any:
        cache_key = f"sol:{method}:{str(params)}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        headers = {"Content-Type": "application/json", "User-Agent": "VeritasMCP/1.0"}

        if self._http is not None:
            resp = await self._http.post(self.rpc_url, json=body, headers=headers, timeout=15.0)
            resp.raise_for_status()
            payload = resp.json()
        else:
            endpoints = [self.rpc_url, *[u for u in RPC_FALLBACKS if u != self.rpc_url]]
            payload = None
            last_exc: Exception | None = None
            async with httpx.AsyncClient(timeout=12.0) as client:
                for ep in endpoints:
                    try:
                        resp = await client.post(ep, json=body, headers=headers)
                        if resp.status_code in {403, 429, 502, 503}:
                            continue
                        resp.raise_for_status()
                        cand = resp.json()
                        if "error" not in cand:
                            payload = cand
                            break
                    except Exception as exc:
                        last_exc = exc
            if payload is None:
                raise RuntimeError(f"Solana RPC {method} unreachable across endpoints: {last_exc}")

        if "error" in payload:
            raise RuntimeError(f"Solana RPC {method} returned error: {payload['error']}")

        result = payload.get("result")
        self.cache.set(cache_key, result, ttl=ttl)
        return result

    async def audit_mint(self, mint_address: str) -> MintForensicAudit:
        if mint_address == WSOL_MINT:
            return MintForensicAudit(
                mint_address=mint_address,
                program_owner=SPL_TOKEN_PROGRAM,
                token_standard="NATIVE_SOL",
                decimals=9,
                supply_ui=0.0,
                mint_authority_revoked=True,
                freeze_authority_revoked=True,
                transfer_fee_bps=0,
                top5_whale_pct=0.0,
                top10_whale_pct=0.0,
                trust_score=99.0,
                verdict_tier="INSTITUTIONAL_SAFE",
                flags=["Canonical Wrapped SOL mint; no unilateral mint or freeze risk."],
            )

        res = await self.rpc_call("getAccountInfo", [mint_address, {"encoding": "jsonParsed"}], ttl=300)
        val = (res or {}).get("value") or {}
        owner = str(val.get("owner") or SPL_TOKEN_PROGRAM)
        parsed_info = (((val.get("data") or {}).get("parsed")) or {}).get("info") or {}

        standard: str = "TOKEN_2022" if owner == TOKEN_2022_PROGRAM else "SPL_TOKEN"
        decimals = int(parsed_info.get("decimals") or 6)
        raw_supply = float(parsed_info.get("supply") or 0.0)
        supply_ui = raw_supply / (10**decimals) if raw_supply > 0 else 0.0

        mint_revoked = parsed_info.get("mintAuthority") is None
        freeze_revoked = parsed_info.get("freezeAuthority") is None

        # Inspect Token-2022 extensions for transfer fees if present
        transfer_fee_bps = 0
        for ext in parsed_info.get("extensions") or []:
            if isinstance(ext, dict) and ext.get("extension") == "transferFeeConfig":
                state = ext.get("state") or {}
                newer = state.get("newerTransferFee") or {}
                transfer_fee_bps = int(newer.get("transferFeeBasisPoints") or 0)

        top5_pct = 0.0
        top10_pct = 0.0
        flags: list[str] = []
        try:
            largest = await self.rpc_call("getTokenLargestAccounts", [mint_address], ttl=240)
            accounts = (largest or {}).get("value") or []
            pcts: list[float] = []
            for acct in accounts[:10]:
                ui_amt = float(acct.get("uiAmount") or 0.0)
                pct = (ui_amt / supply_ui * 100.0) if supply_ui > 0 else 0.0
                pcts.append(min(100.0, max(0.0, pct)))
            top5_pct = round(min(100.0, sum(pcts[:5])), 2)
            top10_pct = round(min(100.0, sum(pcts[:10])), 2)
        except Exception as exc:
            logger.info("getTokenLargestAccounts skipped on public RPC for %s: %s", mint_address, exc)
            flags.append("Holder concentration omitted by public RPC rate policy.")

        score = 100.0
        if not mint_revoked:
            score -= 40.0
            flags.append("CRITICAL: Mint authority is ACTIVE (supply dilution possible).")
        else:
            flags.append("Mint authority permanently revoked on-chain.")

        if not freeze_revoked:
            score -= 30.0
            flags.append("HIGH RISK: Freeze authority is ACTIVE (accounts can be frozen).")
        else:
            flags.append("Freeze authority permanently revoked on-chain.")

        if transfer_fee_bps > 0:
            score -= min(25.0, transfer_fee_bps / 40.0)
            flags.append(f"Token-2022 transfer tax detected: {transfer_fee_bps} bps.")

        if top5_pct > 50.0:
            score -= 18.0
            flags.append(f"Concentrated ownership: Top-5 accounts hold {top5_pct:.1f}% of supply.")
        elif top5_pct > 25.0:
            score -= 8.0

        score = round(max(0.0, min(100.0, score)), 1)
        if score >= 80.0:
            tier = "INSTITUTIONAL_SAFE"
        elif score >= 50.0:
            tier = "MODERATE_CAUTION"
        else:
            tier = "HIGH_RUG_RISK"

        return MintForensicAudit(
            mint_address=mint_address,
            program_owner=owner,
            token_standard=standard,  # type: ignore[arg-type]
            decimals=decimals,
            supply_ui=round(supply_ui, 4),
            mint_authority_revoked=mint_revoked,
            freeze_authority_revoked=freeze_revoked,
            transfer_fee_bps=transfer_fee_bps,
            top5_whale_pct=top5_pct,
            top10_whale_pct=top10_pct,
            trust_score=score,
            verdict_tier=tier,  # type: ignore[arg-type]
            flags=flags,
        )

    async def get_treasury_balances(self, wallet_address: str) -> tuple[float, list[dict[str, Any]]]:
        """Return (native_sol_balance, list_of_nonzero_spl_holdings) for a Solana treasury/multisig."""
        bal_res = await self.rpc_call("getBalance", [wallet_address], ttl=180)
        lamports = float((bal_res or {}).get("value") or 0.0)
        sol_ui = lamports / 1e9

        spl_res = await self.rpc_call(
            "getTokenAccountsByOwner",
            [wallet_address, {"programId": SPL_TOKEN_PROGRAM}, {"encoding": "jsonParsed"}],
            ttl=180,
        )
        raw_accounts = (spl_res or {}).get("value") or []
        by_mint: dict[str, tuple[float, int]] = {}
        for item in raw_accounts:
            info = (((((item.get("account") or {}).get("data")) or {}).get("parsed")) or {}).get("info") or {}
            mint = str(info.get("mint") or "")
            tok_amt = info.get("tokenAmount") or {}
            ui_amt = float(tok_amt.get("uiAmount") or 0.0)
            dec = int(tok_amt.get("decimals") or 6)
            if mint and ui_amt > 0:
                prev_amt, _ = by_mint.get(mint, (0.0, dec))
                by_mint[mint] = (prev_amt + ui_amt, dec)

        holdings = [
            {"mint": m, "ui_amount": amt, "decimals": dec}
            for m, (amt, dec) in sorted(by_mint.items(), key=lambda kv: kv[1][0], reverse=True)
        ]
        return sol_ui, holdings[:12]
