"""Shared test helpers: ground truth, oracle scripts, fresh runs and case copies (no API calls)."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from claimpilot.documents import CASES_DIR, DATA_DIR, PROJECT_ROOT, list_case_ids
from claimpilot.state import ClaimState
from claimpilot.tools import CaseContext, ToolOutcome, execute_tool

ORACLE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "oracle"
GROUND_TRUTH = {c["claim_id"]: c for c in
                json.loads((DATA_DIR / "ground_truth" / "expected.json").read_text(encoding="utf-8"))["cases"]}
CASE_IDS = list_case_ids()


def oracle_steps(claim_id: str) -> list[dict]:
    """A fresh (deep) copy of the oracle's tool calls, safe to modify in a test."""
    oracle = json.loads((ORACLE_DIR / f"{claim_id}.json").read_text(encoding="utf-8"))
    return copy.deepcopy(oracle["steps"])


def new_run(claim_id: str, cases_dir: Path = CASES_DIR) -> tuple[ClaimState, CaseContext]:
    ctx = CaseContext(claim_id, cases_dir)
    state = ClaimState.from_case(ctx.case, run_id="test", mode="MOCK", model="test-script", agent_version="test")
    return state, ctx


def run_steps(state: ClaimState, ctx: CaseContext, steps: list[dict]) -> list[ToolOutcome]:
    return [execute_tool(step["tool"], step["input"], state, ctx) for step in steps]


def step(steps: list[dict], tool: str) -> dict:
    return next(s for s in steps if s["tool"] == tool)


def copy_case(claim_id: str, tmp_path: Path) -> Path:
    """Copy one case into tmp_path and return the cases directory to pass to new_run()."""
    shutil.copytree(CASES_DIR / claim_id, tmp_path / claim_id)
    return tmp_path
