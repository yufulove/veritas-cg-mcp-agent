# VeritasMCP — Grounded Solana Forensic AI Agent, "Why Did It Move?" Attribution & DAO Multisig Runway Monitor

> Built from scratch during December 1–15, 2026 for the **CoinGecko × Superteam "Long Tail" Hackathon** (**Track: AI Agents**).  
> 🎥 **2-Minute YouTube Walkthrough**: **[https://youtu.be/IhA8nM3WazQ](https://youtu.be/IhA8nM3WazQ)** *(1080p MP4 also in [v1.0.0 Release](https://github.com/yufulove/veritas-cg-mcp-agent/releases/tag/v1.0.0))*  
> 📊 Market prices, DEX pool reserves, 24h swap orderflow, and OHLCV candlesticks are powered by the **[CoinGecko API](https://www.coingecko.com/en/api)** & **Model Context Protocol (MCP)**.

---

## Why VeritasMCP Exists (Zero-Hallucination Financial Agents)

Most crypto "AI agents" wrap an LLM prompt around unverified chat text—inventing numbers, hallucinating token safety, and misreporting paper spot balances as liquid DAO runway.

**VeritasMCP** solves the core reliability problem for on-chain AI agents on Solana:

1. **Cryptographic Provenance Grounding (`EvidenceLedger`)**: Every tool execution records an immutable `EvidenceCitation` (`claim_id`, `source_system`, `endpoint`, `field_path`, `raw_value`, `sha256_proof`). A deterministic **Grounding Verifier** checks every `[EV-xx]` citation in the generated memo and guarantees **`100.0%` grounded claims (`0` hallucinations)**.
2. **Quantitative "Why Did It Move?" Decomposition**: Instead of generic price commentary, VeritasMCP decomposes 1h/24h Solana long-tail pool moves into four orthogonal drivers—**Orderflow Buy/Sell Skew**, **Pool Reserve Turnover Velocity**, **OHLCV Return Z-Score ($\sigma$)**, and **Intraday Upper-Wick Rejection**—classifying regimes (`ORGANIC_ACCUMULATION`, `THIN_POOL_SQUEEZE`, `LIQUIDITY_DRAIN_WARNING`, `LEVERAGED_BREAKOUT`).
3. **Autonomous Solana DAO / Multisig Runway Monitor**: Audits any Solana Squads/treasury address on Mainnet, prices every SPL holding against live CoinGecko pool depth, deducts constant-product (`x * y = k`) liquidation haircuts on thin long-tail tokens, and simulates **Months of Runway** across Base, `-35% Bear`, and `-60% Crash` shocks.
4. **Native MCP JSON-RPC 2.0 Server (`POST /mcp` + `stdio`)**: Works both as a standalone forensic web workstation and as a plug-and-play **MCP Server** (`initialize`, `tools/list`, `tools/call`) for Claude Desktop, Cursor, and autonomous agent frameworks.

---

## Product Screenshots

### 1. Grounded Forensic Investigator & "Why Did It Move?" Factor Attribution
![Forensic Investigator & Attribution](docs/screenshots/01_forensic_investigator.png)

### 2. Autonomous Solana DAO Multisig Runway & Stress Simulator
![DAO Multisig Runway Monitor](docs/screenshots/02_dao_runway_monitor.png)

### 3. Live Model Context Protocol (MCP) JSON-RPC 2.0 Inspector
![Live MCP Protocol Inspector](docs/screenshots/03_mcp_protocol_inspector.png)

---

## How CoinGecko API Is Used

VeritasMCP is powered end-to-end by live **CoinGecko API v3 / Onchain DEX API** data (`backend/app/clients/coingecko.py`) and exposes it through structured MCP tools (`backend/app/mcp_server.py`):

- **Long-Tail & Tokenized RWA Discovery** (`/onchain/networks/solana/trending_pools` & `/onchain/search/pools?network=solana`): Discovers active Solana memecoins, AI ecosystem tokens, and tokenized real-world assets (`PAXG`, etc.) with real-time `base_token_price_usd`, `fdv_usd`, `reserve_in_usd`, and 24h swap volume.
- **"Why Did It Move?" Orderflow & Multi-Window Price Attribution** (`/onchain/networks/solana/pools/{pool_address}`): Extracts `m5`, `h1`, `h6`, and `h24` price changes alongside `transactions.h1` and `transactions.h24` (`buys` vs `sells`) to quantify real swap tape pressure vs thin-pool turnover.
- **OHLCV Volatility Z-Score & Wick Forensics** (`/onchain/networks/solana/pools/{pool_address}/ohlcv/hour` with automatic `15m` fallback for newly launched pools): Computes latest candle return z-scores ($\sigma$) and 6-bar upper-wick exhaustion ratios.
- **DAO Treasury Token-to-Pool Depth Pricing** (`/onchain/networks/solana/tokens/{mint}/pools`): Locates the deepest Solana liquidity pool for every SPL token held by a DAO multisig to compute realistic AMM exit haircuts.
- **Demo/Pro API Key + CoinGecko MCP Compatibility**: Supports `COINGECKO_API_KEY` (`demo` or `pro` headers) and `COINGECKO_MCP_URL` (`https://mcp.pro-api.coingecko.com/mcp`) via `.env`, backed by a thread-safe SQLite TTL cache.

---

## How Solana Is Used

VeritasMCP integrates directly with **Solana Mainnet JSON-RPC** (`backend/app/clients/solana_rpc.py`) and **Solana Actions / Blinks**:

1. **SPL Token & Token-2022 Contract Forensics (`getAccountInfo` `jsonParsed`)**: Inspects program ownership (`Tokenkeg...` vs `TokenzQd...` Token-2022), verifies whether `mintAuthority` and `freezeAuthority` are permanently revoked on-chain, and detects Token-2022 `transferFeeConfig` basis-point taxes.
2. **Whale Concentration Audit (`getTokenLargestAccounts`)**: Evaluates Top-5 and Top-10 holder supply concentration to flag insider distribution risk.
3. **Live Multisig & Wallet Treasury Scanning (`getBalance` + `getTokenAccountsByOwner` + Phantom/Solflare Connect)**: Connects to Phantom/Solflare via `window.solana` or audits any Base58 Solana multisig address live on Mainnet.
4. **Solana Actions / Blinks (`GET /actions.json` & `/api/actions/investigate/{pool_address}`) + Guarded Jupiter Routing**: Publishes Solana Action v2.2.1 metadata for any audited pool and generates slippage-guarded Jupiter swap links (`?slippageBps=...`).

---

## Quick Start (Clone & Run in 60 Seconds)

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** & `npm`

### 1. Configure Environment
```bash
cp .env.example .env
# Optional: add your CoinGecko Demo or Pro API Key in .env (never committed to Git)
```

### 2. Install Backend & Run Automated Tests
```bash
cd backend
pip install -r requirements.txt
pytest -v
```

### 3. Build Frontend & Start Unified Server
```bash
cd ../frontend
npm install
npm run build

cd ../backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8091
```
Open **`http://127.0.0.1:8091`** in your browser.

### 4. Connect as an External MCP Server (`Claude Desktop` / `Cursor`)
```json
{
  "mcpServers": {
    "veritas-coingecko-solana": {
      "command": "python",
      "args": ["-m", "app.mcp_stdio"],
      "cwd": "/path/to/veritas-cg-mcp-agent/backend"
    }
  }
}
```

---

## Data Attribution

Market data, DEX pool reserves, and OHLCV historical candles are powered by the **[CoinGecko API](https://www.coingecko.com/en/api)**.
