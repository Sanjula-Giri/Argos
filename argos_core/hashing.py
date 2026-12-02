from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> bytes:
    """Deterministic JSON encoding used for every hash and idempotency key."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inputs_hash(value: Any) -> str:
    """Hash of the policy inputs recorded alongside every decision."""
    return sha256_hex(canonical_json(value))


def chain_hash(prev_hash: str, body: Any) -> str:
    """Hash-chained digest: the previous record hash is part of the input."""
    return sha256_hex(prev_hash.encode("ascii") + b"\n" + canonical_json(body))
