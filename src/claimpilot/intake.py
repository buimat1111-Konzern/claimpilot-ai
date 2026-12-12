"""Intake of synthetic claim reports (e.g. from the n8n form): contract, deterministic validation, follow-up draft.

No LLM and no agent run. A new intake record is checked only for form and for the documents the reporter
declared; nothing is read or verified. It is stored for a human and never handed to the agent
(claimpilot_handover NOT_SUBMITTED). Document types and required categories are the agent's own (PHV-5.1).
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from claimpilot import insurance_rules as rules
from claimpilot.audit import now
from claimpilot.documents import PROJECT_ROOT
from claimpilot.state import DRAFT_BANNER, INVOICE_TYPES, REQUIRED_DOCUMENT_CATEGORIES, Msg

INTAKE_DIR = PROJECT_ROOT / "intake"
INTAKE_ID_PATTERN = re.compile(r"^INT-\d{8}-[0-9a-f]{6}$")
SUPPORTED_DOCUMENT_TYPES = ("SCHADENMELDUNG", "RECHNUNG", "KOSTENVORANSCHLAG", "POLICENDATEN", "KAUFBELEG",
                            "SCHREIBEN_GESCHAEDIGTER")
REQUIRED_FIELDS = ("damage_date", "description", "policy_number", "reported_amount_eur")
MAX_LENGTH = {"damage_date": 30, "description": 2000, "policy_number": 40, "reported_amount_eur": 30}
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y")  # the form's date picker, and typed German dates
FIELD_LABELS = {  # (German, English)
    "damage_date": rules.FACT_LABELS["damage_date"],
    "description": ("Schadenbeschreibung", "description of the damage"),
    "policy_number": rules.FACT_LABELS["policy_number"],
    "reported_amount_eur": ("gemeldeter Schadenbetrag in EUR", "reported amount in EUR"),
    "document_types": ("Dokumenttyp", "document type"),
}
DOCUMENT_LABELS = {  # the required categories (PHV-5.1); RECHNUNG is met by an invoice or a cost estimate
    "SCHADENMELDUNG": ("Schadenmeldung", "claim report"),
    "RECHNUNG": ("Reparaturrechnung oder Kostenvoranschlag", "repair invoice or cost estimate"),
    "POLICENDATEN": ("Policendaten", "policy data"),
}
RECEIPT_NOTE = "PURCHASE_RECEIPT_IS_NOT_AN_INVOICE"


class IntakeStatus(StrEnum):
    INVALID = "INVALID"  # an entry is malformed; takes precedence over missing entries
    INCOMPLETE = "INCOMPLETE"  # an entry or a required document category is missing
    READY_FOR_REVIEW = "READY_FOR_REVIEW"  # formally complete; nothing verified, no cover confirmed


class IntakeRequest(BaseModel):
    """The contract with the caller. Any field may be missing or empty: the validation reports that instead."""

    model_config = ConfigDict(extra="forbid", strict=True)

    damage_date: str | None = None
    description: str | None = None
    policy_number: str | None = None
    reported_amount_eur: str | None = None
    document_types: list[str] | None = None


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str  # never repeats the input


class NormalizedIntake(BaseModel):
    damage_date: str | None  # ISO date
    description: str | None
    policy_number: str | None
    reported_amount_eur: str | None  # Decimal as a string, e.g. "289.00"
    document_types: list[str]  # supported types only, upper case, no duplicates


class FollowUpDraft(BaseModel):
    banner: str = DRAFT_BANNER
    status: Literal["DRAFT_NOT_SENT"] = "DRAFT_NOT_SENT"
    recipient: Literal["POLICYHOLDER"] = "POLICYHOLDER"
    subject: str
    body: str


class IntakeRecord(BaseModel):
    intake_id: str
    received_at: str
    synthetic: Literal[True] = True
    intake_status: IntakeStatus
    summary: Msg
    normalized: NormalizedIntake
    missing_fields: list[str]
    missing_document_categories: list[str]
    validation_errors: list[ValidationIssue]
    notes: list[str]
    follow_up_draft: FollowUpDraft | None
    document_check_status: Literal["DECLARED_ONLY"] = "DECLARED_ONLY"  # declared, not received or read
    claimpilot_handover: Literal["NOT_SUBMITTED"] = "NOT_SUBMITTED"  # the agent never sees an intake record


def new_intake_id() -> str:
    return f"INT-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6]}"


def _clean(value: str | None) -> str | None:
    return (value.strip() or None) if value is not None else None


def _parse_date(value: str) -> date | None:
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _label(field: str, lang: int) -> str:
    return FIELD_LABELS[field.split("[")[0]][lang]


def _summary(status: IntakeStatus, missing: list[str], missing_docs: list[str],
             errors: list[ValidationIssue]) -> Msg:
    if status == IntakeStatus.INVALID:
        fields = list(dict.fromkeys(issue.field.split("[")[0] for issue in errors))
        return Msg(de="Ungültige Eingaben: " + ", ".join(_label(f, 0) for f in fields)
                   + ". Bitte die Erfassung korrigieren.",
                   en="Invalid entries: " + ", ".join(_label(f, 1) for f in fields) + ". Please correct the entry.")
    if status == IntakeStatus.INCOMPLETE:
        de = [_label(f, 0) for f in missing] + [DOCUMENT_LABELS[c][0] for c in missing_docs]
        en = [_label(f, 1) for f in missing] + [DOCUMENT_LABELS[c][1] for c in missing_docs]
        return Msg(de="Unvollständig. Es fehlt: " + ", ".join(de) + ". Rückfrageentwurf erstellt, nicht versendet.",
                   en="Incomplete. Missing: " + ", ".join(en) + ". Follow-up draft created, not sent.")
    return Msg(de="Formal vollständig. Unterlagen nur angegeben, nicht geprüft. Nicht an ClaimPilot übergeben.",
               en="Formally complete. Documents declared only, not checked. Not handed to ClaimPilot.")


def _draft(intake_id: str, missing: list[str], missing_docs: list[str], notes: list[str]) -> FollowUpDraft:
    """A German request for the missing items. Built from fixed texts only, never from the reporter's input."""
    items = [FIELD_LABELS[f][0] for f in missing] + [DOCUMENT_LABELS[c][0] for c in missing_docs]
    lines = ["Sehr geehrte Damen und Herren,", "",
             f"vielen Dank für Ihre Schadenmeldung (Vorgang {intake_id}). "
             "Für die weitere Bearbeitung fehlen uns noch folgende Angaben und Unterlagen:", ""]
    lines += [f"- {item}" for item in items]
    if RECEIPT_NOTE in notes:
        lines += ["", "Hinweis: Ein Kaufbeleg ersetzt weder eine Reparaturrechnung noch einen Kostenvoranschlag."]
    lines += ["", "Bitte reichen Sie diese nach. Erst dann können wir Ihre Meldung prüfen.", "",
              "Mit freundlichen Grüßen", "Ihr Schadenservice (synthetische Demo)"]
    return FollowUpDraft(subject=f"Ihre Schadenmeldung {intake_id}: fehlende Angaben und Unterlagen",
                         body="\n".join(lines))


def validate_intake(request: IntakeRequest, *, intake_id: str | None = None,
                    today: date | None = None) -> IntakeRecord:
    """Normalise and classify one intake. INVALID beats INCOMPLETE beats READY_FOR_REVIEW."""
    intake_id = intake_id or new_intake_id()
    today = today or date.today()
    errors: list[ValidationIssue] = []
    missing: list[str] = []
    values: dict[str, str | None] = {}

    for name in REQUIRED_FIELDS:
        value = _clean(getattr(request, name))
        if value is None:
            missing.append(name)
        elif len(value) > MAX_LENGTH[name]:
            errors.append(ValidationIssue(field=name, code="FIELD_TOO_LONG",
                                          message=f"At most {MAX_LENGTH[name]} characters."))
            value = None
        values[name] = value

    if values["damage_date"] is not None:
        damage_date = _parse_date(values["damage_date"])
        values["damage_date"] = None
        if damage_date is None:
            errors.append(ValidationIssue(field="damage_date", code="DATE_INVALID",
                                          message="Not a calendar date in the format YYYY-MM-DD or DD.MM.YYYY."))
        elif damage_date > today:
            errors.append(ValidationIssue(field="damage_date", code="DATE_IN_FUTURE",
                                          message="The damage date lies in the future."))
        else:
            values["damage_date"] = damage_date.isoformat()

    if values["reported_amount_eur"] is not None:
        amount = rules.parse_amount(values["reported_amount_eur"])
        values["reported_amount_eur"] = None
        if amount is None:
            errors.append(ValidationIssue(field="reported_amount_eur", code="AMOUNT_INVALID",
                                          message="Not an amount such as 289,00 or 1.150,00 or 1150.00 (EUR)."))
        elif amount <= 0:
            errors.append(ValidationIssue(field="reported_amount_eur", code="AMOUNT_NOT_POSITIVE",
                                          message="The amount must be greater than 0."))
        else:
            values["reported_amount_eur"] = str(amount)

    declared: list[str] = []
    for index, entry in enumerate(request.document_types or []):
        code = entry.strip().upper()
        if not code:
            continue
        if code not in SUPPORTED_DOCUMENT_TYPES:
            errors.append(ValidationIssue(field=f"document_types[{index}]", code="UNSUPPORTED_DOCUMENT_TYPE",
                                          message="Use one of: " + ", ".join(SUPPORTED_DOCUMENT_TYPES) + "."))
        elif code not in declared:
            declared.append(code)

    present = set(declared)
    missing_docs = [category for category in REQUIRED_DOCUMENT_CATEGORIES
                    if not present & (INVOICE_TYPES if category == "RECHNUNG" else {category})]
    notes = [RECEIPT_NOTE] if "KAUFBELEG" in present and not present & INVOICE_TYPES else []

    if errors:
        status = IntakeStatus.INVALID
    elif missing or missing_docs:
        status = IntakeStatus.INCOMPLETE
    else:
        status = IntakeStatus.READY_FOR_REVIEW

    return IntakeRecord(
        intake_id=intake_id, received_at=now(), intake_status=status,
        summary=_summary(status, missing, missing_docs, errors),
        normalized=NormalizedIntake(**values, document_types=declared),
        missing_fields=missing, missing_document_categories=missing_docs, validation_errors=errors, notes=notes,
        follow_up_draft=_draft(intake_id, missing, missing_docs, notes) if status == IntakeStatus.INCOMPLETE else None,
    )


def save_record(record: IntakeRecord, intake_dir: Path = INTAKE_DIR) -> Path:
    """Store the record as <intake_dir>/<intake_id>.json. An existing record is never overwritten."""
    if not INTAKE_ID_PATTERN.match(record.intake_id):
        raise ValueError("invalid intake id")
    intake_dir.mkdir(parents=True, exist_ok=True)
    path = intake_dir / f"{record.intake_id}.json"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(record.model_dump_json(indent=2))
    return path
