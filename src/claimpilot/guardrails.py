"""Process guardrails: mandatory checks, prerequisites, completion gate, invalidation and limits.

Python enforces these rules. The model only learns about them through tool results and the
completion gate; Python never runs a tool on its own.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from claimpilot.state import INVOICE_TYPES, ClaimState, MessageType, Recommendation

ALLOWED_MESSAGE_TYPES = {
    Recommendation.RECOMMEND_APPROVAL: {MessageType.SETTLEMENT_PROPOSAL},
    Recommendation.RECOMMEND_REJECTION: {MessageType.REJECTION_PROPOSAL},
    Recommendation.REQUEST_INFORMATION: {MessageType.REQUEST_DOCUMENTS},
    Recommendation.MANUAL_REVIEW: {MessageType.MANUAL_REVIEW_NOTICE, MessageType.CLARIFY_CONTRADICTIONS},
}
BASE_TOOLS = ("read_documents", "check_coverage", "check_inconsistencies", "assess_claim", "draft_communication")


def required_tools(doc_types: Iterable[str]) -> list[str]:
    """Mandatory tools of a case: the base five, plus validate_invoice if an invoice or cost estimate exists."""
    tools = list(BASE_TOOLS)
    if INVOICE_TYPES & set(doc_types):
        tools.insert(2, "validate_invoice")
    return tools


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


def _check_issue(result, label: str) -> Issue | None:
    if result is None:
        return Issue("PREREQUISITES_NOT_MET", f"No {label} result yet.")
    if result.stale:
        return Issue("STALE_RESULT", f"The {label} result is outdated by newer information.")
    return None


def invoice_check_required(state: ClaimState) -> bool:
    """True if the case holds an invoice or cost estimate that is readable or not read yet."""
    for doc in state.available_documents:
        if doc.doc_type in INVOICE_TYPES:
            info = state.documents_read.get(doc.doc_id)
            if info is None or info.readable:
                return True
    return False


def mandatory_check_issues(state: ClaimState) -> list[Issue]:
    """What is missing before assess_claim: documents requested, coverage, invoice (if any), plausibility."""
    issues = [Issue("PREREQUISITES_NOT_MET", f"Document {d.doc_id} has not been requested yet.")
              for d in state.available_documents if d.doc_id not in state.documents_read]
    checks = [(state.coverage_result, "coverage check")]
    if invoice_check_required(state):
        checks.append((state.invoice_result, "invoice check"))
    checks.append((state.inconsistencies, "plausibility check"))
    issues += [issue for issue in (_check_issue(r, label) for r, label in checks) if issue]
    return issues


def prerequisite_issues(tool: str, state: ClaimState) -> list[Issue]:
    if tool == "assess_claim":
        return mandatory_check_issues(state)
    if tool == "draft_communication":
        issue = _check_issue(state.assessment, "assessment")
        return [issue] if issue else []
    return []


def completion_issues(state: ClaimState) -> list[Issue]:
    """The completion gate: current mandatory checks, a current assessment and a fitting current draft."""
    issues = mandatory_check_issues(state)
    for result, label in ((state.assessment, "assessment"), (state.communication_draft, "message draft")):
        issue = _check_issue(result, label)
        if issue:
            issues.append(issue)
    assessment, draft = state.assessment, state.communication_draft
    if (assessment and draft and not assessment.stale and not draft.stale
            and draft.message_type not in ALLOWED_MESSAGE_TYPES[assessment.recommendation]):
        issues.append(Issue("MESSAGE_TYPE_MISMATCH",
                            f"Draft type {draft.message_type} does not fit {assessment.recommendation}."))
    return issues


# --- invalidation: new information never deletes results, it marks them stale -----------


def invalidate_checks(state: ClaimState) -> None:
    """A newly read document makes every check result outdated."""
    for result in (state.coverage_result, state.invoice_result, state.inconsistencies):
        if result is not None:
            result.stale = True
    invalidate_assessment(state)


def invalidate_assessment(state: ClaimState) -> None:
    """A new check result makes the assessment (incl. liability) and the draft outdated."""
    for result in (state.assessment, state.liability_result):
        if result is not None:
            result.stale = True
    invalidate_draft(state)


def invalidate_draft(state: ClaimState) -> None:
    if state.communication_draft is not None:
        state.communication_draft.stale = True


# --- limits ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Limits:
    max_tool_calls: int = 12  # attempts, invalid ones included
    max_model_calls: int = 16
    max_runtime_seconds: float = 300.0
    max_tokens_per_call: int = 8000
    max_output_tokens: int = 40_000
    max_context_tokens: int = 60_000
    case_budget_usd: Decimal = Decimal("0.50")
    total_budget_usd: Decimal = Decimal("3.00")  # local estimate, not a provider billing cap


def limit_reached(state: ClaimState, limits: Limits, *, elapsed_seconds: float, total_spent_usd: Decimal,
                  context_tokens: int) -> str | None:
    """Checked before every model call, on what is already used. Returns the limit code or None."""
    if state.model_calls >= limits.max_model_calls:
        return "MAX_MODEL_CALLS"
    if elapsed_seconds >= limits.max_runtime_seconds:
        return "MAX_RUNTIME"
    if state.output_tokens >= limits.max_output_tokens:
        return "MAX_OUTPUT_TOKENS"
    if context_tokens >= limits.max_context_tokens:
        return "MAX_CONTEXT"
    if state.api_cost_usd >= limits.case_budget_usd:
        return "CASE_BUDGET"
    if total_spent_usd >= limits.total_budget_usd:
        return "TOTAL_BUDGET"
    return None


def tool_limit_reached(state: ClaimState, limits: Limits) -> bool:
    """True once the attempt counter (incremented before each tool call) exceeds the limit."""
    return state.tool_calls_attempted > limits.max_tool_calls
