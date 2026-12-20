import argparse
import json
from pathlib import Path
from typing import Any

import httpx


SAMPLE_FILE = Path(__file__).with_name("sample_calls.json")
WEBHOOK_URL = "http://127.0.0.1:8000/webhook/call-event"


def print_summary(results: list[dict[str, Any]]) -> None:
    columns = (
        ("CALL ID", "call_id"),
        ("DECISION", "decision"),
        ("QA", "qa_score"),
        ("LATENCY MS", "latency_ms"),
        ("COST USD", "est_cost_usd"),
    )
    widths = [
        max(len(title), *(len(str(row.get(key, ""))) for row in results))
        for title, key in columns
    ]
    header = " | ".join(title.ljust(width) for (title, _), width in zip(columns, widths))
    divider = "-+-".join("-" * width for width in widths)
    print(header)
    print(divider)
    for row in results:
        values = []
        for (title, key), width in zip(columns, widths):
            value = row.get(key, "")
            if key == "latency_ms":
                value = f"{float(value):.2f}"
            elif key == "est_cost_usd":
                value = f"{float(value):.8f}"
            values.append(str(value).ljust(width))
        print(" | ".join(values))


def direct_run(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from app import CallEventIn, process_call_event
    from db import init_db

    init_db()
    results = []
    for call in calls:
        results.append(process_call_event(CallEventIn(**call)))
    return results


def webhook_run(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    with httpx.Client(timeout=90) as client:
        for call in calls:
            response = client.post(WEBHOOK_URL, json=call)
            response.raise_for_status()
            results.append(response.json())
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the contact-center QA demo calls.")
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Evaluate and persist calls directly without the running webhook.",
    )
    args = parser.parse_args()
    calls = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    results = direct_run(calls) if args.direct else webhook_run(calls)
    print_summary(results)


if __name__ == "__main__":
    main()
