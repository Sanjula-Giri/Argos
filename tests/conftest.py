"""Test configuration.

Service modules create their database handles at import time, so the
environment must point at temporary storage before any test module imports
them. pytest loads conftest.py first, which makes this the right place.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

TMP_ROOT = Path(tempfile.mkdtemp(prefix="argos-tests-"))
POLICY_DIR = Path(__file__).resolve().parents[1] / "services" / "policy" / "policies"

os.environ["ARGOS_DATA_DIR"] = str(TMP_ROOT)
os.environ["ARGOS_LEDGER_DB"] = str(TMP_ROOT / "ledger.db")
os.environ["ARGOS_POLICY_DB"] = str(TMP_ROOT / "policy.db")
os.environ["ARGOS_AUDIT_DB"] = str(TMP_ROOT / "audit.db")
os.environ["ARGOS_CONTROL_DB"] = str(TMP_ROOT / "control.db")
os.environ["ARGOS_BACKEND_DB"] = str(TMP_ROOT / "backend.db")
os.environ["ARGOS_WORM_DIR"] = str(TMP_ROOT / "worm")
os.environ["ARGOS_POLICY_DIR"] = str(POLICY_DIR)
os.environ["ARGOS_AUTH_SECRET"] = "argos-test-secret"
os.environ["ARGOS_DEV_AUTH"] = "1"
