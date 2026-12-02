from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    """Return a sortable, prefixed identifier such as ``run_9f3c...``."""
    return f"{prefix}_{uuid.uuid4().hex}"
