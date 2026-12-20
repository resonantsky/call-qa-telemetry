# Call QA, Triage Webhook & Telemetry Prototype

A lightweight FastAPI + SQLite service demonstrating contact-center AI workflow integration: it ingests simulated CCaaS call events via webhook, enriches caller context from a mock SQLite CRM, evaluates containment vs. human escalation and QA rubric compliance via an OpenAI-compatible LLM endpoint, and logs per-interaction telemetry (latency, token usage, estimated cost, and compliance flags) to a live dashboard.

## Architecture

```text
CCaaS / Call Event (POST /webhook/call-event)
        │
        ▼
  Mock CRM Lookup (SQLite: crm_customers)
        │
        ▼
  LLM QA & Triage Engine (OpenAI-compatible REST API)
   ├─ Strips reasoning tags & validates strict Pydantic JSON
   └─ Retries once on malformed output
        │
        ▼
  Telemetry Store (SQLite: call_telemetry) ──► Live Dashboard (GET /) & KPIs (GET /metrics)