"""Environment configuration loader for VeritasMCP."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv_file(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip()
        v = val.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


@dataclass(frozen=True)
class VeritasSettings:
    coingecko_api_key: str
    coingecko_api_tier: str
    coingecko_mcp_url: str
    solana_rpc_url: str
    cache_ttl_sec: int
    sqlite_path: Path

    @classmethod
    def from_env(cls) -> VeritasSettings:
        project_root = Path(__file__).resolve().parents[2]
        _load_dotenv_file(project_root / ".env")
        data_dir = project_root / "backend" / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            coingecko_api_key=os.environ.get("COINGECKO_API_KEY", "").strip(),
            coingecko_api_tier=os.environ.get("COINGECKO_API_TIER", "demo").strip().lower(),
            coingecko_mcp_url=os.environ.get(
                "COINGECKO_MCP_URL", "https://mcp.pro-api.coingecko.com/mcp"
            ).strip(),
            solana_rpc_url=os.environ.get(
                "SOLANA_RPC_URL", "https://solana-rpc.publicnode.com"
            ).strip(),
            cache_ttl_sec=max(30, int(os.environ.get("VERITAS_CACHE_TTL", "240"))),
            sqlite_path=data_dir / "veritas_cache.db",
        )
