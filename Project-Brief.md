# Project Specification: Contact-Center AI QA, Call-Triage Webhook & Telemetry Service

## Goal
Build a clean, minimal, production-style Python prototype simulating a contact-center AI workflow engine.
It receives simulated CCaaS/CRM call events via webhook, enriches them from a local SQLite CRM table, calls an OpenAI-compatible LLM API to produce a strict JSON containment/transfer decision and QA rubric score, logs per-interaction telemetry (latency, token usage, estimated cost, containment, compliance flags) into SQLite, and serves a single-page live metrics dashboard.

## Technical Stack & Constraints
- **Language:** Python 3.12+
- **Dependencies (`requirements.txt`):** `fastapi`, `uvicorn[standard]`, `openai`, `pydantic`, `httpx` (keep dependencies strictly minimal; no heavy ORMs, no React/Node build step).
- **Database:** Standard-library `sqlite3` (`telemetry.db`).
- **LLM Client:** Official `openai` Python SDK configured via environment variables with local `llama-server` defaults:
  - `OPENAI_BASE_URL` (default: `http://127.0.0.1:8080/v1`)
  - `OPENAI_API_KEY` (default: `none`)
  - `LLM_MODEL` (default: `qwen4-35b-a3b-uncensored`)
  - `COST_INPUT_PER_1M` (default: `0.15` USD, used for simulated unit-cost telemetry)
  - `COST_OUTPUT_PER_1M` (default: `0.60` USD)

## Directory Structure
Create only these files:
1. `requirements.txt`
2. `db.py` — SQLite schema initialization, CRM customer lookup, telemetry insert, and aggregate query functions.
3. `qa_engine.py` — OpenAI-compatible LLM invocation, prompt construction, `<think>...</think>` stripping, strict Pydantic JSON validation with 1 automatic retry on parse failure, and fallback error handling.
4. `app.py` — FastAPI application exposing REST endpoints + single-page HTML dashboard.
5. `sample_calls.json` — 5 realistic contact-center call transcripts + metadata for testing.
6. `seed_demo.py` — CLI script that posts `sample_calls.json` to the running FastAPI webhook (or runs directly if `--direct` is passed) and prints a formatted summary table.
7. `README.md` — Concise setup, architecture diagram (ASCII), API docs, and example `curl` commands.

## Database Schema (`db.py`)
Create two tables on startup (`init_db()`):

1. `crm_customers`:
   - `phone TEXT PRIMARY KEY`
   - `customer_name TEXT NOT NULL`
   - `account_tier TEXT NOT NULL` (`standard`, `vip`, `at_risk`)
   - `open_ticket_id TEXT`
   - `notes TEXT`
   Seed 4–5 mock CRM records matching the phone numbers in `sample_calls.json` if empty.

2. `call_telemetry`:
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `call_id TEXT NOT NULL UNIQUE`
   - `created_at TEXT NOT NULL` (ISO-8601 UTC)
   - `queue_name TEXT NOT NULL`
   - `caller_phone TEXT NOT NULL`
   - `account_tier TEXT`
   - `transcript TEXT NOT NULL`
   - `decision TEXT NOT NULL` (`CONTAINED` | `TRANSFER_HUMAN` | `ERROR`)
   - `transfer_reason TEXT`
   - `intent TEXT NOT NULL`
   - `qa_score INTEGER NOT NULL` (0–100)
   - `sentiment TEXT NOT NULL` (`positive` | `neutral` | `frustrated`)
   - `compliance_pass INTEGER NOT NULL` (1 or 0)
   - `compliance_notes TEXT`
   - `summary TEXT NOT NULL`
   - `latency_ms REAL NOT NULL`
   - `prompt_tokens INTEGER NOT NULL`
   - `completion_tokens INTEGER NOT NULL`
   - `est_cost_usd REAL NOT NULL`
   - `raw_json TEXT NOT NULL`

## LLM Structured Output (`qa_engine.py`)
Define a Pydantic model `CallEvaluation`:
- `intent`: short snake_case label (e.g. `billing_dispute`, `password_reset`, `order_status`, `cancellation_request`)
- `decision`: `"CONTAINED"` or `"TRANSFER_HUMAN"`
- `transfer_reason`: string or `null` (required if `TRANSFER_HUMAN`, e.g. `"vip_escalation"`, `"billing_refund_over_limit"`, `"frustrated_caller"`)
- `qa_score`: integer `0..100`
- `sentiment`: `"positive"` | `"neutral"` | `"frustrated"`
- `compliance_pass`: boolean
- `compliance_notes`: short string explaining any rubric pass/miss (e.g., `"Verified caller identity and gave clear next step"` or `"Skipped required verification step"`)
- `summary`: 1-sentence operational summary

Implementation rules:
- System prompt must instruct the model to evaluate both **call containment/escalation** and **QA rubric compliance** (greeting, verification, policy adherence, resolution clarity) using the transcript + CRM context, and return **ONLY valid JSON** matching the exact schema.
- Before `json.loads()`, strip any `<think>...</think>` blocks and markdown code fences (````json ... ````) so reasoning models parse reliably.
- Measure wall-clock `latency_ms` using `time.perf_counter()`.
- Extract `usage.prompt_tokens` and `usage.completion_tokens` from the API response (fallback to `0` if absent) and compute `est_cost_usd`.
- If JSON parsing or Pydantic validation fails, retry once with a repair prompt; if it still fails, record `decision="ERROR"`, `qa_score=0`, and log the raw output without crashing the webhook.

## API Endpoints (`app.py`)
1. `GET /health` -> `{"status": "ok", "model": ..., "base_url": ...}`
2. `GET /crm/{phone}` -> returns mock CRM record or `404`.
3. `POST /webhook/call-event`
   - Request body (`CallEventIn`): `call_id`, `queue_name`, `caller_phone`, `transcript`.
   - Looks up `caller_phone` in `crm_customers` (gracefully handles unknown callers as `account_tier="unknown"`).
   - Runs `evaluate_call(...)`.
   - Persists row to `call_telemetry` (update or ignore cleanly on duplicate `call_id` / return 409 if duplicate).
   - Returns structured JSON result including telemetry metrics.
4. `GET /metrics` -> JSON aggregates:
   - `total_calls`, `containment_rate_pct`, `avg_qa_score`, `avg_latency_ms`, `compliance_rate_pct`, `total_est_cost_usd`, `avg_cost_per_call_usd`, and `recent_calls` (latest 20).
5. `GET /` -> Clean, self-contained HTML dashboard (vanilla HTML/CSS + minimal inline JS fetching `/metrics` with a "Refresh" button) showing KPI cards (Total Calls, Containment %, Avg QA Score, Avg Latency, Avg Cost/Call) and a table of recent calls with color-coded badges (`CONTAINED` vs `TRANSFER_HUMAN`).

## Sample Data (`sample_calls.json`)
Include 5 realistic contact-center transcripts covering:
1. Routine order/account status resolved cleanly by bot (`CONTAINED`, high QA score).
2. Angry VIP caller requesting cancellation/refund (`TRANSFER_HUMAN`, `frustrated`).
3. Agent/bot forgetting identity verification before discussing account details (`compliance_pass=false`).
4. Technical support login/reset resolved step-by-step (`CONTAINED`).
5. Ambiguous policy exception requiring human supervisor (`TRANSFER_HUMAN`).

## Verification Steps
After writing the code:
1. Start the server: `uvicorn app:app --host 127.0.0.1 --port 8000`
2. Run `python seed_demo.py` and confirm all 5 sample calls return HTTP 200 and valid structured evaluations.
3. Verify `GET /metrics` returns non-zero KPIs and `telemetry.db` contains all 5 rows.