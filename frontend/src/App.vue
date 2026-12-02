<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import type {
  ForensicPoolSnapshot,
  InvestigationDossier,
  TreasuryRunwayDossier,
} from "./types"

type ActiveTab = "forensics" | "runway" | "mcp"

const activeTab = ref<ActiveTab>("forensics")
const searchQuery = ref("")
const pools = ref<ForensicPoolSnapshot[]>([])
const loadingPools = ref(false)

const dossier = ref<InvestigationDossier | null>(null)
const loadingDossier = ref(false)
const errorMessage = ref("")
const highlightedCitation = ref<string>("")

// Treasury Runway Monitor state
const treasuryWallet = ref("GThUX1Atko4tqhN2NaiTazWSeFWMuiUvfFnyJyUghFMJ")
const monthlyBurnUsd = ref(25000)
const runwayDossier = ref<TreasuryRunwayDossier | null>(null)
const loadingRunway = ref(false)
const connectedPhantom = ref("")

// MCP Live JSON-RPC Inspector state
const mcpRequestPreview = ref("")
const mcpResponsePreview = ref("")
const loadingMcp = ref(false)

function fmtUsd(val: number): string {
  if (val >= 1_000_000) return `$${(val / 1_000_000).toFixed(2)}M`
  if (val >= 1_000) return `$${(val / 1_000).toFixed(1)}K`
  if (val >= 1) return `$${val.toFixed(2)}`
  return `$${val.toFixed(6)}`
}

async function loadPools(query?: string): Promise<void> {
  loadingPools.value = true
  errorMessage.value = ""
  try {
    const url = query
      ? `/api/agent/pools?q=${encodeURIComponent(query)}&limit=12`
      : `/api/agent/pools?limit=12`
    const resp = await fetch(url)
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
    const data = (await resp.json()) as ForensicPoolSnapshot[]
    pools.value = data
    if (data.length > 0 && (!dossier.value || query !== undefined)) {
      await investigatePool(data[0].pool_address)
    }
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : "Failed to load Solana pools"
  } finally {
    loadingPools.value = false
  }
}

async function investigatePool(poolAddress: string): Promise<void> {
  loadingDossier.value = true
  errorMessage.value = ""
  highlightedCitation.value = ""
  try {
    const resp = await fetch(`/api/agent/investigate/${encodeURIComponent(poolAddress)}`)
    if (!resp.ok) throw new Error(`Investigation failed (HTTP ${resp.status})`)
    dossier.value = (await resp.json()) as InvestigationDossier
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : "Agent investigation failed"
  } finally {
    loadingDossier.value = false
  }
}

async function runTreasuryAudit(): Promise<void> {
  if (!treasuryWallet.value.trim()) return
  loadingRunway.value = true
  errorMessage.value = ""
  try {
    const params = new URLSearchParams({
      wallet: treasuryWallet.value.trim(),
      monthly_burn_usd: String(monthlyBurnUsd.value),
    })
    const resp = await fetch(`/api/agent/treasury-runway?${params.toString()}`)
    if (!resp.ok) throw new Error(`Treasury audit failed (HTTP ${resp.status})`)
    runwayDossier.value = (await resp.json()) as TreasuryRunwayDossier
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : "Treasury runway audit failed"
  } finally {
    loadingRunway.value = false
  }
}

async function connectSolanaWallet(): Promise<void> {
  const anyWin = window as unknown as {
    solana?: { connect: () => Promise<{ publicKey: { toString: () => string } }> }
  }
  if (!anyWin.solana) {
    treasuryWallet.value = "GThUX1Atko4tqhN2NaiTazWSeFWMuiUvfFnyJyUghFMJ"
    await runTreasuryAudit()
    return
  }
  const res = await anyWin.solana.connect()
  const pubkey = res.publicKey.toString()
  connectedPhantom.value = pubkey
  treasuryWallet.value = pubkey
  await runTreasuryAudit()
}

async function executeMcpRpc(method: string, params: Record<string, unknown> = {}): Promise<void> {
  loadingMcp.value = true
  const reqBody = {
    jsonrpc: "2.0",
    id: Date.now() % 10000,
    method,
    params,
  }
  mcpRequestPreview.value = JSON.stringify(reqBody, null, 2)
  try {
    const resp = await fetch("/mcp", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(reqBody),
    })
    const json = await resp.json()
    mcpResponsePreview.value = JSON.stringify(json, null, 2)
  } catch (err) {
    mcpResponsePreview.value = JSON.stringify(
      { error: err instanceof Error ? err.message : "RPC error" },
      null,
      2,
    )
  } finally {
    loadingMcp.value = false
  }
}

const sparklinePath = computed(() => {
  const bars = dossier.value?.move_report.candles ?? []
  if (bars.length < 2) return ""
  const closes = bars.map((b) => b.close)
  const minP = Math.min(...closes)
  const maxP = Math.max(...closes)
  const span = Math.max(1e-12, maxP - minP)
  const w = 520
  const h = 110
  return closes
    .map((c, idx) => {
      const x = (idx / (closes.length - 1)) * w
      const y = h - ((c - minP) / span) * (h - 18) - 9
      return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(" ")
})

function splitCitations(text: string): Array<{ isTag: boolean; value: string }> {
  const parts = text.split(/(\[EV-\d{2,3}\])/g)
  return parts
    .filter((p) => p.length > 0)
    .map((p) => ({
      isTag: /^\[EV-\d{2,3}\]$/.test(p),
      value: p.replace(/^\[|\]$/g, ""),
    }))
}

function selectCitation(cid: string): void {
  highlightedCitation.value = cid
  const row = document.getElementById(`ledger-${cid}`)
  if (row) {
    row.scrollIntoView({ behavior: "smooth", block: "nearest" })
  }
}

onMounted(async () => {
  await loadPools()
  await executeMcpRpc("tools/list")
})
</script>

<template>
  <div class="min-h-screen bg-slate-50 text-slate-900">
    <!-- Top Institutional Masthead -->
    <header class="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div class="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 px-6 py-3.5">
        <div class="flex items-center gap-3.5">
          <div class="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 font-mono text-sm font-bold text-white shadow-sm">
            VM
          </div>
          <div>
            <div class="flex items-center gap-2">
              <h1 class="text-lg font-bold tracking-tight text-slate-900">VeritasMCP</h1>
              <span class="rounded-full bg-blue-50 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-blue-700 ring-1 ring-blue-200">
                MCP JSON-RPC 2.0 · Zero-Hallucination Agent
              </span>
            </div>
            <p class="text-xs text-slate-500">
              Grounded Solana Token Due-Diligence, "Why Did It Move?" Attribution &amp; Multisig Runway Agent
            </p>
          </div>
        </div>

        <!-- Primary Navigation Tabs -->
        <nav class="flex items-center gap-1.5 rounded-xl bg-slate-100 p-1">
          <button
            type="button"
            class="rounded-lg px-3.5 py-1.5 text-xs font-semibold transition"
            :class="activeTab === 'forensics' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'"
            @click="activeTab = 'forensics'"
          >
            Forensic &amp; "Why Did It Move?" Agent
          </button>
          <button
            type="button"
            class="rounded-lg px-3.5 py-1.5 text-xs font-semibold transition"
            :class="activeTab === 'runway' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'"
            @click="activeTab = 'runway'; if (!runwayDossier) runTreasuryAudit()"
          >
            DAO Multisig Runway Monitor
          </button>
          <button
            type="button"
            class="rounded-lg px-3.5 py-1.5 text-xs font-semibold transition"
            :class="activeTab === 'mcp' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'"
            @click="activeTab = 'mcp'"
          >
            Live MCP Protocol Inspector
          </button>
        </nav>

        <!-- Mandatory CoinGecko Data Attribution -->
        <a
          href="https://www.coingecko.com/en/api"
          target="_blank"
          rel="noopener noreferrer"
          class="flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50/80 px-3.5 py-1.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
        >
          <span class="h-2 w-2 rounded-full bg-emerald-500"></span>
          Market &amp; DEX Data Powered by CoinGecko API
        </a>
      </div>
    </header>

    <!-- Error Banner -->
    <div v-if="errorMessage" class="mx-auto mt-4 max-w-[1440px] px-6">
      <div class="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
        {{ errorMessage }}
      </div>
    </div>

    <!-- TAB 1: FORENSIC & WHY DID IT MOVE AGENT -->
    <main v-if="activeTab === 'forensics'" class="mx-auto grid max-w-[1440px] grid-cols-12 gap-5 px-6 py-5">
      <!-- Left Sidebar: Solana Long-Tail & RWA Discovery -->
      <aside class="col-span-12 space-y-4 lg:col-span-3">
        <div class="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div class="mb-2.5 flex items-center justify-between">
            <h2 class="text-xs font-bold uppercase tracking-wider text-slate-500">Solana Target Discovery</h2>
            <span class="font-mono text-[11px] text-blue-600">{{ pools.length }} pools</span>
          </div>
          <form class="flex gap-2" @submit.prevent="loadPools(searchQuery)">
            <input
              v-model="searchQuery"
              type="text"
              placeholder="Search symbol, RWA, or mint..."
              class="w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              class="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
            >
              Scan
            </button>
          </form>

          <div class="mt-2.5 flex flex-wrap gap-1.5">
            <button
              type="button"
              class="rounded-md bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-blue-50 hover:text-blue-700"
              @click="searchQuery = ''; loadPools()"
            >
              Trending Long-Tail
            </button>
            <button
              type="button"
              class="rounded-md bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200 hover:bg-amber-100"
              @click="searchQuery = 'PAXG'; loadPools('PAXG')"
            >
              PAXG Gold RWA
            </button>
            <button
              type="button"
              class="rounded-md bg-indigo-50 px-2 py-1 text-[11px] font-medium text-indigo-800 ring-1 ring-indigo-200 hover:bg-indigo-100"
              @click="searchQuery = 'JUP'; loadPools('JUP')"
            >
              JUP Ecosystem
            </button>
          </div>
        </div>

        <!-- Pool List -->
        <div class="max-h-[680px] space-y-2 overflow-y-auto pr-1">
          <button
            v-for="p in pools"
            :key="p.pool_address"
            type="button"
            class="w-full rounded-xl border p-3 text-left transition"
            :class="
              dossier?.pool.pool_address === p.pool_address
                ? 'border-blue-500 bg-blue-50/50 shadow-sm ring-1 ring-blue-500'
                : 'border-slate-200 bg-white hover:border-slate-300'
            "
            @click="investigatePool(p.pool_address)"
          >
            <div class="flex items-center justify-between">
              <span class="text-sm font-bold text-slate-900">{{ p.pool_name }}</span>
              <span
                class="rounded px-1.5 py-0.5 font-mono text-xs font-semibold"
                :class="p.price_change_h24_pct >= 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'"
              >
                {{ p.price_change_h24_pct >= 0 ? "+" : "" }}{{ p.price_change_h24_pct.toFixed(2) }}%
              </span>
            </div>
            <div class="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
              <span class="uppercase">{{ p.dex_id }}</span>
              <span>TVL {{ fmtUsd(p.reserve_usd) }} · Vol {{ fmtUsd(p.volume_h24_usd) }}</span>
            </div>
          </button>
        </div>
      </aside>

      <!-- Main Forensic Investigation Workspace -->
      <section class="col-span-12 space-y-5 lg:col-span-9">
        <div v-if="loadingDossier && !dossier" class="rounded-2xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-500">
          Running autonomous 4-step MCP tool loop &amp; SHA-256 citation verification...
        </div>

        <template v-if="dossier">
          <!-- Top Grounding Proof + Conviction Summary Strip -->
          <div class="grid grid-cols-1 gap-4 md:grid-cols-4">
            <div class="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-bold uppercase tracking-wider text-emerald-800">Grounding Audit</span>
                <span class="rounded-full bg-emerald-600 px-2 py-0.5 font-mono text-[10px] font-bold text-white">
                  {{ dossier.grounding_check.zero_hallucination_passed ? "0 HALLUCINATIONS" : "CHECK" }}
                </span>
              </div>
              <p class="mt-2 font-mono text-2xl font-extrabold text-emerald-900">
                {{ dossier.grounding_check.grounding_score_pct.toFixed(1) }}%
              </p>
              <p class="mt-1 text-xs text-emerald-800">
                {{ dossier.grounding_check.verified_citations }}/{{ dossier.grounding_check.total_citations_in_text }} claims SHA-256 verified
              </p>
            </div>

            <div class="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <span class="text-[11px] font-bold uppercase tracking-wider text-slate-500">Agent Conviction</span>
              <div class="mt-2 flex items-baseline justify-between">
                <span class="font-mono text-2xl font-extrabold text-slate-900">
                  {{ dossier.overall_conviction_score.toFixed(1) }}<span class="text-sm font-normal text-slate-400">/100</span>
                </span>
                <span
                  class="rounded-md px-2 py-0.5 font-mono text-[11px] font-bold"
                  :class="{
                    'bg-emerald-100 text-emerald-800': dossier.action_recommendation === 'ACCUMULATE_GUARDED',
                    'bg-amber-100 text-amber-800': dossier.action_recommendation === 'WATCH_ONLY',
                    'bg-rose-100 text-rose-800': dossier.action_recommendation === 'AVOID_HIGH_RISK',
                  }"
                >
                  {{ dossier.action_recommendation }}
                </span>
              </div>
              <p class="mt-1 text-xs text-slate-500">{{ dossier.investigation_id }}</p>
            </div>

            <div class="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <span class="text-[11px] font-bold uppercase tracking-wider text-slate-500">Solana Mint Forensics</span>
              <div class="mt-2 flex items-baseline justify-between">
                <span class="font-mono text-2xl font-extrabold text-slate-900">
                  {{ dossier.mint_audit.trust_score.toFixed(0) }}<span class="text-sm font-normal text-slate-400">/100</span>
                </span>
                <span class="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                  {{ dossier.mint_audit.token_standard }}
                </span>
              </div>
              <p class="mt-1 text-xs text-slate-600">
                Mint: <b>{{ dossier.mint_audit.mint_authority_revoked ? "REVOKED" : "ACTIVE" }}</b> ·
                Freeze: <b>{{ dossier.mint_audit.freeze_authority_revoked ? "REVOKED" : "ACTIVE" }}</b>
              </p>
            </div>

            <div class="flex flex-col justify-between rounded-2xl border border-blue-200 bg-blue-50/50 p-4">
              <div>
                <span class="text-[11px] font-bold uppercase tracking-wider text-blue-800">Solana Execution Guard</span>
                <p class="mt-1 text-sm font-bold text-slate-900">{{ dossier.pool.pool_name }}</p>
                <p class="text-xs text-slate-600">TVL {{ fmtUsd(dossier.pool.reserve_usd) }} · 24h {{ fmtUsd(dossier.pool.volume_h24_usd) }}</p>
              </div>
              <a
                :href="dossier.guarded_jupiter_url"
                target="_blank"
                rel="noopener noreferrer"
                class="mt-2 inline-flex items-center justify-center rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Execute Guarded Jupiter Swap ↗
              </a>
            </div>
          </div>

          <!-- "Why Did It Move?" Quantitative Attribution + OHLCV Impulse -->
          <div class="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-7">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 class="text-sm font-bold text-slate-900">"Why Did It Move?" Quantitative Factor Attribution</h3>
                  <p class="text-xs text-slate-500">Orthogonal decomposition of 24h swap tape, reserve velocity &amp; candle wicks</p>
                </div>
                <span class="rounded-lg bg-indigo-50 px-2.5 py-1 font-mono text-xs font-bold text-indigo-800 ring-1 ring-indigo-200">
                  Regime: {{ dossier.move_report.regime }}
                </span>
              </div>

              <div class="mt-4 space-y-3.5">
                <div
                  v-for="drv in dossier.move_report.drivers"
                  :key="drv.driver_name"
                  class="rounded-xl border border-slate-100 bg-slate-50/70 p-3"
                >
                  <div class="flex items-center justify-between text-xs">
                    <div class="flex items-center gap-2">
                      <span class="font-bold text-slate-800">{{ drv.driver_name }}</span>
                      <button
                        type="button"
                        class="rounded bg-blue-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-blue-800 hover:bg-blue-200"
                        @click="selectCitation(drv.citation_id)"
                      >
                        [{{ drv.citation_id }}]
                      </button>
                    </div>
                    <span class="font-mono font-bold text-slate-900">
                      {{ drv.impact_weight_pct.toFixed(1) }}% weight · {{ drv.direction }}
                    </span>
                  </div>
                  <div class="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-200">
                    <div
                      class="h-full rounded-full transition-all"
                      :class="{
                        'bg-emerald-500': drv.direction === 'BULLISH',
                        'bg-rose-500': drv.direction === 'BEARISH',
                        'bg-blue-500': drv.direction === 'NEUTRAL',
                      }"
                      :style="{ width: `${Math.min(100, drv.impact_weight_pct)}%` }"
                    ></div>
                  </div>
                  <p class="mt-1.5 text-xs text-slate-600">{{ drv.explanation }}</p>
                </div>
              </div>
            </div>

            <!-- OHLCV Impulse Sparkline + ReAct MCP Tool Trace -->
            <div class="space-y-5 lg:col-span-5">
              <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div class="flex items-center justify-between">
                  <h3 class="text-sm font-bold text-slate-900">CoinGecko OHLCV Impulse ({{ dossier.move_report.candles.length }} bars)</h3>
                  <span class="font-mono text-xs font-semibold text-blue-700">
                    z = {{ dossier.move_report.volatility_zscore >= 0 ? "+" : "" }}{{ dossier.move_report.volatility_zscore.toFixed(2) }}σ
                  </span>
                </div>
                <svg viewBox="0 0 520 110" class="mt-3 h-28 w-full rounded-xl bg-slate-50 p-2 ring-1 ring-slate-100">
                  <path
                    v-if="sparklinePath"
                    :d="sparklinePath"
                    fill="none"
                    stroke="#2563eb"
                    stroke-width="2.5"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
                <div class="mt-2.5 grid grid-cols-3 gap-2 text-center text-xs">
                  <div class="rounded-lg bg-slate-50 p-2">
                    <span class="block text-[10px] uppercase text-slate-400">24h Buy Ratio</span>
                    <span class="font-mono font-bold text-slate-800">{{ (dossier.move_report.orderflow_buy_ratio_h24 * 100).toFixed(1) }}%</span>
                  </div>
                  <div class="rounded-lg bg-slate-50 p-2">
                    <span class="block text-[10px] uppercase text-slate-400">Vol / TVL</span>
                    <span class="font-mono font-bold text-slate-800">{{ dossier.move_report.volume_to_reserve_multiple.toFixed(2) }}x</span>
                  </div>
                  <div class="rounded-lg bg-slate-50 p-2">
                    <span class="block text-[10px] uppercase text-slate-400">Upper Wick</span>
                    <span class="font-mono font-bold text-slate-800">{{ dossier.move_report.upper_wick_exhaustion_pct.toFixed(1) }}%</span>
                  </div>
                </div>
              </div>

              <!-- Autonomous ReAct MCP Tool Call Trace -->
              <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 class="text-sm font-bold text-slate-900">Autonomous MCP Tool Execution Trace</h3>
                <div class="mt-3 space-y-2.5">
                  <div
                    v-for="tr in dossier.tool_traces"
                    :key="tr.step"
                    class="rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <div class="flex items-center justify-between">
                      <span class="font-mono font-bold text-blue-700">{{ tr.step }}. {{ tr.tool_name }}</span>
                      <span class="font-mono text-[11px] text-slate-400">{{ tr.duration_ms.toFixed(0) }} ms</span>
                    </div>
                    <p class="mt-1 text-slate-600">{{ tr.summary_output }}</p>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Grounded Memo with Clickable [EV-xx] Citations -->
          <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div class="flex items-center justify-between">
              <h3 class="text-sm font-bold text-slate-900">Grounded Forensic Investment &amp; Risk Memo</h3>
              <span class="text-xs text-slate-500">Click any <code class="font-mono text-blue-700">[EV-xx]</code> badge to inspect raw API proof</span>
            </div>
            <div class="mt-3 space-y-2.5 text-sm leading-relaxed text-slate-700">
              <p v-for="(para, idx) in dossier.grounded_memo_paragraphs" :key="idx" class="rounded-xl bg-slate-50 p-3">
                <template v-for="(seg, sIdx) in splitCitations(para)" :key="sIdx">
                  <button
                    v-if="seg.isTag"
                    type="button"
                    class="mx-0.5 inline-flex items-center rounded bg-blue-600 px-1.5 py-0.5 font-mono text-[11px] font-bold text-white hover:bg-blue-700"
                    @click="selectCitation(seg.value)"
                  >
                    [{{ seg.value }}]
                  </button>
                  <span v-else>{{ seg.value }}</span>
                </template>
              </p>
            </div>
          </div>

          <!-- Cryptographic SHA-256 Evidence Ledger -->
          <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 class="text-sm font-bold text-slate-900">Cryptographic Provenance Evidence Ledger ({{ dossier.evidence_ledger.length }} Verified Claims)</h3>
            <div class="mt-3 overflow-x-auto">
              <table class="w-full text-left text-xs">
                <thead class="border-b border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500">
                  <tr>
                    <th class="px-3 py-2">Claim ID</th>
                    <th class="px-3 py-2">Source System</th>
                    <th class="px-3 py-2">Endpoint / RPC Method</th>
                    <th class="px-3 py-2">Field Path</th>
                    <th class="px-3 py-2">Grounded Value</th>
                    <th class="px-3 py-2">SHA-256 Digest</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100">
                  <tr
                    v-for="ev in dossier.evidence_ledger"
                    :id="`ledger-${ev.claim_id}`"
                    :key="ev.claim_id"
                    :class="highlightedCitation === ev.claim_id ? 'bg-blue-50 ring-1 ring-blue-400' : 'hover:bg-slate-50'"
                  >
                    <td class="px-3 py-2 font-mono font-bold text-blue-700">[{{ ev.claim_id }}]</td>
                    <td class="px-3 py-2 font-medium text-slate-700">{{ ev.source_system }}</td>
                    <td class="max-w-[260px] truncate px-3 py-2 font-mono text-[11px] text-slate-500">{{ ev.endpoint }}</td>
                    <td class="px-3 py-2 font-mono text-[11px] text-slate-600">{{ ev.field_path }}</td>
                    <td class="px-3 py-2 font-mono font-semibold text-slate-900">{{ ev.formatted_value }}</td>
                    <td class="px-3 py-2 font-mono text-[11px] text-emerald-700">{{ ev.sha256_proof }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </template>
      </section>
    </main>

    <!-- TAB 2: DAO MULTISIG & TREASURY RUNWAY MONITOR -->
    <main v-else-if="activeTab === 'runway'" class="mx-auto max-w-[1440px] space-y-5 px-6 py-5">
      <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="flex flex-wrap items-end justify-between gap-4">
          <div class="flex-1 min-w-[280px]">
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">
              Solana DAO / Squads Multisig Treasury Address
            </label>
            <input
              v-model="treasuryWallet"
              type="text"
              class="mt-1.5 w-full rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2 font-mono text-xs focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>
          <div class="w-56">
            <label class="block text-xs font-bold uppercase tracking-wider text-slate-500">
              Monthly USD Burn Rate
            </label>
            <select
              v-model.number="monthlyBurnUsd"
              class="mt-1.5 w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-xs font-semibold"
              @change="runTreasuryAudit()"
            >
              <option :value="10000">$10,000 / month</option>
              <option :value="25000">$25,000 / month</option>
              <option :value="50000">$50,000 / month</option>
              <option :value="100000">$100,000 / month</option>
            </select>
          </div>
          <div class="flex gap-2">
            <button
              type="button"
              class="rounded-xl bg-blue-600 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-blue-700"
              @click="runTreasuryAudit()"
            >
              {{ loadingRunway ? "Auditing Mainnet..." : "Run Autonomous Runway Audit" }}
            </button>
            <button
              type="button"
              class="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              @click="connectSolanaWallet()"
            >
              {{ connectedPhantom ? `Connected: ${connectedPhantom.slice(0, 6)}...` : "Connect Phantom / Solflare" }}
            </button>
          </div>
        </div>
      </div>

      <template v-if="runwayDossier">
        <div class="grid grid-cols-1 gap-4 md:grid-cols-4">
          <div class="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <span class="text-[11px] font-bold uppercase text-slate-500">Spot Paper Value</span>
            <p class="mt-2 font-mono text-2xl font-extrabold text-slate-900">{{ fmtUsd(runwayDossier.total_spot_usd) }}</p>
            <p class="mt-1 text-xs text-slate-500">{{ runwayDossier.positions.length }} priced Solana assets</p>
          </div>
          <div class="rounded-2xl border border-blue-200 bg-blue-50/50 p-4">
            <span class="text-[11px] font-bold uppercase text-blue-800">AMM Realizable Value</span>
            <p class="mt-2 font-mono text-2xl font-extrabold text-blue-950">{{ fmtUsd(runwayDossier.total_realizable_usd) }}</p>
            <p class="mt-1 text-xs text-blue-800">Stablecoin Floor: {{ runwayDossier.stablecoin_share_pct.toFixed(1) }}%</p>
          </div>
          <div class="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <span class="text-[11px] font-bold uppercase text-slate-500">Base Runway ({{ fmtUsd(runwayDossier.monthly_burn_usd) }}/mo)</span>
            <p class="mt-2 font-mono text-2xl font-extrabold text-slate-900">{{ runwayDossier.base_runway_months.toFixed(1) }} mos</p>
            <p class="mt-1 text-xs text-amber-700">-60% Crash Runway: {{ runwayDossier.severe_crash_runway_months.toFixed(1) }} mos</p>
          </div>
          <div class="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4">
            <span class="text-[11px] font-bold uppercase text-emerald-800">Playbook Grounding</span>
            <p class="mt-2 font-mono text-2xl font-extrabold text-emerald-900">{{ runwayDossier.grounding_check.grounding_score_pct.toFixed(1) }}%</p>
            <p class="mt-1 text-xs text-emerald-800">{{ runwayDossier.grounding_check.verified_citations }} verified RPC/CoinGecko claims</p>
          </div>
        </div>

        <div class="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <!-- Stress Scenarios + Autonomous Playbook -->
          <div class="space-y-5 lg:col-span-6">
            <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 class="text-sm font-bold text-slate-900">Treasury Survival Stress Matrix</h3>
              <div class="mt-3 space-y-2.5">
                <div
                  v-for="sc in runwayDossier.scenarios"
                  :key="sc.scenario_name"
                  class="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs"
                >
                  <div>
                    <p class="font-bold text-slate-800">{{ sc.scenario_name }}</p>
                    <p class="text-slate-500">Effective Liquidity: {{ fmtUsd(sc.effective_treasury_usd) }}</p>
                  </div>
                  <div class="text-right">
                    <span class="block font-mono text-base font-extrabold text-slate-900">{{ sc.runway_months.toFixed(1) }} mos</span>
                    <span
                      class="inline-block rounded px-1.5 py-0.5 font-mono text-[10px] font-bold"
                      :class="{
                        'bg-emerald-100 text-emerald-800': sc.status === 'HEALTHY',
                        'bg-amber-100 text-amber-800': sc.status === 'WARNING',
                        'bg-rose-100 text-rose-800': sc.status === 'CRITICAL',
                      }"
                    >
                      {{ sc.status }}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 class="text-sm font-bold text-slate-900">Autonomous Grounded Treasury Playbook</h3>
              <ul class="mt-3 space-y-2.5 text-xs leading-relaxed text-slate-700">
                <li v-for="(line, i) in runwayDossier.autonomous_playbook" :key="i" class="rounded-xl bg-slate-50 p-3">
                  {{ line }}
                </li>
              </ul>
            </div>
          </div>

          <!-- Asset Table -->
          <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-6">
            <h3 class="text-sm font-bold text-slate-900">On-Chain Treasury Positions &amp; Pool Exit Haircuts</h3>
            <div class="mt-3 overflow-x-auto">
              <table class="w-full text-left text-xs">
                <thead class="border-b border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500">
                  <tr>
                    <th class="px-3 py-2">Asset</th>
                    <th class="px-3 py-2">Tier</th>
                    <th class="px-3 py-2">Spot USD</th>
                    <th class="px-3 py-2">Pool TVL</th>
                    <th class="px-3 py-2">Haircut</th>
                    <th class="px-3 py-2">Realizable</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100">
                  <tr v-for="pos in runwayDossier.positions" :key="pos.mint_address">
                    <td class="px-3 py-2 font-bold text-slate-900">{{ pos.symbol }}</td>
                    <td class="px-3 py-2 font-mono text-[10px] text-slate-600">{{ pos.tier }}</td>
                    <td class="px-3 py-2 font-mono">{{ fmtUsd(pos.spot_value_usd) }}</td>
                    <td class="px-3 py-2 font-mono text-slate-500">{{ fmtUsd(pos.deepest_pool_reserve_usd) }}</td>
                    <td class="px-3 py-2 font-mono text-rose-600">-{{ pos.liquidation_haircut_pct.toFixed(2) }}%</td>
                    <td class="px-3 py-2 font-mono font-bold text-emerald-700">{{ fmtUsd(pos.realizable_value_usd) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </template>
    </main>

    <!-- TAB 3: LIVE MCP PROTOCOL INSPECTOR -->
    <main v-else class="mx-auto max-w-[1440px] space-y-5 px-6 py-5">
      <div class="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 class="text-base font-bold text-slate-900">Native Model Context Protocol (MCP) JSON-RPC 2.0 Console</h2>
            <p class="text-xs text-slate-500">
              Connect Claude Desktop, Cursor, or any MCP host via <code class="font-mono text-blue-700">POST /mcp</code> or <code class="font-mono text-blue-700">python -m app.mcp_stdio</code>
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              class="rounded-lg bg-slate-800 px-3.5 py-2 font-mono text-xs font-semibold text-white hover:bg-slate-900"
              @click="executeMcpRpc('initialize')"
            >
              RPC: initialize
            </button>
            <button
              type="button"
              class="rounded-lg bg-blue-600 px-3.5 py-2 font-mono text-xs font-semibold text-white hover:bg-blue-700"
              @click="executeMcpRpc('tools/list')"
            >
              RPC: tools/list
            </button>
            <button
              v-if="dossier"
              type="button"
              class="rounded-lg bg-emerald-600 px-3.5 py-2 font-mono text-xs font-semibold text-white hover:bg-emerald-700"
              @click="executeMcpRpc('tools/call', { name: 'veritas_investigate_pool', arguments: { pool_address: dossier.pool.pool_address } })"
            >
              RPC: tools/call (veritas_investigate_pool)
            </button>
          </div>
        </div>

        <div class="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div>
            <span class="text-xs font-bold uppercase text-slate-500">MCP JSON-RPC Request</span>
            <pre class="mt-1.5 max-h-[460px] overflow-auto rounded-xl bg-slate-900 p-4 font-mono text-xs text-emerald-300">{{ mcpRequestPreview }}</pre>
          </div>
          <div>
            <span class="text-xs font-bold uppercase text-slate-500">MCP JSON-RPC Response {{ loadingMcp ? "(Running...)" : "" }}</span>
            <pre class="mt-1.5 max-h-[460px] overflow-auto rounded-xl bg-slate-900 p-4 font-mono text-xs text-sky-200">{{ mcpResponsePreview }}</pre>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>
