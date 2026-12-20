# Prototype Results

## Test environment

The results below were generated on 2026-12-20 using the prototype with a
**localhost-hosted LLM**, not a cloud model:

- OpenAI-compatible endpoint: `http://127.0.0.1:8080/v1`
- Local server: `llama.cpp`
- Model: `qwen4-35b-a3b-uncensored`
- Input/output cost estimates: `$0.15` / `$0.60` per 1 million tokens

The call transcripts and CRM context were sent to the local model endpoint on
the same machine. The latency values include model inference and can vary
between runs.

## Seeded call evaluations

`python seed_demo.py` posted all five sample events to the running FastAPI
webhook. Each was evaluated by the local model and stored in SQLite.

```text
CALL ID   | DECISION       | QA | LATENCY MS         | COST USD
----------+----------------+----+--------------------+-----------------------
call-1001 | CONTAINED      | 82 | 12090.05           | 0.00024195
call-1002 | TRANSFER_HUMAN | 45 | 9970.43            | 0.00022725
call-1003 | CONTAINED      | 45 | 17729.78           | 0.00039600
call-1004 | CONTAINED      | 88 | 12733.92           | 0.00029730
call-1005 | TRANSFER_HUMAN | 70 | 11346.14           | 0.00027330
```

The evaluations demonstrate routine call containment, escalation for a VIP
refund/cancellation request and a policy exception, and a QA compliance flag
when sensitive account details were disclosed without identity verification.
The third call was marked `CONTAINED` because the call itself ended without an
escalation, while its separate compliance result was a failure.

## Metrics endpoint

The verified `GET /metrics` response reported five calls, a 60% containment
rate, a 66 average QA score, and 40% compliance. Its `recent_calls` array
included each call's decision, CRM tier, QA/compliance notes, latency, token
usage, and estimated cost.

```json
{
  "total_calls": 5,
  "containment_rate_pct": 60.0,
  "avg_qa_score": 66.0,
  "avg_latency_ms": 12774.06,
  "compliance_rate_pct": 40.0,
  "total_est_cost_usd": 0.0014358,
  "avg_cost_per_call_usd": 0.00028716
}
```

## End-to-end checks

- `GET /health`, `GET /metrics`, and `GET /` returned HTTP 200.
- The dashboard included a working Refresh control.
- The database contained all five call records, with model token usage recorded.
- Reusing a `call_id` returned HTTP 409.
- An unknown caller was handled with `account_tier="unknown"`.
- The LLM JSON repair retry and invalid-output error fallback were checked.

LLM evaluations are non-deterministic: decisions, scores, latency, and costs
may differ on another run, model, or provider. These recorded values are the
observed output of this local-model run, not acceptance thresholds.
