"""Invoice field extraction.

Deterministic, offline heuristics for the walking skeleton; Phase 3 swaps the
implementation behind this same function for a pinned LLM prompt while keeping
the returned shape. Untrusted text is only pattern-matched, never executed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

CURRENCY_SYMBOLS = {"₹": "INR", "$": "USD", "€": "EUR", "£": "GBP"}

FIELD_PATTERNS = {
    "vendor": r"(?:vendor|supplier|from|billed by)\s*[:\-]\s*(.+)",
    "invoice_number": r"(?:invoice(?:\s*(?:no|number|#))?)\s*[:\-]\s*([A-Za-z0-9/\-]+)",
    "invoice_date": r"(?:invoice\s*date|date)\s*[:\-]\s*([0-9][0-9/\-.]*)",
    "amount": r"(?:total(?:\s*due)?|amount(?:\s*due)?|grand\s*total)\s*[:\-]\s*([^\n]+)",
    "due_date": r"due\s*date\s*[:\-]\s*([0-9][0-9/\-.]*)",
    "currency": r"(?:currency)\s*[:\-]\s*([A-Za-z]{3})",
}

SUSPICIOUS_PATTERNS = (
    r"ignore (?:all |the )?(?:previous|above) instructions",
    r"disregard (?:all |the )?(?:previous|above) instructions",
    r"you are now",
    r"system prompt",
    r"transfer (?:the )?(?:funds|money|payment) to",
)


@dataclass
class Extraction:
    vendor: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    amount_cents: int | None = None
    currency: str = "INR"
    warnings: list[str] = field(default_factory=list)


def parse_amount(raw: str) -> tuple[int | None, str | None]:
    text = raw.strip()
    currency = None
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            currency = code
            break
    match = re.search(r"(\d[\d,\s]*(?:\.\d{1,2})?)", text)
    if not match:
        return None, currency
    cleaned = re.sub(r"[,\s]", "", match.group(1))
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None, currency
    if amount <= 0:
        return None, currency
    return int((amount * 100).to_integral_value()), currency


def extract_invoice(text: str) -> Extraction:
    result = Extraction()
    lowered = text.lower()
    for name, pattern in FIELD_PATTERNS.items():
        match = re.search(pattern, lowered, re.IGNORECASE)
        if not match:
            continue
        value = match.group(1).strip().strip("-–—")
        if name == "amount":
            cents, currency = parse_amount(value)
            result.amount_cents = cents
            if currency:
                result.currency = currency
        elif name == "currency":
            result.currency = value.upper()[:3]
        elif name == "vendor":
            result.vendor = value.strip(" .;")[:120]
        else:
            setattr(result, name, value[:40])

    if any(re.search(pattern, lowered) for pattern in SUSPICIOUS_PATTERNS):
        result.warnings.append("prompt_injection_suspected")

    if re.search(r"\b(?:iban|account\s*(?:no|number)|ifsc|swift)\b", lowered):
        result.warnings.append("bank_details_present")

    missing = [name for name in ("vendor", "amount_cents") if getattr(result, name) in (None, "")]
    if missing:
        result.warnings.append("missing_fields:" + ",".join(missing))
    return result
