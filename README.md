# Call QA, Triage Webhook & Telemetry Prototype

A lightweight **FastAPI + SQLite** service demonstrating contact-center AI workflow integration. It ingests simulated CCaaS call events via webhook, enriches caller context from a local SQLite CRM table, calls an OpenAI-compatible LLM endpoint to produce a strict JSON containment/transfer decision and QA rubric score, logs per-interaction telemetry (latency, token usage, estimated cost, and compliance flags) to SQLite, and serves a single-page live metrics dashboard.

This is a prototype, not a production call-recording or compliance system. The model evaluates the transcript supplied to the webhook; the service does not connect to a telephony provider or verify caller identity itself. For the recorded local-model run, see [Results.md](Results.md).

## Architecture

```text
CCaaS / Call Event (POST /webhook/call-event)
        │
        ▼
  Mock CRM Lookup (SQLite: crm_customers)
        │
        ▼
  LLM QA & Triage Engine (OpenAI-compatible REST API)
   ├─ Strips <think> tags & fences; validates strict Pydantic JSON
   └─ Retries once on malformed output; logs ERROR fallback if still invalid
        │
        ▼
  Telemetry Store (SQLite: call_telemetry) ──► Live Dashboard (GET /) & KPIs (GET /metrics)
```

## Tech Stack & Dependencies

- **Language:** Python 3.12+
- **Database:** Standard-library `sqlite3` (`telemetry.db`)
- **Packages (`requirements.txt`):** `fastapi`, `uvicorn[standard]`, `openai`, `pydantic`, `httpx` (minimal footprint; no heavy ORMs or Node/React build step)

## Project Structure

- `README.md` — Documentation and implementation specification
- `requirements.txt` — Minimal Python dependencies
- `db.py` — SQLite schema initialization, CRM customer lookup, telemetry inserts, and aggregate queries
- `qa_engine.py` — OpenAI-compatible LLM invocation, prompt construction, reasoning-tag stripping, strict Pydantic JSON validation with 1 automatic repair retry, and error fallback
- `app.py` — FastAPI application exposing REST endpoints and the single-page HTML dashboard
- `sample_calls.json` — 5 realistic contact-center call transcripts and metadata for testing
- `seed_demo.py` — CLI script that posts `sample_calls.json` to the webhook (or runs directly with `--direct`) and prints a formatted summary table
- `Results.md` — Observed end-to-end results from a localhost-hosted LLM run

## Quick Start

### 1. Create a virtual environment & install dependencies

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure the LLM endpoint (optional)
Defaults target a local `llama-server` OpenAI-compatible endpoint. The app uses the OpenAI Python SDK and sends the transcript and CRM context to the configured endpoint. Set the environment variables **in the same terminal that starts Uvicorn**. Do not commit API keys.

| Variable | Default | Description |
| :--- | :--- | :--- |
| `OPENAI_BASE_URL` | `http://127.0.0.1:8080/v1` | OpenAI-compatible API base URL |
| `OPENAI_API_KEY` | `none` | API key (`none` for local servers) |
| `LLM_MODEL` | `qwen4-35b-a3b-uncensored` | Model ID to invoke |
| `COST_INPUT_PER_1M` | `0.15` | Simulated input cost (USD / 1M tokens) |
| `COST_OUTPUT_PER_1M` | `0.60` | Simulated output cost (USD / 1M tokens) |

#### Use your own provider

Testers can use their own API credentials and a provider endpoint compatible
with this app's OpenAI chat-completions request. Provider usage fees, rate
limits, data-retention terms, and model behavior are governed by that provider;
the prototype's cost-per-token settings are estimates only.

**Claude API (Anthropic):** Anthropic documents an OpenAI SDK compatibility
layer. Create a Claude Developer API key, set it as `OPENAI_API_KEY`, and
select an available Claude model. For example, in PowerShell:

```powershell
$env:OPENAI_BASE_URL = "https://api.anthropic.com/v1/"
$env:OPENAI_API_KEY = $env:ANTHROPIC_API_KEY
$env:LLM_MODEL = "claude-sonnet-4-6"
```

Set `ANTHROPIC_API_KEY` securely in your shell before this step; do not put the
literal key in a script, README, or source file. Check Anthropic's current
[OpenAI SDK compatibility documentation](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk)
for supported models and limitations. Anthropic describes this compatibility
layer primarily for testing and comparison; use its native API if you need
Claude-specific features or production-grade integration.

**GitHub Copilot:** A Copilot subscription is not an OpenAI-compatible API
key/base URL that can be plugged into this prototype. GitHub Models, which was
a separate inference service, was retired on July 30, 2026; it was not the
Copilot API. To build a Copilot-specific integration, use a currently
supported Copilot SDK/product integration and adapt `qa_engine.py` to its
supported authentication and request flow; changing these environment
variables alone is not sufficient. See the [GitHub Copilot documentation](https://docs.github.com/en/copilot)
and the [Copilot SDK](https://github.com/microsoft/copilot-sdk) for supported
integration options; using the SDK would require adapting this prototype and
its minimal dependency set.
For a compatible hosted inference endpoint instead, choose a provider such as
[Azure AI Foundry](https://ai.azure.com/) and use the endpoint, model name, and
credential supplied for your deployment.

### 3. Start the server & run verification

Start FastAPI:
```bash
uvicorn app:app --host 127.0.0.1 --port 8000
```

In a second terminal, seed the 5 sample calls and verify non-zero KPIs:
```bash
python seed_demo.py
```

To evaluate and store the sample calls without a running HTTP server:
```bash
python seed_demo.py --direct
```

Open **`http://127.0.0.1:8000`** in a browser to view total calls, containment
rate, average QA score, latency, estimated cost per call, and the latest 20
evaluations. The Refresh button fetches fresh data from `/metrics`. All calls,
including invalid model-output fallbacks, are persisted to `telemetry.db`.

The locally hosted model run and observed output are documented in
[Results.md](Results.md). Model-generated decisions and scores can vary.

## API Endpoints (`app.py`)

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Self-contained HTML dashboard (vanilla HTML/CSS + inline JS fetching `/metrics` with a Refresh button) showing KPI cards and the latest 20 calls with color-coded decision badges |
| `GET` | `/health` | Returns `{"status": "ok", "model": ..., "base_url": ...}` |
| `GET` | `/crm/{phone}` | Returns the mock CRM customer record or `404` |
| `POST` | `/webhook/call-event` | Accepts `CallEventIn` (`call_id`, `queue_name`, `caller_phone`, `transcript`), enriches from `crm_customers` (falling back to `account_tier="unknown"`), runs `evaluate_call(...)`, persists to `call_telemetry` (returning `409` cleanly on duplicate `call_id`), and returns the structured evaluation + telemetry metrics |
| `GET` | `/metrics` | Returns JSON aggregates: `total_calls`, `containment_rate_pct`, `avg_qa_score`, `avg_latency_ms`, `compliance_rate_pct`, `total_est_cost_usd`, `avg_cost_per_call_usd`, and `recent_calls` (latest 20) |

`POST /webhook/call-event` responds with HTTP 409 when `call_id` is already
stored. Unknown phone numbers are accepted and evaluated with
`account_tier="unknown"`.

### Example Webhook Request

```bash
curl -X POST http://127.0.0.1:8000/webhook/call-event \
  -H "Content-Type: application/json" \
  -d '{
    "call_id": "call-1001",
    "queue_name": "billing_support",
    "caller_phone": "+15550101001",
    "transcript": "Bot: Thanks for calling support, how can I help?\nCaller: Just checking my invoice balance.\nBot: Verified your account—your current balance is $42.50 due May 15.\nCaller: Got it, thanks!"
  }'
```

## Implementation Specification

### Database Schema (`db.py`)
`init_db()` initializes two tables in `telemetry.db` on startup and seeds 4–5 mock CRM records matching `sample_calls.json` if `crm_customers` is empty:

- **`crm_customers`**: `phone TEXT PRIMARY KEY`, `customer_name TEXT NOT NULL`, `account_tier TEXT NOT NULL` (`standard`, `vip`, `at_risk`), `open_ticket_id TEXT`, `notes TEXT`
- **`call_telemetry`**: `id INTEGER PRIMARY KEY AUTOINCREMENT`, `call_id TEXT NOT NULL UNIQUE`, `created_at TEXT NOT NULL` (ISO-8601 UTC), `queue_name TEXT NOT NULL`, `caller_phone TEXT NOT NULL`, `account_tier TEXT`, `transcript TEXT NOT NULL`, `decision TEXT NOT NULL` (`CONTAINED` | `TRANSFER_HUMAN` | `ERROR`), `transfer_reason TEXT`, `intent TEXT NOT NULL`, `qa_score INTEGER NOT NULL` (`0`–`100`), `sentiment TEXT NOT NULL` (`positive` | `neutral` | `frustrated`), `compliance_pass INTEGER NOT NULL` (`1` or `0`), `compliance_notes TEXT`, `summary TEXT NOT NULL`, `latency_ms REAL NOT NULL`, `prompt_tokens INTEGER NOT NULL`, `completion_tokens INTEGER NOT NULL`, `est_cost_usd REAL NOT NULL`, `raw_json TEXT NOT NULL`

### Structured Output & Reliability (`qa_engine.py`)
The `CallEvaluation` Pydantic model enforces:
- `intent`: short `snake_case` label (e.g., `billing_dispute`, `password_reset`, `order_status`, `cancellation_request`)
- `decision`: `"CONTAINED"` or `"TRANSFER_HUMAN"`
- `transfer_reason`: string or `null` (required when `TRANSFER_HUMAN`, e.g., `"vip_escalation"`, `"billing_refund_over_limit"`, `"frustrated_caller"`)
- `qa_score`: integer `0..100`
- `sentiment`: `"positive"` | `"neutral"` | `"frustrated"`
- `compliance_pass`: boolean
- `compliance_notes`: short explanation of QA rubric pass/miss (greeting, identity verification, policy adherence, resolution clarity)
- `summary`: 1-sentence operational summary

Processing rules:
1. Measure wall-clock `latency_ms` via `time.perf_counter()`.
2. Strip `<think>...</think>` blocks and markdown code fences (````json ... ````) before `json.loads()` so reasoning models parse cleanly.
3. Extract `usage.prompt_tokens` and `usage.completion_tokens` (defaulting to `0` if omitted) and calculate `est_cost_usd`.
4. On JSON or Pydantic validation failure, retry once with a repair prompt; if it still fails, log `decision="ERROR"`, `qa_score=0`, and the raw model output without crashing the webhook.

### Sample Test Scenarios (`sample_calls.json`)
Includes 5 contact-center transcripts covering:
1. Routine order/account status resolved cleanly by the bot (`CONTAINED`, high QA score).
2. Angry VIP caller requesting cancellation/refund (`TRANSFER_HUMAN`, `frustrated`).
3. Bot/agent skipping identity verification before discussing account details (`compliance_pass=false`).
4. Technical support login/reset resolved step-by-step (`CONTAINED`).
5. Ambiguous policy exception requiring a human supervisor (`TRANSFER_HUMAN`).