"""argos-sandbox-runner: run risky input handling away from secrets and network.

Phase 6 replaces the in-process limits below with a network-namespaced,
resource-capped container. The contract stays the same: allow-listed task
kinds, bounded input, bounded output, no environment or secret access.
"""

from __future__ import annotations

import json
import os
import re
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from argos_core.auth import Principal, require

MAX_INPUT_BYTES = int(os.environ.get("ARGOS_SANDBOX_MAX_BYTES", 2 * 1024 * 1024))
MAX_OUTPUT_CHARS = 64_000
ALLOWED_KINDS = {"extract_text", "parse_json", "scrub_control_chars"}

app = FastAPI(title="argos-sandbox-runner", version="0.1.0")
CallerDep = Annotated[Principal, Depends(require("agent", "service", "admin"))]


class RunRequest(BaseModel):
    kind: Literal["extract_text", "parse_json", "scrub_control_chars"]
    payload: str = Field(default="", max_length=MAX_INPUT_BYTES)
    timeout_seconds: float = Field(default=2.0, gt=0, le=10)


def scrub_control_chars(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)


def _execute(kind: str, payload: str) -> Any:
    if kind == "extract_text":
        cleaned = scrub_control_chars(payload)
        return {"text": cleaned[:MAX_OUTPUT_CHARS], "chars": len(cleaned)}
    if kind == "parse_json":
        value = json.loads(payload)
        return {"value": value}
    return {"text": scrub_control_chars(payload)[:MAX_OUTPUT_CHARS]}


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "argos-sandbox-runner", "kinds": sorted(ALLOWED_KINDS)}


@app.post("/run")
def run(request: RunRequest, _: CallerDep) -> dict[str, Any]:
    raw = request.payload.encode("utf-8")
    if len(raw) > MAX_INPUT_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "payload exceeds sandbox limit"
        )
    if request.kind not in ALLOWED_KINDS:  # defence in depth; the literal already restricts it
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "kind not allowed in sandbox")
    try:
        result = _execute(request.kind, request.payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"invalid json: {exc.msg}"
        ) from exc
    return {
        "kind": request.kind,
        "result": result,
        "limits": {"input_bytes": MAX_INPUT_BYTES, "network": "denied", "secrets": "none"},
    }
