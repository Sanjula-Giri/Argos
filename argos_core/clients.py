"""Small HTTP client used for every service-to-service call.

Failures are surfaced as :class:`ServiceUnavailable` so callers can fail closed
(see ARCHITECTURE.md, "Failure behaviour"). Tests install an in-process ASGI
transport with :func:`set_transport`, so the same code path runs without ports.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


class ServiceUnavailable(Exception):
    def __init__(self, service: str, detail: str) -> None:
        super().__init__(f"{service} unavailable: {detail}")
        self.service = service
        self.detail = detail


_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


def base_url(service: str) -> str:
    env = f"ARGOS_{service.upper().replace('-', '_')}_URL"
    default_port = {
        "ledger": 8003,
        "policy": 8004,
        "audit": 8005,
        "control": 8006,
        "sandbox": 8007,
        "backend": 8001,
        "litellm": 4000,
    }.get(service, 8000)
    return os.environ.get(env, f"http://127.0.0.1:{default_port}")


def _request(method: str, service: str, path: str, **kwargs: Any) -> httpx.Response:
    url = f"{base_url(service)}{path}"
    timeout = kwargs.pop("timeout", 5.0)
    try:
        with httpx.Client(transport=_transport, timeout=timeout) as client:
            return client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise ServiceUnavailable(service, str(exc)) from exc


def get(service: str, path: str, *, token: str | None = None, **kwargs: Any) -> httpx.Response:
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return _request("GET", service, path, headers=headers, **kwargs)


def post(
    service: str,
    path: str,
    payload: dict[str, Any] | list[Any] | None = None,
    *,
    token: str | None = None,
    **kwargs: Any,
) -> httpx.Response:
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return _request("POST", service, path, json=payload, headers=headers, **kwargs)
