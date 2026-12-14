"""Intake of synthetic claim reports (e.g. from the n8n form): contract, deterministic validation, follow-up draft.

No LLM and no agent run. A new intake record is checked only for form and for the documents the reporter
declared; nothing is read or verified. It is stored for a human and never handed to the agent
(claimpilot_handover NOT_SUBMITTED). Document types and required categories are the agent's own (PHV-5.1).

Optional AI hints come from outside (n8n calls a small model with the user's own key) and are checked here:
each hint names an exclusion category and a quote, and only quotes found verbatim in the stored description
count. Hints are stored next to the record; they never change the record, its status or reach the agent.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from claimpilot import insurance_rules as rules
from claimpilot.audit import now
from claimpilot.documents import PROJECT_ROOT, normalize, squash
from claimpilot.state import DRAFT_BANNER, INVOICE_TYPES, REQUIRED_DOCUMENT_CATEGORIES, Msg
from claimpilot.tools import MAX_QUOTE, MIN_QUOTE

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
CLARIFICATION_TEXTS = {  # fixed German questions for the follow-up draft, one per clarification code
    "AMOUNT_AMBIGUOUS": "Ihre Angabe zum Schadenbetrag ist nicht eindeutig: Es ist nicht erkennbar, ob ein "
                        "Tausenderpunkt oder ein Dezimalkomma gemeint ist. Bitte nennen Sie den Betrag mit Cent, "
                        "z. B. 289,55 EUR oder 1.150,00 EUR.",
}


class IntakeStatus(StrEnum):
    INVALID = "INVALID"  # an entry is malformed; takes precedence over missing entries
    INCOMPLETE = "INCOMPLETE"  # an entry or a required document category is missing, or an entry is ambiguous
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
    clarifications: list[ValidationIssue] = []  # well-formed but ambiguous entries: asked back, never guessed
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
             errors: list[ValidationIssue], clarifications: list[ValidationIssue]) -> Msg:
    if status == IntakeStatus.INVALID:
        fields = list(dict.fromkeys(issue.field.split("[")[0] for issue in errors))
        return Msg(de="Ungültige Eingaben: " + ", ".join(_label(f, 0) for f in fields)
                   + ". Bitte die Erfassung korrigieren.",
                   en="Invalid entries: " + ", ".join(_label(f, 1) for f in fields) + ". Please correct the entry.")
    if status == IntakeStatus.INCOMPLETE:
        de = [_label(f, 0) for f in missing] + [DOCUMENT_LABELS[c][0] for c in missing_docs]
        en = [_label(f, 1) for f in missing] + [DOCUMENT_LABELS[c][1] for c in missing_docs]
        de_parts = ["Es fehlt: " + ", ".join(de) + "."] if de else []
        en_parts = ["Missing: " + ", ".join(en) + "."] if en else []
        if clarifications:
            de_parts.append("Nicht eindeutig: " + ", ".join(_label(i.field, 0) for i in clarifications) + ".")
            en_parts.append("Ambiguous: " + ", ".join(_label(i.field, 1) for i in clarifications) + ".")
        return Msg(de="Unvollständig. " + " ".join(de_parts) + " Rückfrageentwurf erstellt, nicht versendet.",
                   en="Incomplete. " + " ".join(en_parts) + " Follow-up draft created, not sent.")
    return Msg(de="Formal vollständig. Unterlagen nur angegeben, nicht geprüft. Nicht an ClaimPilot übergeben.",
               en="Formally complete. Documents declared only, not checked. Not handed to ClaimPilot.")


def _draft(intake_id: str, missing: list[str], missing_docs: list[str], notes: list[str],
           clarifications: list[ValidationIssue]) -> FollowUpDraft:
    """A German request for the missing or ambiguous items. Built from fixed texts only, never from the
    reporter's input."""
    items = [FIELD_LABELS[f][0] for f in missing] + [DOCUMENT_LABELS[c][0] for c in missing_docs]
    thanks = f"vielen Dank für Ihre Schadenmeldung (Vorgang {intake_id})."
    lines = ["Sehr geehrte Damen und Herren,", ""]
    if items:
        lines += [thanks + " Für die weitere Bearbeitung fehlen uns noch folgende Angaben und Unterlagen:", ""]
        lines += [f"- {item}" for item in items]
    else:
        lines += [thanks]
    if RECEIPT_NOTE in notes:
        lines += ["", "Hinweis: Ein Kaufbeleg ersetzt weder eine Reparaturrechnung noch einen Kostenvoranschlag."]
    lines += [line for issue in clarifications for line in ("", CLARIFICATION_TEXTS[issue.code])]
    closing = "Bitte reichen Sie diese nach. Erst dann" if items else "Erst dann"
    lines += ["", f"{closing} können wir Ihre Meldung prüfen.", "",
              "Mit freundlichen Grüßen", "Ihr Schadenservice (synthetische Demo)"]
    topic = "fehlende Angaben und Unterlagen" if items else "Rückfrage zu Ihren Angaben"
    return FollowUpDraft(subject=f"Ihre Schadenmeldung {intake_id}: {topic}", body="\n".join(lines))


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

    clarifications: list[ValidationIssue] = []
    if values["reported_amount_eur"] is not None:
        raw_amount = values["reported_amount_eur"]
        amount = rules.parse_amount(raw_amount)
        values["reported_amount_eur"] = None
        if rules.is_ambiguous_amount(raw_amount):
            clarifications.append(ValidationIssue(
                field="reported_amount_eur", code="AMOUNT_AMBIGUOUS",
                message="Thousands or decimal separator? Give the amount with cents, e.g. 289,55 or 1.150,00."))
        elif amount is None:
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
    elif missing or missing_docs or clarifications:
        status = IntakeStatus.INCOMPLETE
    else:
        status = IntakeStatus.READY_FOR_REVIEW

    return IntakeRecord(
        intake_id=intake_id, received_at=now(), intake_status=status,
        summary=_summary(status, missing, missing_docs, errors, clarifications),
        normalized=NormalizedIntake(**values, document_types=declared),
        missing_fields=missing, missing_document_categories=missing_docs, validation_errors=errors,
        clarifications=clarifications, notes=notes,
        follow_up_draft=(_draft(intake_id, missing, missing_docs, notes, clarifications)
                         if status == IntakeStatus.INCOMPLETE else None),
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


# --- AI hints (optional, from n8n): checked against the stored description, never a decision ---------------

HINT_CLAUSES = {  # the exclusion each hint category points to (data/policy.json); same categories as the tripwires
    "INTENT": "PHV-3.1", "BORROWED": "PHV-3.2", "PROFESSIONAL": "PHV-3.3", "HOUSEHOLD": "PHV-3.4",
    "MOTOR_VEHICLE": "PHV-3.5",
}
MAX_HINTS = 10
MAX_MODEL_TEXT = 8000
MODEL_PATTERN = re.compile(r"^claude-[a-z0-9-]{1,40}$")
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)  # one Markdown code fence around the JSON
HINT_NOTICE = Msg(de="KI-Hinweis, keine Entscheidung: Nur wörtlich gefundene Zitate zählen. Der Intake-Status "
                     "bleibt unverändert, nichts geht an ClaimPilot; ein Mensch prüft.",
                  en="AI hint, not a decision: only quotes found verbatim count. The intake status stays unchanged "
                     "and nothing goes to ClaimPilot; a human reviews.")


class HintsRequest(BaseModel):
    """What n8n sends after the model call: the intake, the model ID and the model's raw text."""

    model_config = ConfigDict(extra="forbid", strict=True)

    intake_id: str
    model: str
    model_text: str = Field(max_length=MAX_MODEL_TEXT)


class Hint(BaseModel):
    category: str
    clause: str
    label: Msg
    quote: str  # found verbatim in the stored description


class RejectedHint(BaseModel):
    category: str | None
    code: str  # NOT_AN_OBJECT, UNKNOWN_CATEGORY, QUOTE_LENGTH, QUOTE_NOT_FOUND or DUPLICATE
    quote: str | None  # model text, kept for the audit; never shown as Markdown or HTML


class HintsRecord(BaseModel):
    intake_id: str
    created_at: str
    synthetic: Literal[True] = True
    source: Literal["N8N_MODEL_CALL"] = "N8N_MODEL_CALL"
    model: str
    status: Literal["HINT_ONLY"] = "HINT_ONLY"
    intake_status: IntakeStatus  # as stored; a hint never changes it
    verified: list[Hint]
    rejected: list[RejectedHint]
    notice: Msg = HINT_NOTICE
    claimpilot_handover: Literal["NOT_SUBMITTED"] = "NOT_SUBMITTED"


def load_record(intake_id: str, intake_dir: Path = INTAKE_DIR) -> IntakeRecord | None:
    if not INTAKE_ID_PATTERN.fullmatch(intake_id):
        raise ValueError("invalid intake id")
    path = intake_dir / f"{intake_id}.json"
    return IntakeRecord.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None


def hints_path(intake_id: str, intake_dir: Path = INTAKE_DIR) -> Path:
    if not INTAKE_ID_PATTERN.fullmatch(intake_id):
        raise ValueError("invalid intake id")
    return intake_dir / f"{intake_id}-hints.json"


def parse_model_hints(text: str) -> list[object]:
    """The hint list from the model's answer: one JSON object {"hints": [...]}, at most in one code fence.
    Anything else raises ValueError; the caller stores nothing then."""
    text = text.strip()
    fenced = _FENCE.match(text)
    data = json.loads(fenced.group(1) if fenced else text)
    if not isinstance(data, dict) or set(data) != {"hints"} or not isinstance(data["hints"], list):
        raise ValueError("expected exactly {\"hints\": [...]}")
    if len(data["hints"]) > MAX_HINTS:
        raise ValueError(f"more than {MAX_HINTS} hints")
    return data["hints"]


def check_hints(record: IntakeRecord, model: str, items: list[object]) -> HintsRecord:
    """Keep a hint only if its category is known and its quote occurs verbatim (normalised like the agent's
    quote check) in the stored description. Everything else is kept as rejected, with a code."""
    haystack = normalize(record.normalized.description or "")
    verified: list[Hint] = []
    rejected: list[RejectedHint] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"category", "quote"} or not all(
                isinstance(value, str) for value in item.values()):
            rejected.append(RejectedHint(category=None, code="NOT_AN_OBJECT", quote=None))
            continue
        category, quote = item["category"].strip().upper()[:40], squash(item["quote"])
        kept = quote[:MAX_QUOTE] or None
        if category not in HINT_CLAUSES:
            rejected.append(RejectedHint(category=category, code="UNKNOWN_CATEGORY", quote=kept))
        elif not MIN_QUOTE <= len(quote) <= MAX_QUOTE:
            rejected.append(RejectedHint(category=category, code="QUOTE_LENGTH", quote=kept))
        elif normalize(quote) not in haystack:
            rejected.append(RejectedHint(category=category, code="QUOTE_NOT_FOUND", quote=kept))
        elif (category, normalize(quote)) in seen:
            rejected.append(RejectedHint(category=category, code="DUPLICATE", quote=kept))
        else:
            seen.add((category, normalize(quote)))
            de, en = rules.TRIPWIRE_LABELS[category]
            verified.append(Hint(category=category, clause=HINT_CLAUSES[category], label=Msg(de=de, en=en),
                                 quote=quote))
    return HintsRecord(intake_id=record.intake_id, created_at=now(), model=model,
                       intake_status=record.intake_status, verified=verified, rejected=rejected)


def save_hints(hints: HintsRecord, intake_dir: Path = INTAKE_DIR) -> Path:
    """Store the hints as <intake_dir>/<intake_id>-hints.json, once; the intake record itself is not touched."""
    path = hints_path(hints.intake_id, intake_dir)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(hints.model_dump_json(indent=2))
    return path
