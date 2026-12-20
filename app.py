import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from db import call_id_exists, get_customer, get_metrics, init_db, insert_telemetry
from qa_engine import LLM_MODEL, OPENAI_BASE_URL, evaluate_call


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Contact-Center QA & Telemetry", lifespan=lifespan)


class CallEventIn(BaseModel):
    call_id: str = Field(min_length=1)
    queue_name: str = Field(min_length=1)
    caller_phone: str = Field(min_length=1)
    transcript: str = Field(min_length=1)


def process_call_event(event: CallEventIn) -> dict[str, Any]:
    if call_id_exists(event.call_id):
        raise HTTPException(status_code=409, detail="Duplicate call_id")
    customer = get_customer(event.caller_phone)
    account_tier = customer["account_tier"] if customer else "unknown"
    evaluation = evaluate_call(
        event.transcript,
        customer or {"account_tier": "unknown"},
    )
    record = {
        "call_id": event.call_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "queue_name": event.queue_name,
        "caller_phone": event.caller_phone,
        "account_tier": account_tier,
        "transcript": event.transcript,
        **evaluation,
    }
    try:
        insert_telemetry(record)
    except sqlite3.IntegrityError as exc:
        if "call_telemetry.call_id" in str(exc) or "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Duplicate call_id") from exc
        raise
    return {
        "call_id": event.call_id,
        "account_tier": account_tier,
        **{
            key: value
            for key, value in evaluation.items()
            if key != "raw_json"
        },
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "model": LLM_MODEL,
        "base_url": OPENAI_BASE_URL,
    }


@app.get("/crm/{phone}")
def crm_record(phone: str) -> dict[str, Any]:
    customer = get_customer(phone)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@app.post("/webhook/call-event")
def call_event(event: CallEventIn) -> dict[str, Any]:
    return process_call_event(event)


@app.get("/metrics")
def metrics() -> dict[str, Any]:
    return get_metrics()


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Contact Center QA Dashboard</title>
<style>
:root{font-family:Inter,Segoe UI,Arial,sans-serif;color:#172033;background:#f4f6fb}
body{margin:0;padding:32px;max-width:1280px;margin-inline:auto}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:24px}
h1{font-size:26px;margin:0}button{border:0;border-radius:8px;background:#315efb;color:white;padding:10px 18px;font-weight:600;cursor:pointer}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:24px}
.card,section{background:white;border:1px solid #e6e9f1;border-radius:12px;padding:18px}
.label{color:#697386;font-size:13px}.value{font-size:25px;font-weight:700;margin-top:8px}
section{overflow-x:auto}h2{font-size:18px;margin:0 0 16px}
table{width:100%;border-collapse:collapse;font-size:14px;min-width:800px}
th,td{text-align:left;padding:11px 9px;border-bottom:1px solid #edf0f5}
th{color:#697386;font-weight:600}.badge{display:inline-block;padding:4px 9px;border-radius:99px;font-size:12px;font-weight:700}
.contained{background:#dcf7e8;color:#137342}.transfer{background:#fff0d5;color:#985900}.error{background:#ffe1e1;color:#a62323}
#message{color:#a62323;margin:12px 0}
@media(max-width:600px){body{padding:18px}h1{font-size:21px}}
</style></head>
<body>
<header><h1>Contact Center QA &amp; Triage</h1><button id="refresh">Refresh</button></header>
<div id="message" role="status"></div><div class="cards" id="cards"></div>
<section><h2>Latest 20 calls</h2><table><thead><tr>
<th>Call ID</th><th>Queue</th><th>Tier</th><th>Decision</th><th>QA</th>
<th>Compliance</th><th>Latency</th><th>Cost</th></tr></thead>
<tbody id="calls"></tbody></table></section>
<script>
const money=v=>'$'+Number(v||0).toFixed(6);
async function refresh(){
 const message=document.getElementById('message');
 try{
  const response=await fetch('/metrics');if(!response.ok)throw new Error('Metrics request failed: '+response.status);
  const data=await response.json();message.textContent='';
  const items=[['Total Calls',data.total_calls],['Containment',Number(data.containment_rate_pct).toFixed(1)+'%'],['Avg QA Score',Number(data.avg_qa_score).toFixed(1)],['Avg Latency',Number(data.avg_latency_ms).toFixed(0)+' ms'],['Avg Cost / Call',money(data.avg_cost_per_call_usd)]];
  document.getElementById('cards').replaceChildren(...items.map(([label,value])=>{const card=document.createElement('div');card.className='card';const l=document.createElement('div');l.className='label';l.textContent=label;const v=document.createElement('div');v.className='value';v.textContent=value;card.append(l,v);return card}));
  const rows=(data.recent_calls||[]).map(call=>{const tr=document.createElement('tr');const values=[call.call_id,call.queue_name,call.account_tier||'unknown',call.decision,call.qa_score,call.compliance_pass?'Pass':'Fail',Number(call.latency_ms).toFixed(0)+' ms',money(call.est_cost_usd)];values.forEach((value,index)=>{const td=document.createElement('td');if(index===3){const badge=document.createElement('span');badge.className='badge '+(value==='CONTAINED'?'contained':value==='TRANSFER_HUMAN'?'transfer':'error');badge.textContent=value;td.append(badge)}else td.textContent=value;tr.append(td)});return tr});
  document.getElementById('calls').replaceChildren(...rows);
 }catch(error){message.textContent=error.message}
}
document.getElementById('refresh').addEventListener('click',refresh);refresh();
</script></body></html>"""
