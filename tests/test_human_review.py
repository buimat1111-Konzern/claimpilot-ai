"""Human review: only the local review status and the audit trail change; nothing is paid or sent."""

import json

import pytest

from claimpilot.agent import run_agent
from claimpilot.audit import ReviewError, load_state, record_review
from claimpilot.llm import MockLLM, text_block, turn
from claimpilot.state import ReviewStatus, RunStatus


def completed_run(tmp_path, claim_id="CLM-2026-001"):
    state = run_agent(claim_id, MockLLM.from_script(claim_id), runs_dir=tmp_path)
    assert state.status == RunStatus.COMPLETED
    return state, tmp_path / state.run_id


def last_event(run_dir):
    return json.loads((run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()[-1])


def test_approval_changes_only_the_review_status(tmp_path):
    state, run_dir = completed_run(tmp_path)
    reviewed = record_review(run_dir, "APPROVED")
    assert reviewed.review_status == ReviewStatus.APPROVED == load_state(run_dir).review_status
    assert (reviewed.proposed_decision, reviewed.proposed_amount) == (state.proposed_decision, state.proposed_amount)
    assert reviewed.communication_draft.status == "DRAFT_NOT_SENT"
    event = last_event(run_dir)
    assert event["event"] == "REVIEW" and event["decision"] == "APPROVED" and event["previous"] == "PENDING"
    assert event["amount"] == "189.00" and event["seq"] > 1


def test_a_review_decision_is_recorded_once(tmp_path):
    _, run_dir = completed_run(tmp_path)
    record_review(run_dir, "APPROVED")
    with pytest.raises(ReviewError):
        record_review(run_dir, "FORWARDED")


def test_a_correction_needs_a_note(tmp_path):
    _, run_dir = completed_run(tmp_path)
    with pytest.raises(ReviewError):
        record_review(run_dir, "CORRECTED", "   ")
    reviewed = record_review(run_dir, "CORRECTED", "Betrag nach Rückfrage bestätigt.")
    assert reviewed.review_status == ReviewStatus.CORRECTED
    assert last_event(run_dir)["note"] == "Betrag nach Rückfrage bestätigt."


def test_an_escalated_run_can_only_be_forwarded(tmp_path):
    llm = MockLLM([turn(text_block("Done.")), turn(text_block("Done."))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    run_dir = tmp_path / state.run_id
    assert state.status == RunStatus.ESCALATED and state.review_status == ReviewStatus.PENDING
    for decision in ("APPROVED", "CORRECTED"):
        with pytest.raises(ReviewError):
            record_review(run_dir, decision, "note")
    assert record_review(run_dir, "FORWARDED", "Manuelle Bearbeitung").review_status == ReviewStatus.FORWARDED


def test_only_review_decisions_are_accepted(tmp_path):
    _, run_dir = completed_run(tmp_path)
    with pytest.raises(ValueError):
        record_review(run_dir, "PAID")
    with pytest.raises(ReviewError):
        record_review(run_dir, "PENDING")
    assert load_state(run_dir).review_status == ReviewStatus.PENDING
