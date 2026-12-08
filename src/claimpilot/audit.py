"""Run artefacts in runs/<run_id>/, one JSON object per line where it is a log.

- run.json: metadata (mode, model, effort, agent version, commit, prompt and tool hashes, limits)
- audit.jsonl: every event of the run (model calls, tool calls, gate, invariant, limits, errors) and human reviews
- api_calls.jsonl: usage and estimated cost per model call
- llm_responses.jsonl: the responses with request fingerprints, for REPLAY
- state.json: the final ClaimState

Nothing here holds the API key, and thinking content is never returned to us, so it is never logged.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from claimpilot.documents import PROJECT_ROOT
from claimpilot.state import ClaimState, ReviewStatus, RunStatus

RUNS_DIR = PROJECT_ROOT / "runs"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def new_run_id(claim_id: str, mode: str) -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{claim_id}-{mode.lower()}-{uuid.uuid4().hex[:4]}"


def git_commit() -> str:
    """Short commit hash, with +dirty if tracked files changed since; 'unknown' without git."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True,
                              timeout=10).stdout.strip()
    try:
        head = git("rev-parse", "--short", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return f"{head}+dirty" if dirty else head


class AuditLog:
    """The append-only files of one run."""

    def __init__(self, run_dir: Path, run_id: str, claim_id: str) -> None:
        self.dir, self.run_id, self.claim_id = run_dir, run_id, claim_id
        run_dir.mkdir(parents=True, exist_ok=True)
        audit = run_dir / "audit.jsonl"
        self.seq = len(audit.read_text(encoding="utf-8").splitlines()) if audit.exists() else 0

    def _append(self, name: str, entry: dict[str, Any]) -> None:
        with (self.dir / name).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def event(self, kind: str, **data: Any) -> dict[str, Any]:
        self.seq += 1
        entry = {"seq": self.seq, "ts": now(), "run_id": self.run_id, "claim_id": self.claim_id, "event": kind,
                 **data}
        self._append("audit.jsonl", entry)
        return entry

    def api_call(self, **data: Any) -> None:
        self._append("api_calls.jsonl", {"ts": now(), "run_id": self.run_id, **data})

    def llm_response(self, **data: Any) -> None:
        self._append("llm_responses.jsonl", data)

    def write_metadata(self, metadata: dict[str, Any]) -> None:
        text = json.dumps(metadata, ensure_ascii=False, indent=2, default=str)
        (self.dir / "run.json").write_text(text, encoding="utf-8")

    def save_state(self, state: ClaimState) -> None:
        (self.dir / "state.json").write_text(state.model_dump_json(indent=2), encoding="utf-8")


def load_state(run_dir: Path) -> ClaimState:
    return ClaimState.model_validate_json((run_dir / "state.json").read_text(encoding="utf-8"))


def find_runs(runs_dir: Path = RUNS_DIR, *, claim_id: str | None = None,
              mode: str | None = None) -> list[dict[str, Any]]:
    """Metadata (run.json) of recorded runs, oldest first."""
    runs = [json.loads(path.read_text(encoding="utf-8")) for path in runs_dir.glob("*/run.json")]
    runs = [r for r in runs if claim_id in (None, r["claim_id"]) and mode in (None, r["mode"])]
    return sorted(runs, key=lambda r: r["started_at"])


def live_spend_usd(runs_dir: Path = RUNS_DIR) -> Decimal:
    """Estimated cost of all LIVE model calls so far, from api_calls.jsonl (so interrupted runs count too)."""
    total = Decimal("0")
    for path in runs_dir.glob("*/api_calls.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("mode") == "LIVE":
                total += Decimal(entry["cost_usd"])
    return total


# --- human review -------------------------------------------------------------------------------------


class ReviewError(ValueError):
    """A review decision that the run's current state does not allow."""


REVIEW_DECISIONS = (ReviewStatus.APPROVED, ReviewStatus.CORRECTED, ReviewStatus.FORWARDED)


def record_review(run_dir: Path, decision: str, note: str = "") -> ClaimState:
    """A human's decision on the decision template.

    It changes only the local review status and appends an audit entry: nothing is paid and nothing is sent.
    Approving or correcting needs a completed run; any run can be forwarded for manual handling.
    """
    state = load_state(run_dir)
    choice = ReviewStatus(decision)
    if choice not in REVIEW_DECISIONS:
        raise ReviewError(f"{decision} is not a review decision.")
    if state.review_status != ReviewStatus.PENDING:
        raise ReviewError(f"No review is pending for this run (review status {state.review_status}).")
    if choice != ReviewStatus.FORWARDED and state.status != RunStatus.COMPLETED:
        raise ReviewError(f"The run ended with {state.status}; it can only be forwarded for manual handling.")
    if choice == ReviewStatus.CORRECTED and not note.strip():
        raise ReviewError("A correction needs a note.")
    log = AuditLog(run_dir, state.run_id, state.claim_id)
    log.event("REVIEW", decision=choice, previous=state.review_status, note=note.strip(),
              recommendation=state.proposed_decision, amount=state.proposed_amount)
    state.review_status = choice
    log.save_state(state)
    return state
