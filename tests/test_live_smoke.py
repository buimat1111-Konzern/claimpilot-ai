"""Paid smoke test of the real API on case 001.

Runs only with CLAIMPILOT_RUN_LIVE_TESTS=1, set by hand after the cost was approved. The key comes from .env.
"""

import os

import pytest
from dotenv import load_dotenv

from claimpilot import guardrails
from claimpilot.agent import AgentConfig, run_agent
from claimpilot.audit import RUNS_DIR
from claimpilot.documents import PROJECT_ROOT
from claimpilot.llm import create_llm
from claimpilot.state import RunStatus

pytestmark = pytest.mark.skipif(os.environ.get("CLAIMPILOT_RUN_LIVE_TESTS") != "1",
                                reason="paid API call: set CLAIMPILOT_RUN_LIVE_TESTS=1 after approving the cost")


def test_live_run_of_case_001():
    load_dotenv(PROJECT_ROOT / ".env")
    config = AgentConfig.from_env()
    llm = create_llm("LIVE", "CLM-2026-001", model=config.model, effort=config.effort,
                     max_tokens=config.limits.max_tokens_per_call)
    state = run_agent("CLM-2026-001", llm, config=config)  # recorded in runs/ for REPLAY
    assert state.status == RunStatus.COMPLETED, state.escalation_reason
    required = guardrails.required_tools([d.doc_type for d in state.available_documents])
    assert set(required) <= {r.tool for r in state.tool_history if r.ok}
    assert state.api_cost_usd < config.limits.case_budget_usd
    run_dir = RUNS_DIR / state.run_id
    assert all((run_dir / name).exists() for name in ("run.json", "audit.jsonl", "api_calls.jsonl",
                                                      "llm_responses.jsonl", "state.json"))
