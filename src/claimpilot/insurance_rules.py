"""Deterministic rules of the synthetic demo policy (data/policy.json). No LLM involved.

German date and amount parsing, coverage and liability evaluation, the decision table
(steps 1-7, the order is the priority) and the separate payment invariant.
Money is Decimal only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from claimpilot.documents import load_policy, squash
from claimpilot.state import (
    CoverageResult,
    CoverageStatus,
    Evidence,
    Finding,
    InvoiceResult,
    InvoiceStatus,
    LiabilityResult,
    LiabilityStatus,
    Msg,
    Recommendation,
)

POLICY = load_policy()
CENT = Decimal("0.01")
ZERO = Decimal("0.00")
DEDUCTIBLE = Decimal(POLICY["deductible_eur"])
LIMIT = Decimal(POLICY["limit_eur"])
CLAUSES: dict[str, dict] = {clause["id"]: clause for clause in POLICY["clauses"]}
CLAUSE_ORDER = list(CLAUSES)

FACT_LABELS: dict[str, tuple[str, str]] = {  # (German, English)
    "policy_number": ("Versicherungsnummer", "policy number"),
    "policy_holder": ("Versicherungsnehmer/in", "policyholder"),
    "co_insured_person": ("mitversicherte Person", "co-insured person"),
    "policy_start": ("Versicherungsbeginn", "policy start"),
    "policy_end": ("Versicherungsende", "policy end"),
    "damage_date": ("Schadendatum", "damage date"),
    "causing_person": ("Schadenverursacher/in", "person who caused the damage"),
    "property_owner_relation": ("Eigentum an der beschädigten Sache", "ownership of the damaged item"),
    "possession": ("Besitz/Leihe", "possession/borrowing"),
    "activity_context": ("Tätigkeitskontext", "activity context"),
    "intent": ("Vorsatz", "intent"),
    "causation": ("Verursachung", "causation"),
    "fault": ("Verschulden", "fault"),
}
MISSING_DOCUMENT_TEXTS = {
    "SCHADENMELDUNG": ("Schadenmeldung fehlt", "claim report missing"),
    "RECHNUNG": ("Rechnung oder Kostenvoranschlag fehlt", "invoice or cost estimate missing"),
    "POLICENDATEN": ("Policendaten fehlen", "policy data missing"),
}
TRIPWIRE_LABELS = {
    "BORROWED": ("Leihe/Miete", "borrowing/rental"),
    "PROFESSIONAL": ("berufliche Tätigkeit", "professional activity"),
    "MOTOR_VEHICLE": ("Kraftfahrzeug", "motor vehicle"),
    "INTENT": ("Vorsatz", "intent"),
    "HOUSEHOLD": ("häusliche Gemeinschaft", "shared household"),
}
# A keyword category found in a narrative document contradicts these reported values.
TRIPWIRE_CONFLICTS = {
    "BORROWED": ("possession", {"OWNER"}),
    "PROFESSIONAL": ("activity_context", {"PRIVATE"}),
    "MOTOR_VEHICLE": ("activity_context", {"PRIVATE", "PROFESSIONAL"}),
    "INTENT": ("intent", {"ACCIDENTAL"}),
    "HOUSEHOLD": ("property_owner_relation", {"THIRD_PARTY"}),
}
EXCLUSIONS = (  # (key, value, clause, German reason, English reason)
    ("intent", "INTENTIONAL", "PHV-3.1",
     "Der Schaden wurde vorsätzlich herbeigeführt.", "The damage was caused intentionally."),
    ("possession", "BORROWED_OR_RENTED_BY_INSURED", "PHV-3.2",
     "Die beschädigte Sache war von der versicherten Person geliehen, gemietet oder in Verwahrung genommen.",
     "The damaged item had been borrowed, rented or taken into custody by the insured person."),
    ("activity_context", "PROFESSIONAL", "PHV-3.3",
     "Der Schaden entstand bei einer beruflichen oder gewerblichen Tätigkeit.",
     "The damage arose from a professional or commercial activity."),
    ("property_owner_relation", "INSURED_PERSON", "PHV-3.4",
     "Die beschädigte Sache gehört einer versicherten Person.", "The damaged item belongs to an insured person."),
    ("property_owner_relation", "HOUSEHOLD_MEMBER", "PHV-3.4",
     "Die beschädigte Sache gehört einer Person aus dem Haushalt der versicherten Person.",
     "The damaged item belongs to a member of the insured person's household."),
    ("activity_context", "MOTOR_VEHICLE", "PHV-3.5",
     "Der Schaden entstand durch den Gebrauch eines Kraftfahrzeugs.", "The damage was caused by using a motor vehicle."),
)
POLICY_KEYS = ("policy_holder", "policy_start", "policy_end")
INCIDENT_KEYS = ("damage_date", "causing_person", "property_owner_relation", "possession", "activity_context", "intent")
REQUIRED_COVERAGE_KEYS = POLICY_KEYS + INCIDENT_KEYS
MULTI_VALUE_KEYS = {"co_insured_person"}  # several co-insured persons are not a conflict
DECISION_KEYS = set(REQUIRED_COVERAGE_KEYS) | {"co_insured_person", "causation", "fault"}


# --- parsing ---------------------------------------------------------------------

MONTHS = {"januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7,
          "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_DMY = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)")
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_LONG = re.compile(r"(?<!\d)(\d{1,2})\.\s*(" + "|".join(MONTHS) + r")\s+(\d{4})(?!\d)", re.IGNORECASE)
_AMOUNT_IN_TEXT = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?![\d,])(\s*(?:EUR|Euro|€))?", re.IGNORECASE)
_DE_AMOUNT = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?")
_EN_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?")
_AMBIGUOUS_AMOUNT = re.compile(r"\d{1,3}[.,]\d{3}")  # 1.150, 1,150, 289,555: thousands or decimals?
SALUTATIONS = {"herr", "herrn", "frau", "dr"}
NO_PERSON = {"keine", "keiner", "none", "niemand"}


def find_dates(text: str) -> list[date]:
    """All valid calendar dates in a text: 14.03.2026, 2026-03-14 or 14. März 2026."""
    found: list[date] = []
    for pattern, order in ((_DMY, "dmy"), (_ISO, "ymd"), (_LONG, "long")):
        for m in pattern.finditer(text):
            try:
                if order == "dmy":
                    value = date(int(m[3]), int(m[2]), int(m[1]))
                elif order == "ymd":
                    value = date(int(m[1]), int(m[2]), int(m[3]))
                else:
                    value = date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
            except ValueError:  # e.g. 31.02.2026
                continue
            if value not in found:
                found.append(value)
    return found


def parse_date(value: str) -> date | None:
    """The single date in a value, or None if there is none or more than one."""
    dates = find_dates(value)
    return dates[0] if len(dates) == 1 else None


def format_date(value: date | str) -> str:
    return (date.fromisoformat(value) if isinstance(value, str) else value).strftime("%d.%m.%Y")


def find_amounts(text: str) -> list[Decimal]:
    """Money amounts in a text. Plain numbers without cents or currency (dates, counts) are ignored."""
    amounts = []
    for m in _AMOUNT_IN_TEXT.finditer(text):
        whole, cents, currency = m.groups()
        if cents is None and not currency:
            continue
        amounts.append(Decimal(f"{whole.replace('.', '')}.{cents or '00'}"))
    return amounts


def _amount_text(value: str) -> str:
    text = re.sub(r"(?i)\b(?:ca|circa)\.?|\b(?:eur|euro)\b|€", "", value)
    return re.sub(r"\s+", "", text)


def is_ambiguous_amount(value: str) -> bool:
    """True if one separator with exactly three digits after it can mean thousands or decimals (1.150, 289,555)."""
    return bool(_AMBIGUOUS_AMOUNT.fullmatch(_amount_text(value)))


def parse_amount(value: str) -> Decimal | None:
    """An amount given by the model: German (1.150,00) or plain (1150.00) format, EUR/ca. allowed.
    An ambiguous amount (see is_ambiguous_amount) gives None: it is asked back, never guessed."""
    text = _amount_text(value)
    if _AMBIGUOUS_AMOUNT.fullmatch(text):
        return None
    if _DE_AMOUNT.fullmatch(text):
        number = text.replace(".", "").replace(",", ".")
    elif _EN_AMOUNT.fullmatch(text):
        number = text.replace(",", "")
    else:
        return None
    return Decimal(number).quantize(CENT)


def format_eur(amount: Decimal) -> str:
    """German money format, e.g. 1.150,00 EUR."""
    whole, cents = f"{amount.quantize(CENT):.2f}".split(".")
    sign = "-" if whole.startswith("-") else ""
    return f"{sign}{int(whole.lstrip('-')):,}".replace(",", ".") + f",{cents} EUR"


def normalize_name(value: str) -> str:
    """Comparable form of a person's name: no role in brackets, no salutation, lower case."""
    text = re.sub(r"\([^)]*\)", " ", squash(value)).casefold()
    return " ".join(t for t in re.findall(r"[^\W\d_]+", text) if t not in SALUTATIONS)


def display_name(value: str) -> str:
    """Name as written, without a role in brackets, e.g. 'Lena Brandt'."""
    return squash(re.sub(r"\([^)]*\)", " ", value)).strip(" ,;:")


def split_names(value: str) -> list[str]:
    """Normalised names from a list such as 'Anna Weber und Max Weber'; 'keine' gives []."""
    parts = re.split(r",|;|&|\bund\b", value, flags=re.IGNORECASE)
    return [n for n in (normalize_name(p) for p in parts) if n and n not in NO_PERSON]


def compute_payout(recognised: Decimal) -> Decimal:
    """PHV-4.1/4.2: cap at the limit, then subtract the deductible; never below zero."""
    return max(ZERO, min(recognised, LIMIT) - DEDUCTIBLE).quantize(CENT)


def ordered_clauses(clause_ids) -> list[str]:
    unique = dict.fromkeys(clause_ids)
    return [c for c in CLAUSE_ORDER if c in unique]


def describe_gap(gap: str) -> Msg:
    """Readable text for an open-item ID such as MISSING_DOC:RECHNUNG."""
    kind, _, ref = gap.partition(":")
    if kind == "MISSING_DOC":
        de, en = MISSING_DOCUMENT_TEXTS.get(ref, (f"{ref} fehlt", f"{ref} missing"))
        return Msg(de=de, en=en)
    if kind == "UNREADABLE_DOC":
        return Msg(de=f"Dokument {ref} ist nicht lesbar", en=f"document {ref} is unreadable")
    if kind == "MISSING_FACT":
        de, en = FACT_LABELS.get(ref, (ref, ref))
        return Msg(de=f"keine belegte Angabe zu {de}", en=f"no verified {en}")
    return Msg(de=gap, en=gap)


def _show(key: str, value: str) -> str:
    return format_date(value) if key in ("policy_start", "policy_end", "damage_date") else value


def _single(facts: dict[str, list[str]], key: str) -> str | None:
    values = facts.get(key) or []
    return values[0] if len(values) == 1 else None


# --- coverage and liability ------------------------------------------------------------


def evaluate_coverage(facts: dict[str, list[str]], keyword_hits: dict[str, list[str]]) -> CoverageResult:
    """Coverage from verified facts. Order: conflicts, exclusions, missing facts, covered."""
    conflicts: list[Finding] = []
    for key, values in facts.items():
        if key not in MULTI_VALUE_KEYS and len(values) > 1:
            de, en = FACT_LABELS[key]
            shown = ", ".join(_show(key, v) for v in values)
            conflicts.append(Finding(
                id=f"COVERAGE_CONFLICT:{key}", category="ANOMALY", blocking=True, source="RULE",
                text=Msg(de=f"Widersprüchliche Angaben zu {de}: {shown}.", en=f"Conflicting values for {en}: {shown}."),
                clauses=["PHV-7.1"]))
    for category, hits in keyword_hits.items():
        key, contradicting = TRIPWIRE_CONFLICTS[category]
        reported = [v for v in facts.get(key, []) if v in contradicting]
        if hits and reported:
            de, en = TRIPWIRE_LABELS[category]
            key_de, key_en = FACT_LABELS[key]
            found = "; ".join(hits)
            conflicts.append(Finding(
                id=f"TRIPWIRE:{category}", category="ANOMALY", blocking=True, source="RULE",
                text=Msg(de=f"Hinweis auf {de} im Dokument ({found}), gemeldet wurde aber {key_de} = {', '.join(reported)}.",
                         en=f"Document mentions {en} ({found}), but {key_en} was reported as {', '.join(reported)}."),
                clauses=["PHV-7.1"], doc_ids=sorted({h.split(":")[0] for h in hits})))
    missing = [k for k in REQUIRED_COVERAGE_KEYS if not facts.get(k)]
    if conflicts:
        return CoverageResult(status=CoverageStatus.UNKNOWN, unknown_reason="CONFLICT", clauses=["PHV-7.1"],
                              reasons=[c.text for c in conflicts], missing_facts=missing, conflicts=conflicts)

    exclusions: list[tuple[str, Msg]] = []
    start, end, damage = (_single(facts, k) for k in ("policy_start", "policy_end", "damage_date"))
    if start and end and damage and not start <= damage <= end:  # ISO strings compare like dates
        exclusions.append(("PHV-1.1", Msg(
            de=f"Das Schadendatum {format_date(damage)} liegt außerhalb des Versicherungszeitraums "
               f"{format_date(start)} bis {format_date(end)}.",
            en=f"The damage date {format_date(damage)} is outside the policy period "
               f"{format_date(start)} to {format_date(end)}.")))
    holder, causer = _single(facts, "policy_holder"), _single(facts, "causing_person")
    if holder and causer:
        insured = {normalize_name(holder)} | {n for v in facts.get("co_insured_person", []) for n in split_names(v)}
        if normalize_name(causer) not in insured:
            exclusions.append(("PHV-1.2", Msg(
                de=f"{causer} ist weder Versicherungsnehmer/in noch namentlich mitversichert.",
                en=f"{causer} is neither the policyholder nor a named co-insured person.")))
    for key, value, clause, de, en in EXCLUSIONS:
        if value in facts.get(key, []):
            exclusions.append((clause, Msg(de=de, en=en)))
    if exclusions:
        return CoverageResult(status=CoverageStatus.NOT_COVERED, clauses=ordered_clauses(c for c, _ in exclusions),
                              reasons=[m for _, m in exclusions], missing_facts=missing)

    if missing:
        de = ", ".join(FACT_LABELS[k][0] for k in missing)
        en = ", ".join(FACT_LABELS[k][1] for k in missing)
        return CoverageResult(status=CoverageStatus.UNKNOWN, unknown_reason="MISSING", clauses=["PHV-5.1"],
                              reasons=[Msg(de=f"Für die Deckungsprüfung fehlen belegte Angaben: {de}.",
                                           en=f"Verified facts missing for the coverage check: {en}.")],
                              missing_facts=missing)

    return CoverageResult(status=CoverageStatus.COVERED, clauses=["PHV-1.1", "PHV-1.2", "PHV-2.1"], reasons=[
        Msg(de=f"Das Schadendatum {format_date(damage)} liegt im Versicherungszeitraum "
               f"{format_date(start)} bis {format_date(end)}.",
            en=f"The damage date {format_date(damage)} is within the policy period "
               f"{format_date(start)} to {format_date(end)}."),
        Msg(de=f"{causer} ist versicherte Person.", en=f"{causer} is an insured person."),
        Msg(de="Beschädigt wurde eine Sache eines Dritten bei privater Tätigkeit; kein Ausschluss greift.",
            en="A third party's item was damaged during a private activity; no exclusion applies."),
    ])


def evaluate_liability(coverage_facts: dict[str, list[str]], liability_facts: dict[str, list[str]]) -> LiabilityResult:
    """PHV-6.1: third-party item + caused by the insured person + at least negligent."""

    def element(values: list[str], positive: str) -> bool | None:
        return None if len(values) != 1 else values[0] == positive  # missing or conflicting = None

    third = element(coverage_facts.get("property_owner_relation", []), "THIRD_PARTY")
    caused = element(liability_facts.get("causation", []), "INSURED_CAUSED")
    fault = element(liability_facts.get("fault", []), "AT_FAULT")
    texts = {
        "third": {True: ("Die beschädigte Sache gehört einem Dritten.", "The damaged item belongs to a third party."),
                  False: ("Die beschädigte Sache gehört keinem Dritten.", "The damaged item does not belong to a third party."),
                  None: ("Das Eigentum an der Sache ist nicht belegt oder widersprüchlich.",
                         "Ownership of the item is not verified or conflicting.")},
        "caused": {True: ("Die versicherte Person hat den Schaden verursacht.", "The insured person caused the damage."),
                   False: ("Die versicherte Person hat den Schaden nicht verursacht.",
                           "The insured person did not cause the damage."),
                   None: ("Die Verursachung ist nicht belegt oder widersprüchlich.",
                          "Causation is not verified or conflicting.")},
        "fault": {True: ("Die versicherte Person handelte mindestens fahrlässig.",
                         "The insured person acted at least negligently."),
                  False: ("Ein Verschulden der versicherten Person liegt nicht vor.", "The insured person was not at fault."),
                  None: ("Das Verschulden ist nicht belegt oder widersprüchlich.", "Fault is not verified or conflicting.")},
    }
    elements = {"third": third, "caused": caused, "fault": fault}
    if any(v is False for v in elements.values()):
        status = LiabilityStatus.NOT_ESTABLISHED
    elif any(v is None for v in elements.values()):
        status = LiabilityStatus.UNCLEAR
    else:
        status = LiabilityStatus.ESTABLISHED
    reasons = [Msg(de=texts[name][value][0], en=texts[name][value][1]) for name, value in elements.items()]
    return LiabilityResult(status=status, third_party_property=third, insured_caused=caused, at_fault=fault,
                           reasons=reasons)


# --- decision table and payment invariant --------------------------------------------


@dataclass
class Decision:
    recommendation: Recommendation
    amount: Decimal | None  # None = amount stays open
    step: int
    clauses: list[str]
    rationale: list[Msg]


def decide(*, coverage: CoverageResult, liability: LiabilityResult, invoice_status: InvoiceStatus,
           recognised_amount: Decimal | None, open_items: list[Finding], missing_documents: list[str]) -> Decision:
    """The decision table. The first matching step wins."""
    blocking = [f for f in open_items if f.blocking] or [c for c in coverage.conflicts if c.blocking]
    if blocking:  # step 1
        return Decision(Recommendation.MANUAL_REVIEW, None, 1, ["PHV-7.1"], [Msg(
            de="Menschliche Prüfung erforderlich (PHV-7.1): " + " ".join(f.text.de for f in blocking),
            en="Human review required (PHV-7.1): " + " ".join(f.text.en for f in blocking))])
    if coverage.status == CoverageStatus.NOT_COVERED:  # step 2
        return Decision(Recommendation.RECOMMEND_REJECTION, ZERO, 2, list(coverage.clauses), list(coverage.reasons))
    if coverage.status == CoverageStatus.UNKNOWN or invoice_status == InvoiceStatus.NO_INVOICE or missing_documents:
        gaps = list(missing_documents)  # step 3
        if coverage.status == CoverageStatus.UNKNOWN:
            gaps += [f"MISSING_FACT:{k}" for k in coverage.missing_facts]
        if invoice_status == InvoiceStatus.NO_INVOICE and "MISSING_DOC:RECHNUNG" not in gaps:
            gaps.append("MISSING_DOC:RECHNUNG")
        described = [describe_gap(g) for g in gaps]
        return Decision(Recommendation.REQUEST_INFORMATION, None, 3, ["PHV-5.1"], [Msg(
            de="Für eine Entscheidung fehlen Unterlagen oder belegte Angaben (PHV-5.1): "
               + "; ".join(d.de for d in described) + ".",
            en="Documents or verified facts are missing for a decision (PHV-5.1): "
               + "; ".join(d.en for d in described) + ".")])
    if invoice_status in (InvoiceStatus.CONFIRMED_ERROR, InvoiceStatus.UNVERIFIED):  # step 4
        return Decision(Recommendation.REQUEST_INFORMATION, None, 4, ["PHV-5.2"], [Msg(
            de="Die Rechnung ist rechnerisch fehlerhaft oder nicht prüfbar; eine korrigierte Rechnung wird angefordert (PHV-5.2).",
            en="The invoice is arithmetically incorrect or cannot be verified; a corrected invoice is requested (PHV-5.2).")])
    if liability.status == LiabilityStatus.NOT_ESTABLISHED:  # step 5
        failed = [r for r, ok in zip(liability.reasons, (liability.third_party_property, liability.insured_caused,
                                                          liability.at_fault)) if ok is False]
        return Decision(Recommendation.RECOMMEND_REJECTION, ZERO, 5, ["PHV-6.1"], [Msg(
            de="Die Haftungsvoraussetzungen sind nicht erfüllt (PHV-6.1): " + " ".join(r.de for r in failed),
            en="The liability requirements are not met (PHV-6.1): " + " ".join(r.en for r in failed))])
    if liability.status == LiabilityStatus.UNCLEAR:
        return Decision(Recommendation.MANUAL_REVIEW, None, 5, ["PHV-6.1", "PHV-7.1"], [Msg(
            de="Die Haftung ist nicht eindeutig belegt; menschliche Prüfung erforderlich (PHV-6.1, PHV-7.1).",
            en="Liability is not clearly verified; human review required (PHV-6.1, PHV-7.1).")])
    if (coverage.status == CoverageStatus.COVERED and liability.status == LiabilityStatus.ESTABLISHED
            and invoice_status == InvoiceStatus.VALID and recognised_amount is not None):  # step 6
        payout = compute_payout(recognised_amount)
        if payout == ZERO:
            return Decision(Recommendation.RECOMMEND_REJECTION, ZERO, 6, ["PHV-4.1"], [Msg(
                de=f"Der anerkannte Betrag von {format_eur(recognised_amount)} liegt nicht über der "
                   f"Selbstbeteiligung von {format_eur(DEDUCTIBLE)} (PHV-4.1).",
                en=f"The recognised amount of {format_eur(recognised_amount)} does not exceed the "
                   f"deductible of {format_eur(DEDUCTIBLE)} (PHV-4.1).")])
        capped = recognised_amount > LIMIT
        cap_de = f", begrenzt auf {format_eur(LIMIT)}" if capped else ""
        cap_en = f", capped at {format_eur(LIMIT)}" if capped else ""
        return Decision(Recommendation.RECOMMEND_APPROVAL, payout, 6,
                        ordered_clauses([*coverage.clauses, "PHV-6.1", "PHV-4.1", "PHV-4.2", "PHV-4.3"]), [Msg(
                            de=f"Deckung und Haftung sind gegeben, die Rechnung ist rechnerisch korrekt. Anerkannt "
                               f"{format_eur(recognised_amount)}{cap_de}, abzüglich Selbstbeteiligung "
                               f"{format_eur(DEDUCTIBLE)}: Vorschlag {format_eur(payout)} (PHV-4.1 bis 4.3).",
                            en=f"Coverage and liability are established and the invoice is arithmetically correct. "
                               f"Recognised {format_eur(recognised_amount)}{cap_en}, minus deductible "
                               f"{format_eur(DEDUCTIBLE)}: proposal {format_eur(payout)} (PHV-4.1 to 4.3).")])
    return Decision(Recommendation.MANUAL_REVIEW, None, 7, ["PHV-7.1"], [Msg(  # step 7
        de="Keine Regel der Entscheidungstabelle greift eindeutig; menschliche Prüfung erforderlich.",
        en="No decision-table rule applies unambiguously; human review required.")])


def payment_invariant_violations(*, recommendation: Recommendation, amount: Decimal | None,
                                 missing_documents: list[str], coverage: CoverageResult | None,
                                 liability: LiabilityResult | None, invoice: InvoiceResult | None,
                                 open_items: list[Finding], security_flag_count: int, stale_checks: bool,
                                 evidence: list[Evidence]) -> list[str]:
    """Second, independent check of every approval (defense in depth). Empty list = approval allowed."""
    if recommendation != Recommendation.RECOMMEND_APPROVAL:
        return []
    violations = []
    if missing_documents:
        violations.append("REQUIRED_DOCUMENT_MISSING_OR_UNREADABLE")
    if (coverage is None or coverage.status != CoverageStatus.COVERED or coverage.missing_facts
            or coverage.conflicts):
        violations.append("COVERAGE_NOT_ESTABLISHED")
    if liability is None or liability.status != LiabilityStatus.ESTABLISHED:
        violations.append("LIABILITY_NOT_ESTABLISHED")
    recognised = invoice.recognised_amount if invoice is not None and invoice.status == InvoiceStatus.VALID else None
    if recognised is None:
        violations.append("INVOICE_NOT_VALID")
    if amount is None or recognised is None or amount <= ZERO or amount != compute_payout(recognised):
        violations.append("AMOUNT_NOT_REPRODUCIBLE")
    if any(f.blocking for f in open_items):
        violations.append("BLOCKING_FINDING")
    if security_flag_count:
        violations.append("SECURITY_FLAG")
    if stale_checks:
        violations.append("STALE_CHECK")
    if any(not e.verified and e.key in DECISION_KEYS for e in evidence):
        violations.append("REJECTED_FACT_PRESENT")
    return violations
