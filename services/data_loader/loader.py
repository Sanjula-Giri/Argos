"""data-loader: validate seed CSVs, then load vendors through the backend API.

Standing in for the Great Expectations suite described in the plan, validation
is deliberately strict: a single bad row aborts the whole load and reports why.
Run with ``python -m services.data_loader.loader --dry-run`` to validate only.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from argos_core import clients
from argos_core.auth import issue_token

REQUIRED_COLUMNS = ("name", "aliases", "expense_account")
VALID_ACCOUNT_PREFIXES = ("6",)
MAX_ROWS = 500


@dataclass(frozen=True)
class ValidationReport:
    rows: list[dict[str, str]]
    errors: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors


def validate(path: str | Path) -> ValidationReport:
    file = Path(path)
    errors: list[str] = []
    if not file.exists():
        return ValidationReport([], [f"file not found: {file}"])
    with file.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
        if missing:
            return ValidationReport([], [f"missing columns: {missing}"])
        rows = list(reader)

    if not rows:
        errors.append("no data rows")
    if len(rows) > MAX_ROWS:
        errors.append(f"too many rows: {len(rows)} > {MAX_ROWS}")
    seen: set[str] = set()
    for index, row in enumerate(rows, start=2):
        name = (row.get("name") or "").strip()
        account = (row.get("expense_account") or "").strip()
        if len(name) < 2:
            errors.append(f"line {index}: vendor name too short")
        key = name.casefold()
        if key in seen:
            errors.append(f"line {index}: duplicate vendor {name!r}")
        seen.add(key)
        if not account.isdigit() or not account.startswith(VALID_ACCOUNT_PREFIXES):
            errors.append(
                f"line {index}: expense_account {account!r} is not a 6xxx expense account"
            )
    return ValidationReport(rows, errors)


def load(rows: list[dict[str, str]], backend_url: str | None = None) -> list[str]:
    if backend_url:
        os.environ["ARGOS_BACKEND_URL"] = backend_url
    token = issue_token("argos-data-loader", "admin", "data-loader")
    created: list[str] = []
    for row in rows:
        response = clients.post(
            "backend",
            "/vendors",
            {
                "name": row["name"].strip(),
                "aliases": row.get("aliases", "").strip(),
                "expense_account": row["expense_account"].strip(),
            },
            token=token,
        )
        if response.status_code != 201:
            raise RuntimeError(
                f"load failed for {row['name']}: {response.status_code} {response.text[:200]}"
            )
        created.append(response.json()["id"])
    return created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and load Argos seed vendors")
    parser.add_argument("--vendors", default="infra/data/vendors.csv")
    parser.add_argument(
        "--dry-run", action="store_true", help="validate only, do not call the backend"
    )
    args = parser.parse_args(argv)

    report = validate(args.vendors)
    if not report.ok:
        print("validation failed; load aborted", file=sys.stderr)
        for error in report.errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"validated {len(report.rows)} vendor rows")
    if args.dry_run:
        return 0
    try:
        created = load([dict(row) for row in report.rows])
    except (clients.ServiceUnavailable, RuntimeError) as exc:
        print(f"load failed: {exc}", file=sys.stderr)
        return 2
    print(f"loaded {len(created)} vendors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
