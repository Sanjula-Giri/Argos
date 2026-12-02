"""Development identity provider.

A dependency-free HS256 JWT implementation. Phase 2 replaces this module with
Keycloak-issued tokens and SPIRE workload identities; the claim shape
(``sub``, ``role``, ``name``, ``exp``) stays the same so callers do not change.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, status

ROLES = ("admin", "approver", "clerk", "auditor", "agent", "service")
DEFAULT_TTL_SECONDS = 8 * 60 * 60

ServiceRole = frozenset({"service"})


def _secret() -> bytes:
    value = os.environ.get("ARGOS_AUTH_SECRET", "argos-dev-only-not-a-secret")
    return value.encode("utf-8")


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(message: bytes) -> str:
    return _b64encode(hmac.new(_secret(), message, hashlib.sha256).digest())


def issue_token(sub: str, role: str, name: str = "", ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
    if role not in ROLES:
        raise ValueError(f"unknown role: {role}")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": sub,
        "role": role,
        "name": name or sub,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    signing_input = (
        f"{_b64encode(json.dumps(header).encode())}.{_b64encode(json.dumps(payload).encode())}"
    )
    return f"{signing_input}.{_sign(signing_input.encode('ascii'))}"


@dataclass(frozen=True)
class Principal:
    sub: str
    role: str
    name: str

    def as_dict(self) -> dict[str, str]:
        return {"id": self.sub, "role": self.role, "name": self.name}


class AuthError(Exception):
    pass


def decode_token(token: str) -> Principal:
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("malformed token")
    signing_input = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(_sign(signing_input.encode("ascii")), parts[2]):
        raise AuthError("bad signature")
    try:
        payload = json.loads(_b64decode(parts[1]))
    except (ValueError, json.JSONDecodeError) as exc:  # pragma: no cover - defensive
        raise AuthError("malformed payload") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise AuthError("token expired")
    if payload.get("role") not in ROLES:
        raise AuthError("unknown role")
    return Principal(
        sub=str(payload["sub"]), role=str(payload["role"]), name=str(payload.get("name", ""))
    )


def _bearer(authorization: str | None) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    try:
        return decode_token(authorization.split(" ", 1)[1].strip())
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


def current_user(authorization: Annotated[str | None, Header()] = None) -> Principal:
    return _bearer(authorization)


def require(*roles: str):
    """Dependency factory: authenticated principal restricted to the roles."""
    allowed = set(roles)

    def dependency(authorization: Annotated[str | None, Header()] = None) -> Principal:
        principal = _bearer(authorization)
        if allowed and principal.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"role {principal.role} is not allowed")
        return principal

    return dependency


def service_token() -> str:
    """Token used for service-to-service calls (Phase 2: SPIRE SVID)."""
    return issue_token("argos-service", "service", "service")


UserDep = Annotated[Principal, Depends(current_user)]
