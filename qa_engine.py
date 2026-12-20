import json
import os
import re
import time
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field, root_validator


OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:8080/v1")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "none")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen4-35b-a3b-uncensored")
COST_INPUT_PER_1M = float(os.getenv("COST_INPUT_PER_1M", "0.15"))
COST_OUTPUT_PER_1M = float(os.getenv("COST_OUTPUT_PER_1M", "0.60"))

client = OpenAI(
    base_url=OPENAI_BASE_URL,
    api_key=OPENAI_API_KEY,
    timeout=60,
    max_retries=0,
)


class CallEvaluation(BaseModel):
    intent: str = Field(min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_]*$")
    decision: Literal["CONTAINED", "TRANSFER_HUMAN"]
    transfer_reason: str | None = None
    qa_score: int = Field(ge=0, le=100)
    sentiment: Literal["positive", "neutral", "frustrated"]
    compliance_pass: bool
    compliance_notes: str = Field(min_length=1)
    summary: str = Field(min_length=1)

    @root_validator(skip_on_failure=True)
    def require_transfer_reason(cls, values: dict) -> dict:
        if values.get("decision") == "TRANSFER_HUMAN" and not values.get("transfer_reason"):
            raise ValueError("transfer_reason is required for TRANSFER_HUMAN")
        return values


SYSTEM_PROMPT = """Evaluate the contact-center call for containment versus escalation and
QA compliance. Use the transcript and CRM context. Assess greeting, identity
verification, policy adherence, and resolution clarity. Return ONLY valid JSON
matching this schema exactly:
{"intent":"snake_case","decision":"CONTAINED|TRANSFER_HUMAN",
"transfer_reason":"string or null","qa_score":0,"sentiment":"positive|neutral|frustrated",
"compliance_pass":true,"compliance_notes":"short explanation","summary":"one sentence"}.
Set transfer_reason to a concise reason for TRANSFER_HUMAN; otherwise use null."""


def _clean_output(raw: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"^\s*```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    return cleaned.strip()


def _usage_value(usage: object, key: str) -> int:
    if usage is None:
        return 0
    value = getattr(usage, key, 0)
    return int(value or 0)


def _cost(prompt_tokens: int, completion_tokens: int) -> float:
    return (
        prompt_tokens * COST_INPUT_PER_1M
        + completion_tokens * COST_OUTPUT_PER_1M
    ) / 1_000_000


def evaluate_call(
    transcript: str, crm_context: dict | None
) -> dict:
    started = time.perf_counter()
    context = json.dumps(crm_context or {"account_tier": "unknown"}, ensure_ascii=False)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"CRM context:\n{context}\n\nCall transcript:\n{transcript}",
        },
    ]
    raw_output = ""
    prompt_tokens = 0
    completion_tokens = 0
    failure = ""

    for attempt in range(2):
        try:
            response = client.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                temperature=0.1,
            )
            raw_output = response.choices[0].message.content or ""
            prompt_tokens += _usage_value(response.usage, "prompt_tokens")
            completion_tokens += _usage_value(response.usage, "completion_tokens")
        except Exception as exc:
            failure = f"LLM request failed: {type(exc).__name__}: {exc}"
            break

        try:
            parsed = json.loads(_clean_output(raw_output))
            evaluation = CallEvaluation.model_validate(parsed)
            failure = ""
            break
        except (json.JSONDecodeError, ValueError) as exc:
            failure = f"Invalid model response: {exc}"
            if attempt == 0:
                messages.extend(
                    [
                        {"role": "assistant", "content": raw_output},
                        {
                            "role": "user",
                            "content": (
                                "Repair the response above. Return only valid JSON "
                                "matching the exact required schema. Validation error: "
                                f"{failure}"
                            ),
                        },
                    ]
                )
    else:
        failure = failure or "Invalid model response after repair attempt"

    latency_ms = (time.perf_counter() - started) * 1000
    cost = _cost(prompt_tokens, completion_tokens)
    if failure:
        fallback = {
            "decision": "ERROR",
            "qa_score": 0,
            "intent": "unknown",
            "transfer_reason": None,
            "sentiment": "neutral",
            "compliance_pass": False,
            "compliance_notes": failure,
            "summary": "Call evaluation failed.",
        }
        raw_json = json.dumps(
            {"error": failure, "raw_output": raw_output}, ensure_ascii=False
        )
        return {
            **fallback,
            "raw_json": raw_json,
            "latency_ms": latency_ms,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "est_cost_usd": cost,
            "error": failure,
        }

    return {
        **evaluation.model_dump(),
        "raw_json": raw_output,
        "latency_ms": latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "est_cost_usd": cost,
    }
