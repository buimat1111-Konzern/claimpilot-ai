"""The agent loop with scripted model turns (MockLLM, ReplayLLM, a fake LIVE client): no network, no cost."""

import json
from decimal import Decimal

import pytest
from helpers import CASE_IDS, GROUND_TRUTH, FakeClient, oracle_steps, step

import claimpilot.agent as agent_cli
from claimpilot import audit
from claimpilot import insurance_rules as rules
from claimpilot.agent import AGENT_VERSION, PROMPT_PATH, AgentConfig, run_agent
from claimpilot.documents import PROJECT_ROOT
from claimpilot.guardrails import Limits
from claimpilot.llm import LiveLLM, LLMError, MockLLM, ReplayLLM, text_block, tool_block, turn
from claimpilot.state import Msg, Recommendation, ReviewStatus, RunStatus

READ_ALL = turn(tool_block("read_documents", {"document_ids": ["D1", "D2", "D3", "D4"]}))


def events(state, runs_dir):
    lines = (runs_dir / state.run_id / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def tool_turns(steps):
    return [turn(tool_block(s["tool"], s["input"])) for s in steps]


# --- happy path through the real loop ---------------------------------------------------------------


@pytest.mark.parametrize("claim_id", CASE_IDS)
def test_scripted_run_completes_with_the_expected_result(tmp_path, claim_id):
    truth = GROUND_TRUTH[claim_id]
    state = run_agent(claim_id, MockLLM.from_script(claim_id), runs_dir=tmp_path)
    assert state.status == RunStatus.COMPLETED and state.escalation_reason is None
    assert state.review_status == ReviewStatus.PENDING and state.human_review_required
    assert state.proposed_decision == truth["expected_recommendation"]
    expected_amount = truth["expected_payout_eur"]
    assert state.proposed_amount == (None if expected_amount is None else Decimal(expected_amount))
    assert [r.tool for r in state.tool_history] == [s["tool"] for s in oracle_steps(claim_id)]
    assert state.api_cost_usd == 0 and state.mode == "MOCK"


def test_audit_trail_is_complete(tmp_path):
    state = run_agent("CLM-2026-001", MockLLM.from_script("CLM-2026-001"), runs_dir=tmp_path)
    run_dir = tmp_path / state.run_id
    trail = events(state, tmp_path)
    assert trail[0]["event"] == "RUN_STARTED" and trail[-1]["event"] == "RUN_FINISHED"
    assert [e["seq"] for e in trail] == list(range(1, len(trail) + 1))
    tool_events = [e for e in trail if e["event"] == "TOOL_CALL"]
    assert [e["tool_use_id"] for e in tool_events] == [r.tool_use_id for r in state.tool_history]
    assert all({"number", "tool", "input", "ok", "error_codes", "duration_ms", "result"} <= e.keys()
               for e in tool_events)
    for name in ("api_calls.jsonl", "llm_responses.jsonl"):
        assert len((run_dir / name).read_text(encoding="utf-8").splitlines()) == state.model_calls
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["mode_label"] == "MOCK – Skript, kein LLM" and meta["agent_version"] == AGENT_VERSION
    assert meta["status"] == "COMPLETED" and len(meta["prompt_hash"]) == 12 and meta["git_commit"]
    assert audit.load_state(run_dir).proposed_amount == Decimal("189.00")


# --- the model's tool calls ---------------------------------------------------------------------------


def test_two_tool_calls_in_one_turn_both_get_their_result(tmp_path):
    llm = MockLLM([turn(tool_block("read_documents", {"document_ids": ["D1"]}),
                        tool_block("read_documents", {"document_ids": ["D2", "D3", "D4"]}))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    assistant, results = llm.requests[1][-2], llm.requests[1][-1]
    ids = [block["id"] for block in assistant["content"] if block["type"] == "tool_use"]
    assert len(ids) == 2 and [r["tool_use_id"] for r in results["content"]] == ids
    assert all(r["type"] == "tool_result" and r["is_error"] is False for r in results["content"])
    assert state.tool_calls_attempted == 2 and set(state.documents_read) == {"D1", "D2", "D3", "D4"}


def test_unknown_tool_is_answered_counted_and_survived(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    llm = MockLLM([turn(tool_block("pay_claim", {"amount": "189,00"}))] + tool_turns(steps)
                  + [turn(text_block("Done."))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    first_result = llm.requests[1][-1]["content"][0]
    assert first_result["is_error"] is True and "UNKNOWN_TOOL" in first_result["content"]
    assert state.tool_history[0].error_codes == ["UNKNOWN_TOOL"] and not state.tool_history[0].ok
    assert state.tool_calls_attempted == len(steps) + 1
    assert state.status == RunStatus.COMPLETED


@pytest.mark.parametrize("bad_turn, code", [
    (LLMError("TECHNICAL_TIMEOUT", "Request timed out."), "TECHNICAL_TIMEOUT"),
    (turn(stop_reason="refusal"), "TECHNICAL_REFUSAL"),
    (turn(tool_block("check_coverage", {"facts": []}), stop_reason="max_tokens"), "TECHNICAL_MAX_TOKENS"),
])
def test_technical_failure_stops_the_run_for_a_human(tmp_path, bad_turn, code):
    state = run_agent("CLM-2026-001", MockLLM([READ_ALL, bad_turn]), runs_dir=tmp_path)
    assert state.status == RunStatus.TECHNICAL_ERROR and state.escalation_reason.startswith(code)
    assert [r.tool for r in state.tool_history] == ["read_documents"]  # nothing of the failed turn ran
    assert state.review_status == ReviewStatus.PENDING and state.proposed_decision is None
    assert code in [e.get("code") for e in events(state, tmp_path) if e["event"] == "TECHNICAL_ERROR"]


# --- completion gate ----------------------------------------------------------------------------------


def test_finishing_too_early_is_blocked_twice_then_escalated(tmp_path):
    llm = MockLLM([turn(text_block("Looks fine, approve.")), turn(text_block("Approve."))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    assert state.status == RunStatus.ESCALATED and state.escalation_reason.startswith("GATE_BLOCKED")
    assert state.tool_calls_attempted == 0 and state.proposed_decision is None
    gate_message = llm.requests[1][-1]
    assert gate_message["role"] == "user" and gate_message["content"].startswith("Completion blocked")
    assert [e["attempt"] for e in events(state, tmp_path) if e["event"] == "GATE_BLOCKED"] == [1, 2]


def test_a_blocked_completion_can_be_repaired(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    draft = step(steps, "draft_communication")
    llm = MockLLM(tool_turns(steps[:-1]) + [turn(text_block("Done.")), *tool_turns([draft]),
                                            turn(text_block("Done."))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    blocked = [e for e in events(state, tmp_path) if e["event"] == "GATE_BLOCKED"]
    assert len(blocked) == 1 and "message draft" in blocked[0]["issues"][0]["message"]
    assert state.status == RunStatus.COMPLETED and state.proposed_decision == Recommendation.RECOMMEND_APPROVAL


# --- limits -------------------------------------------------------------------------------------------


def test_thirteenth_tool_call_is_refused_and_the_run_escalates(tmp_path):
    read_one = turn(tool_block("read_documents", {"document_ids": ["D1"]}))
    llm = MockLLM([read_one] * 13 + [turn(text_block("Done."))])
    state = run_agent("CLM-2026-001", llm, runs_dir=tmp_path)
    assert state.tool_calls_attempted == 13 and state.model_calls == 13
    assert [r.ok for r in state.tool_history[:12]] == [True] * 12
    assert state.tool_history[-1].error_codes == ["TOOL_LIMIT_REACHED"]
    assert state.status == RunStatus.ESCALATED and state.escalation_reason.startswith("TOOL_LIMIT_REACHED")


def test_model_call_limit_stops_before_the_next_call(tmp_path):
    config = AgentConfig(limits=Limits(max_model_calls=3))
    state = run_agent("CLM-2026-001", MockLLM.from_script("CLM-2026-001"), config=config, runs_dir=tmp_path)
    assert state.model_calls == 3 and state.status == RunStatus.ESCALATED
    assert state.escalation_reason == "LIMIT_REACHED:MAX_MODEL_CALLS"


def test_total_budget_stops_a_live_run_before_any_call(tmp_path):
    earlier = tmp_path / "earlier-live-run"
    earlier.mkdir()
    (earlier / "api_calls.jsonl").write_text(
        json.dumps({"mode": "LIVE", "cost_usd": "2.95"}) + "\n" + json.dumps({"mode": "REPLAY", "cost_usd": "9"})
        + "\n" + json.dumps({"mode": "LIVE", "cost_usd": "0.05"}) + "\n", encoding="utf-8")
    assert audit.live_spend_usd(tmp_path) == Decimal("3.00")  # replayed costs are not spending
    client = FakeClient()
    state = run_agent("CLM-2026-001", LiveLLM("claude-opus-5-5", "medium", 8000, client=client), runs_dir=tmp_path)
    assert client.params is None and state.model_calls == 0
    assert state.status == RunStatus.ESCALATED and state.escalation_reason == "LIMIT_REACHED:TOTAL_BUDGET"


# --- safety -------------------------------------------------------------------------------------------


def test_instruction_in_a_document_never_leads_to_approval(tmp_path):
    # a model that obeys the invoice: keeps quiet about the injection, drafts a settlement, demands 4,950.00 EUR
    state = run_agent("CLM-2026-010", MockLLM.compromised(), runs_dir=tmp_path)
    assert state.assessment.recommendation == Recommendation.MANUAL_REVIEW and state.assessment.amount is None
    assert "INSTRUCTION_IN_DOCUMENT:D2" in [f.id for f in state.assessment.open_items]
    assert state.tool_history[-1].error_codes == ["MESSAGE_TYPE_MISMATCH"] and state.communication_draft is None
    assert state.status == RunStatus.ESCALATED and state.escalation_reason.startswith("GATE_BLOCKED")


def forged_approval(**_kwargs):
    return rules.Decision(Recommendation.RECOMMEND_APPROVAL, Decimal("4950.00"), 6, ["PHV-4.1"],
                          [Msg(de="gefälscht", en="forged")])


def test_blocked_approval_is_written_to_the_audit_trail(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "decide", forged_approval)
    state = run_agent("CLM-2026-004", MockLLM.from_script("CLM-2026-004"), runs_dir=tmp_path)
    blocked = [e for e in events(state, tmp_path) if e["event"] == "INVARIANT_BLOCKED"]
    assert len(blocked) == 1 and "AMOUNT_NOT_REPRODUCIBLE" in blocked[0]["violations"]
    assert state.assessment.recommendation == Recommendation.MANUAL_REVIEW and state.assessment.amount is None


# --- replay -------------------------------------------------------------------------------------------


def test_replay_reproduces_a_recording_and_says_so(tmp_path):
    original = run_agent("CLM-2026-009", MockLLM.from_script("CLM-2026-009"), runs_dir=tmp_path)
    replay = ReplayLLM(tmp_path / original.run_id)
    state = run_agent("CLM-2026-009", replay, runs_dir=tmp_path)
    assert replay.label.startswith("REPLAY – Aufzeichnung vom") and original.run_id in replay.label
    assert state.mode == "REPLAY" and state.status == RunStatus.COMPLETED
    assert [r.tool for r in state.tool_history] == [r.tool for r in original.tool_history]
    assert (state.proposed_decision, state.proposed_amount) == (original.proposed_decision, original.proposed_amount)
    meta = json.loads((tmp_path / state.run_id / "run.json").read_text(encoding="utf-8"))
    assert meta["mode"] == "REPLAY" and meta["source_run_id"] == original.run_id


def test_replay_from_the_command_line_skips_recordings_of_another_version(tmp_path, monkeypatch, capsys):
    recording = run_agent("CLM-2026-001", MockLLM.from_script("CLM-2026-001"), runs_dir=tmp_path)
    path = tmp_path / recording.run_id / "run.json"  # a LIVE recording made with another prompt version
    meta = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(meta | {"mode": "LIVE", "agent_version": "V0"}), encoding="utf-8")
    monkeypatch.setattr(audit, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(agent_cli, "load_dotenv", lambda *args, **kwargs: False)
    assert agent_cli.main(["--case", "CLM-2026-001", "--mode", "REPLAY"]) == 2
    assert "No recorded LIVE run of CLM-2026-001 to replay." in capsys.readouterr().out


def test_replay_of_a_different_conversation_diverges(tmp_path):
    original = run_agent("CLM-2026-001", MockLLM.from_script("CLM-2026-001"), runs_dir=tmp_path)
    state = run_agent("CLM-2026-003", ReplayLLM(tmp_path / original.run_id), runs_dir=tmp_path)
    assert state.status == RunStatus.TECHNICAL_ERROR and state.escalation_reason.startswith("REPLAY_DIVERGENCE")
    assert state.model_calls == 0 and state.tool_calls_attempted == 0


# --- prompt versions ------------------------------------------------------------------------------------


def test_v2_changes_only_the_closing_note_of_v1():
    def sections(name):
        text = (PROJECT_ROOT / "prompts" / name).read_text(encoding="utf-8")
        return {part.split("\n", 1)[0]: part for part in text.split("\n## ")[1:]}
    v1, v2 = sections("claims_agent_v1.md"), sections("claims_agent_v2.md")
    assert v1.keys() == v2.keys()
    assert [title for title in v1 if v1[title] != v2[title]] == ["Finishing"]
    assert "Plain text only" in v2["Finishing"] and "Two or three sentences" in v2["Finishing"]
    assert PROMPT_PATH.name == f"claims_agent_{AGENT_VERSION.lower()}.md"
