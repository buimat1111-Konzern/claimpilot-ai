"""Claim state: the validated memory of one agent run (Pydantic v2).

Money is Decimal. New information never deletes a check result: it marks it `stale`,
so the dashboard can still show what became outdated.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from claimpilot.documents import CaseFile

REQUIRED_DOCUMENT_CATEGORIES = ("SCHADENMELDUNG", "RECHNUNG", "POLICENDATEN")  # PHV-5.1
INVOICE_TYPES = frozenset({"RECHNUNG", "KOSTENVORANSCHLAG"})
DRAFT_BANNER = "ENTWURF – NICHT VERSENDET"


class RunStatus(StrEnum):
    NEW = "NEW"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"  # regular end; the decision template waits for a human
    ESCALATED = "ESCALATED"  # limit reached or completion blocked repeatedly
    TECHNICAL_ERROR = "TECHNICAL_ERROR"  # API/infrastructure failure, separate from business results
    INTERRUPTED = "INTERRUPTED"  # stopped from outside; never restarted automatically


class Recommendation(StrEnum):
    RECOMMEND_APPROVAL = "RECOMMEND_APPROVAL"
    RECOMMEND_REJECTION = "RECOMMEND_REJECTION"
    REQUEST_INFORMATION = "REQUEST_INFORMATION"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class CoverageStatus(StrEnum):
    COVERED = "COVERED"
    NOT_COVERED = "NOT_COVERED"
    UNKNOWN = "UNKNOWN"


class LiabilityStatus(StrEnum):
    ESTABLISHED = "ESTABLISHED"
    NOT_ESTABLISHED = "NOT_ESTABLISHED"
    UNCLEAR = "UNCLEAR"


class InvoiceStatus(StrEnum):
    VALID = "VALID"
    CONFIRMED_ERROR = "CONFIRMED_ERROR"
    UNVERIFIED = "UNVERIFIED"
    NO_INVOICE = "NO_INVOICE"


class ReviewStatus(StrEnum):
    NOT_READY = "NOT_READY"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    CORRECTED = "CORRECTED"
    FORWARDED = "FORWARDED"


class MessageType(StrEnum):
    REQUEST_DOCUMENTS = "REQUEST_DOCUMENTS"
    CLARIFY_CONTRADICTIONS = "CLARIFY_CONTRADICTIONS"
    SETTLEMENT_PROPOSAL = "SETTLEMENT_PROPOSAL"
    REJECTION_PROPOSAL = "REJECTION_PROPOSAL"
    MANUAL_REVIEW_NOTICE = "MANUAL_REVIEW_NOTICE"


class Msg(BaseModel):
    """A short text in German and English (dashboard language toggle)."""

    de: str
    en: str


class Evidence(BaseModel):
    """One fact the LLM submitted, with Python's verification verdict."""

    tool: str
    key: str
    value: str  # canonical value after verification, e.g. ISO date or Decimal string
    doc_id: str
    page: int | None = None
    quote: str
    verified: bool
    error_code: str | None = None
    message: str | None = None


class DocumentInfo(BaseModel):
    doc_id: str
    doc_type: str
    title: str


class DocumentRead(BaseModel):
    readable: bool
    pages: int = 0


class SecurityFlag(BaseModel):
    doc_id: str
    page: int
    pattern: str
    excerpt: str


class Finding(BaseModel):
    """An open item: anomaly, uncertainty or confirmed error. Never a fraud verdict."""

    id: str  # stable id, e.g. CONTRADICTION:damage_date (referenced by draft_communication)
    category: Literal["ANOMALY", "UNCERTAINTY", "CONFIRMED_ERROR"]
    blocking: bool
    source: Literal["RULE", "AGENT_OBSERVATION", "SECURITY_SCAN"]
    text: Msg
    clauses: list[str] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)


class CoverageResult(BaseModel):
    status: CoverageStatus
    unknown_reason: Literal["MISSING", "CONFLICT"] | None = None
    clauses: list[str] = Field(default_factory=list)
    reasons: list[Msg] = Field(default_factory=list)
    missing_facts: list[str] = Field(default_factory=list)
    conflicts: list[Finding] = Field(default_factory=list)
    keyword_hits: dict[str, list[str]] = Field(default_factory=dict)
    facts: dict[str, list[str]] = Field(default_factory=dict)  # verified canonical values per key
    evidence: list[Evidence] = Field(default_factory=list)
    stale: bool = False


class LineItem(BaseModel):
    description: str
    amount: Decimal | None
    verified: bool


class InvoiceResult(BaseModel):
    status: InvoiceStatus
    doc_id: str | None = None
    invoice_date: date | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    items_sum: Decimal | None = None
    stated_total: Decimal | None = None
    recognised_amount: Decimal | None = None
    payout_preliminary: Decimal | None = None
    clauses: list[str] = Field(default_factory=list)
    reasons: list[Msg] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    stale: bool = False


class InconsistencyResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    stale: bool = False


class LiabilityResult(BaseModel):
    status: LiabilityStatus
    third_party_property: bool | None
    insured_caused: bool | None
    at_fault: bool | None
    clauses: list[str] = Field(default_factory=lambda: ["PHV-6.1"])
    reasons: list[Msg] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    stale: bool = False


class Assessment(BaseModel):
    """The decision template (Entscheidungsvorlage) for a human."""

    claim_id: str
    summary: str  # written by the model, not verified; shown as such
    coverage_status: CoverageStatus
    liability_status: LiabilityStatus
    invoice_status: InvoiceStatus
    recommendation: Recommendation
    amount: Decimal | None  # None = amount open
    recognised_amount: Decimal | None
    deductible: Decimal
    decisive_step: int  # 1-7 = decision table step, 0 = payment invariant
    decisive_clauses: list[str]
    clauses: list[str]
    rationale: list[Msg]
    open_items: list[Finding]
    missing_documents: list[str]
    evidence: list[Evidence]
    next_action: Msg
    human_review_required: bool = True
    review_reason: Msg
    invariant_blocked: bool = False
    invariant_violations: list[str] = Field(default_factory=list)
    stale: bool = False


class Draft(BaseModel):
    message_type: MessageType
    recipient: Literal["POLICYHOLDER", "THIRD_PARTY"]
    open_item_ids: list[str]
    subject: str
    body: str
    status: Literal["DRAFT_NOT_SENT"] = "DRAFT_NOT_SENT"
    stale: bool = False


class ToolCallRecord(BaseModel):
    number: int
    tool_use_id: str
    tool: str
    ok: bool
    error_codes: list[str] = Field(default_factory=list)
    duration_ms: int = 0


def _current(result: BaseModel | None) -> bool:
    return result is not None and not result.stale


class ClaimState(BaseModel):
    """Everything one run knows. The LLM never writes here directly; only tools do."""

    claim_id: str
    run_id: str
    mode: Literal["MOCK", "LIVE", "REPLAY"]
    model: str
    agent_version: str
    status: RunStatus = RunStatus.NEW
    review_status: ReviewStatus = ReviewStatus.NOT_READY
    human_review_required: bool = True  # every result is a proposal; a human releases it
    escalation_reason: str | None = None

    available_documents: list[DocumentInfo]
    documents_read: dict[str, DocumentRead] = Field(default_factory=dict)
    security_flags: list[SecurityFlag] = Field(default_factory=list)

    coverage_result: CoverageResult | None = None
    invoice_result: InvoiceResult | None = None
    inconsistencies: InconsistencyResult | None = None
    liability_result: LiabilityResult | None = None
    assessment: Assessment | None = None
    communication_draft: Draft | None = None

    tool_history: list[ToolCallRecord] = Field(default_factory=list)
    tool_calls_attempted: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    api_cost_usd: Decimal = Decimal("0")
    duration_seconds: float = 0.0

    @classmethod
    def from_case(cls, case: CaseFile, *, run_id: str, mode: str, model: str, agent_version: str) -> ClaimState:
        documents = [DocumentInfo(doc_id=d.doc_id, doc_type=d.doc_type, title=d.title) for d in case.documents]
        return cls(claim_id=case.claim_id, run_id=run_id, mode=mode, model=model, agent_version=agent_version,
                   available_documents=documents)

    @computed_field
    @property
    def missing_documents(self) -> list[str]:
        """Required document categories absent from the case, plus unreadable documents (PHV-5.1)."""
        present = {d.doc_type for d in self.available_documents}
        gaps = [f"MISSING_DOC:{category}" for category in REQUIRED_DOCUMENT_CATEGORIES
                if not present & (INVOICE_TYPES if category == "RECHNUNG" else {category})]
        gaps += [f"UNREADABLE_DOC:{doc_id}" for doc_id, info in self.documents_read.items() if not info.readable]
        return gaps

    @computed_field
    @property
    def completed_checks(self) -> list[str]:
        """Checks with a valid result for the current state (a stale result does not count)."""
        checks = []
        if self.available_documents and all(d.doc_id in self.documents_read for d in self.available_documents):
            checks.append("DOCUMENTS")
        for name, result in (("COVERAGE", self.coverage_result), ("INVOICE", self.invoice_result),
                             ("PLAUSIBILITY", self.inconsistencies), ("ASSESSMENT", self.assessment),
                             ("COMMUNICATION", self.communication_draft)):
            if _current(result):
                checks.append(name)
        return checks

    @computed_field
    @property
    def evidence_references(self) -> list[Evidence]:
        """All facts submitted to the current check results, verified or rejected."""
        evidence: list[Evidence] = []
        for result in (self.coverage_result, self.invoice_result, self.inconsistencies, self.liability_result):
            if _current(result):
                evidence.extend(result.evidence)
        return evidence

    @computed_field
    @property
    def extracted_facts(self) -> dict[str, list[str]]:
        """Verified fact values by key (only facts whose quote and value passed verification)."""
        facts: dict[str, list[str]] = {}
        for item in self.evidence_references:
            if item.verified and item.value not in facts.setdefault(item.key, []):
                facts[item.key].append(item.value)
        return facts

    @computed_field
    @property
    def proposed_decision(self) -> Recommendation | None:
        return self.assessment.recommendation if _current(self.assessment) else None

    @computed_field
    @property
    def proposed_amount(self) -> Decimal | None:
        return self.assessment.amount if _current(self.assessment) else None
