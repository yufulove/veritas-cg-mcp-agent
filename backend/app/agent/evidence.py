"""Cryptographic Evidence Ledger & Zero-Hallucination Citation Verifier."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Literal

from app.schemas import EvidenceCitation, GroundingVerificationResult

_CITATION_TAG_RE = re.compile(r"\[(EV-\d{2,3})\]")


class EvidenceLedger:
    """Records every external data point with a deterministic SHA-256 provenance proof."""

    def __init__(self) -> None:
        self._items: list[EvidenceCitation] = []
        self._by_id: dict[str, EvidenceCitation] = {}

    def record(
        self,
        source_system: Literal["CoinGecko_API", "CoinGecko_MCP", "Solana_Mainnet_RPC", "Quant_Engine"],
        endpoint: str,
        field_path: str,
        raw_value: float | int | str | bool,
        formatted_value: str,
        fetched_at_utc: str | None = None,
    ) -> str:
        idx = len(self._items) + 1
        claim_id = f"EV-{idx:02d}"
        ts = fetched_at_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        canonical = f"{claim_id}|{source_system}|{endpoint}|{field_path}|{raw_value}|{ts}"
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

        entry = EvidenceCitation(
            claim_id=claim_id,
            source_system=source_system,
            endpoint=endpoint,
            field_path=field_path,
            raw_value=raw_value,
            formatted_value=formatted_value,
            fetched_at_utc=ts,
            sha256_proof=digest,
        )
        self._items.append(entry)
        self._by_id[claim_id] = entry
        return claim_id

    @property
    def entries(self) -> list[EvidenceCitation]:
        return list(self._items)

    def verify_texts(self, paragraphs: list[str]) -> GroundingVerificationResult:
        """Verify that every [EV-xx] tag in agent-generated prose resolves to a real ledger entry."""
        referenced: list[str] = []
        for para in paragraphs:
            referenced.extend(_CITATION_TAG_RE.findall(para))

        if not referenced:
            return GroundingVerificationResult(
                total_citations_in_text=0,
                verified_citations=0,
                unresolved_citations=[],
                grounding_score_pct=0.0,
                zero_hallucination_passed=False,
            )

        unresolved = sorted({cid for cid in referenced if cid not in self._by_id})
        verified_count = sum(1 for cid in referenced if cid in self._by_id)
        score = round((verified_count / len(referenced)) * 100.0, 2)
        return GroundingVerificationResult(
            total_citations_in_text=len(referenced),
            verified_citations=verified_count,
            unresolved_citations=unresolved,
            grounding_score_pct=score,
            zero_hallucination_passed=(len(unresolved) == 0 and verified_count > 0),
        )
