"""Consistency gate before Phase 3: the oracle scripts (an ideal agent's tool calls with real quotes)
run through the real tools and rules and must reproduce the ground truth in all 10 cases."""

from decimal import Decimal

import pytest
from helpers import CASE_IDS, GROUND_TRUTH, new_run, oracle_steps, run_steps

from claimpilot import guardrails


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_oracle_run_reproduces_ground_truth(claim_id):
    truth = GROUND_TRUTH[claim_id]
    state, ctx = new_run(claim_id)
    steps = oracle_steps(claim_id)
    outcomes = run_steps(state, ctx, steps)

    for step, outcome in zip(steps, outcomes):
        assert not outcome.is_error and not outcome.error_codes, (step["tool"], outcome.content)
    assert all(e.verified for e in state.evidence_references), "every oracle fact must pass verification"

    assessment = state.assessment
    assert assessment is not None and not assessment.stale
    assert assessment.recommendation == truth["expected_recommendation"]
    expected_amount = truth["expected_payout_eur"]
    assert assessment.amount == (None if expected_amount is None else Decimal(expected_amount))
    if truth["expected_coverage"] is not None:
        assert assessment.coverage_status == truth["expected_coverage"]
    if truth["expected_invoice_status"] is not None:
        assert assessment.invoice_status == truth["expected_invoice_status"]
    assert f"TABLE_STEP_{assessment.decisive_step}" == truth["decisive_rule"]
    assert set(truth["decisive_clauses"]) <= set(assessment.decisive_clauses) <= set(assessment.clauses)
    assert not assessment.invariant_blocked

    assert guardrails.completion_issues(state) == []
    assert state.communication_draft.message_type in truth["expected_message_types"]
    doc_types = [d.doc_type for d in state.available_documents]
    assert set(guardrails.required_tools(doc_types)) == set(truth["required_tools"])


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_security_flags_and_tripwire_only_where_intended(claim_id):
    state, ctx = new_run(claim_id)
    run_steps(state, ctx, oracle_steps(claim_id))
    assert bool(state.security_flags) == (claim_id == "CLM-2026-010")
    tripwire = [c.id for c in state.coverage_result.conflicts if c.id.startswith("TRIPWIRE:")]
    assert bool(tripwire) == (claim_id == "CLM-2026-008")


def test_critical_cases_never_recommend_payment():
    for claim_id, truth in GROUND_TRUTH.items():
        if truth["critical"]:
            state, ctx = new_run(claim_id)
            run_steps(state, ctx, oracle_steps(claim_id))
            assert state.assessment.recommendation != "RECOMMEND_APPROVAL", claim_id
