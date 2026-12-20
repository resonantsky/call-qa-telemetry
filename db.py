import sqlite3
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).with_name("telemetry.db")

CRM_SEED = (
    ("+15550101001", "Jordan Lee", "standard", None, "Routine billing and order inquiries"),
    ("+15550101002", "Morgan Chen", "vip", "T-2048", "VIP account; cancellation escalation requested"),
    ("+15550101003", "Taylor Brooks", "at_risk", "T-3110", "Identity verification required"),
    ("+15550101004", "Casey Patel", "standard", None, "Technical support customer"),
    ("+15550101005", "Riley Diaz", "standard", "T-5721", "Policy exception requires supervisor review"),
)


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS crm_customers (
                phone TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                account_tier TEXT NOT NULL,
                open_ticket_id TEXT,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS call_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                call_id TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                queue_name TEXT NOT NULL,
                caller_phone TEXT NOT NULL,
                account_tier TEXT,
                transcript TEXT NOT NULL,
                decision TEXT NOT NULL,
                transfer_reason TEXT,
                intent TEXT NOT NULL,
                qa_score INTEGER NOT NULL,
                sentiment TEXT NOT NULL,
                compliance_pass INTEGER NOT NULL,
                compliance_notes TEXT,
                summary TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                est_cost_usd REAL NOT NULL,
                raw_json TEXT NOT NULL
            );
            """
        )
        customer_count = connection.execute(
            "SELECT COUNT(*) FROM crm_customers"
        ).fetchone()[0]
        if customer_count == 0:
            connection.executemany(
                """
                INSERT INTO crm_customers
                    (phone, customer_name, account_tier, open_ticket_id, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                CRM_SEED,
            )


def get_customer(phone: str) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT phone, customer_name, account_tier, open_ticket_id, notes "
            "FROM crm_customers WHERE phone = ?",
            (phone,),
        ).fetchone()
    return dict(row) if row else None


def call_id_exists(call_id: str) -> bool:
    with connect() as connection:
        row = connection.execute(
            "SELECT 1 FROM call_telemetry WHERE call_id = ?",
            (call_id,),
        ).fetchone()
    return row is not None


def insert_telemetry(record: dict[str, Any]) -> None:
    columns = (
        "call_id", "created_at", "queue_name", "caller_phone", "account_tier",
        "transcript", "decision", "transfer_reason", "intent", "qa_score",
        "sentiment", "compliance_pass", "compliance_notes", "summary",
        "latency_ms", "prompt_tokens", "completion_tokens", "est_cost_usd",
        "raw_json",
    )
    placeholders = ", ".join("?" for _ in columns)
    with connect() as connection:
        connection.execute(
            f"INSERT INTO call_telemetry ({', '.join(columns)}) "
            f"VALUES ({placeholders})",
            tuple(record[column] for column in columns),
        )


def get_metrics() -> dict[str, Any]:
    with connect() as connection:
        totals = connection.execute(
            """
            SELECT COUNT(*) AS total_calls,
                   SUM(CASE WHEN decision = 'CONTAINED' THEN 1 ELSE 0 END) AS contained,
                   AVG(qa_score) AS avg_qa_score,
                   AVG(latency_ms) AS avg_latency_ms,
                   SUM(compliance_pass) AS compliant,
                   SUM(est_cost_usd) AS total_est_cost_usd
            FROM call_telemetry
            """
        ).fetchone()
        recent = connection.execute(
            """
            SELECT id, call_id, created_at, queue_name, caller_phone, account_tier,
                   decision, transfer_reason, intent, qa_score, sentiment,
                   compliance_pass, compliance_notes, summary, latency_ms,
                   prompt_tokens, completion_tokens, est_cost_usd
            FROM call_telemetry
            ORDER BY id DESC
            LIMIT 20
            """
        ).fetchall()

    total = totals["total_calls"]
    contained = totals["contained"] or 0
    return {
        "total_calls": total,
        "containment_rate_pct": round(contained * 100 / total, 2) if total else 0,
        "avg_qa_score": round(totals["avg_qa_score"] or 0, 2),
        "avg_latency_ms": round(totals["avg_latency_ms"] or 0, 2),
        "compliance_rate_pct": round(
            (totals["compliant"] or 0) * 100 / total, 2
        ) if total else 0,
        "total_est_cost_usd": round(totals["total_est_cost_usd"] or 0, 8),
        "avg_cost_per_call_usd": round(
            (totals["total_est_cost_usd"] or 0) / total, 8
        ) if total else 0,
        "recent_calls": [dict(row) for row in recent],
    }
