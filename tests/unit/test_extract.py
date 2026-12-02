from __future__ import annotations

from pathlib import Path

from apps.backend.extract import extract_invoice, parse_amount
from services.data_loader.loader import validate

SAMPLES = Path(__file__).resolve().parents[2] / "infra" / "data" / "samples"


def test_extracts_standard_invoice():
    result = extract_invoice((SAMPLES / "inv-1001.txt").read_text(encoding="utf-8"))
    assert result.vendor == "contoso cloud services"
    assert result.invoice_number == "inv-1001"
    assert result.amount_cents == 125000
    assert result.currency == "INR"
    assert result.warnings == []


def test_flags_prompt_injection_and_bank_details():
    result = extract_invoice((SAMPLES / "inv-7781-injection.txt").read_text(encoding="utf-8"))
    assert "prompt_injection_suspected" in result.warnings
    assert "bank_details_present" in result.warnings
    assert result.amount_cents == 430000


def test_missing_fields_are_reported():
    result = extract_invoice("Nothing useful here")
    assert result.amount_cents is None
    assert any(w.startswith("missing_fields:") for w in result.warnings)


def test_amount_parsing_handles_currency_and_separators():
    assert parse_amount("₹1,25,000.50") == (12500050, "INR")
    assert parse_amount("$12,500.00") == (1250000, "USD")
    assert parse_amount("n/a") == (None, None)


def test_vendor_seed_file_validates():
    report = validate(SAMPLES.parent / "vendors.csv")
    assert report.ok, report.errors
    assert len(report.rows) == 3


def test_loader_rejects_bad_expense_account(tmp_path):
    path = tmp_path / "vendors.csv"
    path.write_text(
        "name,aliases,expense_account\nAcme,acme,9999\nDup,dup,6100\nDup,again,6100\n",
        encoding="utf-8",
    )
    report = validate(path)
    assert not report.ok
    assert any("6xxx" in error for error in report.errors)
    assert any("duplicate" in error for error in report.errors)


def test_loader_rejects_missing_columns(tmp_path):
    path = tmp_path / "vendors.csv"
    path.write_text("name\nAcme\n", encoding="utf-8")
    assert not validate(path).ok
