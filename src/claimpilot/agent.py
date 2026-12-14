"""The agent loop: Claude picks the next tool, Python runs and checks it and enforces every limit.

    uv run python -m claimpilot.agent --case CLM-2026-001 --mode MOCK

The conversation is append-only: system prompt and tools stay fixed, and every model turn and tool result is
appended unchanged, so returned thinking blocks stay valid and the prompt cache keeps working.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from claimpilot import audit, guardrails
from claimpilot import insurance_rules as rules
from claimpilot.documents import CASES_DIR, PROJECT_ROOT, load_policy
from claimpilot.guardrails import Limits
from claimpilot.llm import LLMError, LLMResponse, create_llm, fingerprint
from claimpilot.state import ClaimState, ReviewStatus, RunStatus, ToolCallRecord
from claimpilot.tools import TOOL_DEFINITIONS, CaseContext, ToolOutcome, execute_tool

AGENT_VERSION = "V2"  # V2 changes only the closing note in "Finishing"; V1 stays in prompts/ for its recordings
PROMPT_PATH = PROJECT_ROOT / "prompts" / "claims_agent_v2.md"
MAX_GATE_BLOCKS = 2  # a second blocked completion escalates the run
EventHandler = Callable[[str, dict[str, Any]], None]


@dataclass(frozen=True)
class AgentConfig:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    limits: Limits = field(default_factory=Limits)

    @classmethod
    def from_env(cls) -> AgentConfig:
        """Model, effort and total budget from the environment (.env); defaults otherwise."""
        return cls(model=os.environ.get("CLAIMPILOT_MODEL") or "claude-opus-5-5",
                   effort=os.environ.get("CLAIMPILOT_EFFORT") or "medium",
                   limits=Limits(total_budget_usd=Decimal(os.environ.get("CLAIMPILOT_BUDGET_USD") or "3.00")))


def system_prompt(limits: Limits) -> str:
    """The prompt file plus the synthetic policy, rendered from data/policy.json so there is one source."""
    policy = load_policy()
    prompt = PROMPT_PATH.read_text(encoding="utf-8").replace("{max_tool_calls}", str(limits.max_tool_calls))
    lines = [prompt.rstrip(), "", "## Synthetic demo policy", "", policy["synthetic_notice"]["en"],
             f"Deductible {policy['deductible_eur']} EUR per claim, limit {policy['limit_eur']} EUR.", ""]
    lines += [f"- {c['id']} {c['title_en']}: {c['text_en']}" for c in policy["clauses"]]
    return "\n".join(lines) + "\n"


def task_message(ctx: CaseContext) -> str:
    """The first user turn: claim metadata and the list of documents, but no document content."""
    case = ctx.case
    amount = rules.format_eur(Decimal(case.reported_amount_eur)) if case.reported_amount_eur else "not stated"
    documents = "\n".join(f"- {d.doc_id} ({d.doc_type}): {d.title}" for d in case.documents)
    return (f"Process claim {case.claim_id}: {case.line_of_business}, {case.claim_type}, synthetic data, received "
            f"{date.fromisoformat(case.received_at):%d.%m.%Y}.\n"
            f"Reported at intake: {case.damage_type['en']}, {amount}.\n\n"
            f"Documents of this claim:\n{documents}\n\n"
            "Produce the decision template and the matching message draft.")


def _limit_outcome(limits: Limits) -> ToolOutcome:
    content = {"ok": False, "error_code": "TOOL_LIMIT_REACHED",
               "message": f"The limit of {limits.max_tool_calls} tool calls is reached; the run stops for a human."}
    return ToolOutcome(content=content, text=json.dumps(content, ensure_ascii=False, separators=(",", ":")),
                       is_error=True, error_codes=["TOOL_LIMIT_REACHED"])


def _gate_message(issues: list[guardrails.Issue]) -> str:
    return "Completion blocked. Still missing:\n" + "\n".join(f"- {i.code}: {i.message}" for i in issues)


def _account(state: ClaimState, response: LLMResponse) -> None:
    state.model_calls += 1
    state.input_tokens += response.usage["input_tokens"]
    state.output_tokens += response.usage["output_tokens"]
    state.cache_read_tokens += response.usage["cache_read_input_tokens"]
    state.cache_write_tokens += response.usage["cache_creation_input_tokens"]
    state.api_cost_usd += response.cost_usd


def run_agent(claim_id: str, llm: Any, *, config: AgentConfig | None = None, runs_dir: Path = audit.RUNS_DIR,
              cases_dir: Path = CASES_DIR, on_event: EventHandler | None = None) -> ClaimState:
    """Process one claim until completion, escalation or a technical error, and return the final state.

    llm is a MockLLM, LiveLLM or ReplayLLM. Every run gets its own folder in runs_dir with a full audit trail.
    """
    config = config or AgentConfig()
    limits = config.limits
    ctx = CaseContext(claim_id, cases_dir)
    run_id = audit.new_run_id(claim_id, llm.mode)
    state = ClaimState.from_case(ctx.case, run_id=run_id, mode=llm.mode, model=llm.model,
                                 agent_version=AGENT_VERSION)
    log = audit.AuditLog(runs_dir / run_id, run_id, claim_id)
    system, tools = system_prompt(limits), TOOL_DEFINITIONS
    messages: list[dict[str, Any]] = [{"role": "user", "content": task_message(ctx)}]
    spent_before = audit.live_spend_usd(runs_dir) if llm.mode == "LIVE" else Decimal("0")
    metadata = {
        "run_id": run_id, "claim_id": claim_id, "mode": llm.mode, "mode_label": llm.label, "model": llm.model,
        "effort": llm.effort, "agent_version": AGENT_VERSION, "git_commit": audit.git_commit(),
        "prompt_file": PROMPT_PATH.name, "prompt_hash": audit.short_hash(system),
        "tools_hash": audit.short_hash(json.dumps(tools, sort_keys=True)), "limits": asdict(limits),
        "source_run_id": getattr(llm, "source_run_id", None), "started_at": audit.now(),
    }
    started = time.monotonic()

    def emit(kind: str, **data: Any) -> None:
        entry = log.event(kind, **data)
        if on_event:
            on_event(kind, entry)

    def run_tool(block: dict[str, Any]) -> ToolOutcome:
        state.tool_calls_attempted += 1  # every attempt counts, invalid ones included
        number = state.tool_calls_attempted
        t0 = time.monotonic()
        if guardrails.tool_limit_reached(state, limits):
            outcome = _limit_outcome(limits)
        else:
            outcome = execute_tool(block["name"], block["input"], state, ctx)
        duration_ms = round((time.monotonic() - t0) * 1000)
        state.tool_history.append(ToolCallRecord(number=number, tool_use_id=block["id"], tool=block["name"],
                                                 ok=not outcome.is_error, error_codes=outcome.error_codes,
                                                 duration_ms=duration_ms))
        emit("TOOL_CALL", number=number, tool_use_id=block["id"], tool=block["name"], input=block["input"],
             ok=not outcome.is_error, error_codes=outcome.error_codes, duration_ms=duration_ms,
             state_changes=outcome.state_changes, result=outcome.content)
        assessment = state.assessment
        if block["name"] == "assess_claim" and not outcome.is_error and assessment and assessment.invariant_blocked:
            emit("INVARIANT_BLOCKED", violations=assessment.invariant_violations)
        return outcome

    def loop() -> tuple[RunStatus, str | None]:
        context_tokens, gate_blocks = 0, 0
        while True:
            spent = spent_before + (state.api_cost_usd if llm.mode == "LIVE" else Decimal("0"))
            code = guardrails.limit_reached(state, limits, elapsed_seconds=time.monotonic() - started,
                                            total_spent_usd=spent, context_tokens=context_tokens)
            if code:
                emit("LIMIT_REACHED", limit=code)
                return RunStatus.ESCALATED, f"LIMIT_REACHED:{code}"

            number = state.model_calls + 1
            request_fingerprint = fingerprint(system, tools, messages)
            t0 = time.monotonic()
            try:
                response = llm.create(system=system, tools=tools, messages=messages)
            except LLMError as exc:
                emit("TECHNICAL_ERROR", call=number, code=exc.code, message=str(exc))
                return RunStatus.TECHNICAL_ERROR, f"{exc.code}: {exc}"
            duration_ms = round((time.monotonic() - t0) * 1000)
            _account(state, response)
            context_tokens = sum(response.usage.values())
            log.api_call(call=number, mode=llm.mode, requested_model=llm.model, model=response.model,
                         request_id=response.request_id, stop_reason=response.stop_reason,
                         stop_details=response.stop_details, usage=response.usage,
                         cost_usd=str(response.cost_usd), price_known=response.price_known,
                         fallback_used=response.fallback_used,
                         input_transformations=response.input_transformations, duration_ms=duration_ms,
                         request_fingerprint=request_fingerprint)
            log.llm_response(call=number, request_fingerprint=request_fingerprint, response=response.to_record())
            messages.append({"role": "assistant", "content": response.content})
            tool_uses = [block for block in response.content if block["type"] == "tool_use"]
            emit("MODEL_CALL", call=number, model=response.model, stop_reason=response.stop_reason,
                 tools_requested=[block["name"] for block in tool_uses], usage=response.usage,
                 cost_usd=str(response.cost_usd), duration_ms=duration_ms, fallback_used=response.fallback_used)

            if response.stop_reason in ("refusal", "max_tokens"):  # an incomplete turn: run none of its tools
                code = "TECHNICAL_REFUSAL" if response.stop_reason == "refusal" else "TECHNICAL_MAX_TOKENS"
                emit("TECHNICAL_ERROR", call=number, code=code, stop_details=response.stop_details)
                return RunStatus.TECHNICAL_ERROR, f"{code}: the model call ended with {response.stop_reason}."

            if not tool_uses:  # the model wants to finish: only the completion gate decides
                issues = guardrails.completion_issues(state)
                if not issues:
                    return RunStatus.COMPLETED, None
                gate_blocks += 1
                emit("GATE_BLOCKED", attempt=gate_blocks,
                     issues=[{"code": i.code, "message": i.message} for i in issues])
                if gate_blocks >= MAX_GATE_BLOCKS:
                    return RunStatus.ESCALATED, f"GATE_BLOCKED: completion was blocked {gate_blocks} times."
                messages.append({"role": "user", "content": _gate_message(issues)})
                continue

            results = []
            for block in tool_uses:  # every tool_use gets its tool_result, with the same ID
                outcome = run_tool(block)
                results.append({"type": "tool_result", "tool_use_id": block["id"], "content": outcome.text,
                                "is_error": outcome.is_error})
            messages.append({"role": "user", "content": results})
            if guardrails.tool_limit_reached(state, limits):
                return RunStatus.ESCALATED, f"TOOL_LIMIT_REACHED: more than {limits.max_tool_calls} tool calls."

    log.write_metadata(metadata)
    state.status = RunStatus.RUNNING
    log.save_state(state)
    emit("RUN_STARTED", **{key: metadata[key] for key in ("mode", "mode_label", "model", "effort",
                                                          "agent_version", "git_commit", "prompt_hash")})
    status, reason = RunStatus.INTERRUPTED, "INTERRUPTED: the run stopped before it finished."
    try:
        status, reason = loop()
    except Exception as exc:  # a bug in our own code still ends with a complete audit trail
        status, reason = RunStatus.TECHNICAL_ERROR, f"TECHNICAL_INTERNAL: {type(exc).__name__}: {exc}"
    finally:
        state.status, state.escalation_reason = status, reason
        state.review_status = ReviewStatus.PENDING  # every outcome waits for a human; nothing is paid or sent
        state.duration_seconds = round(time.monotonic() - started, 2)
        log.save_state(state)
        log.write_metadata(metadata | {"status": status, "finished_at": audit.now()})
        emit("RUN_FINISHED", status=status, reason=reason, recommendation=state.proposed_decision,
             amount=state.proposed_amount, tool_sequence=[r.tool for r in state.tool_history],
             tool_calls=state.tool_calls_attempted, model_calls=state.model_calls,
             cost_usd=str(state.api_cost_usd), duration_seconds=state.duration_seconds)
    return state


# --- command line ---------------------------------------------------------------------------------------


def _print_event(kind: str, entry: dict[str, Any]) -> None:
    if kind == "MODEL_CALL":
        usage = entry["usage"]
        print(f"  model call {entry['call']}: {entry['model']}, {entry['stop_reason']}, "
              f"tools {entry['tools_requested'] or '-'}, tokens in {usage['input_tokens']} out "
              f"{usage['output_tokens']} cache read {usage['cache_read_input_tokens']} write "
              f"{usage['cache_creation_input_tokens']}, ${Decimal(entry['cost_usd']):.4f}, {entry['duration_ms']} ms")
    elif kind == "TOOL_CALL":
        codes = ", ".join(entry["error_codes"]) or "-"
        print(f"  tool call {entry['number']}: {entry['tool']} {'ok' if entry['ok'] else 'ERROR'} (codes: {codes})")
    elif kind in ("GATE_BLOCKED", "INVARIANT_BLOCKED", "LIMIT_REACHED", "TECHNICAL_ERROR"):
        details = {k: v for k, v in entry.items() if k not in ("seq", "ts", "run_id", "claim_id", "event")}
        print(f"  {kind}: {json.dumps(details, ensure_ascii=False, default=str)}")


def _print_summary(state: ClaimState, limits: Limits) -> None:
    amount = rules.format_eur(state.proposed_amount) if state.proposed_amount is not None else "open"
    reason = f" ({state.escalation_reason})" if state.escalation_reason else ""
    cost_note = {"LIVE": "calculated estimate, not the provider's bill",
                 "REPLAY": "recorded run, nothing billed now", "MOCK": "no LLM"}[state.mode]
    print(f"\nRun {state.run_id}: {state.status}{reason}")
    print(f"Recommendation: {state.proposed_decision or '-'} | amount: {amount} | review: {state.review_status}")
    print(f"Tool calls ({state.tool_calls_attempted}/{limits.max_tool_calls}): "
          + " -> ".join(r.tool for r in state.tool_history))
    print(f"Model calls: {state.model_calls} | tokens in {state.input_tokens}, out {state.output_tokens}, "
          f"cache read {state.cache_read_tokens}, cache write {state.cache_write_tokens}")
    print(f"Cost: ${state.api_cost_usd:.4f} ({cost_note}) | duration {state.duration_seconds:.1f} s")
    print(f"Audit trail: runs/{state.run_id}/ | nothing was paid and no message was sent.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m claimpilot.agent",
                                     description="Run the ClaimPilot agent on one synthetic claim.")
    parser.add_argument("--case", required=True, help="claim ID, e.g. CLM-2026-001")
    parser.add_argument("--mode", choices=["MOCK", "LIVE", "REPLAY"], help="default: CLAIMPILOT_MODE or MOCK")
    parser.add_argument("--replay-run", help="REPLAY: run ID of the recording (default: latest LIVE run of the case and agent version)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv(PROJECT_ROOT / ".env")  # the key stays inside this process; it is never printed or logged
    mode = (args.mode or os.environ.get("CLAIMPILOT_MODE") or "MOCK").upper()
    config = AgentConfig.from_env()
    if mode == "LIVE" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("API key present: no. Put ANTHROPIC_API_KEY into .env (see .env.example).")
        return 2
    replay_dir = None
    if mode == "REPLAY":
        recorded = [r["run_id"] for r in audit.find_runs(audit.RUNS_DIR, claim_id=args.case, mode="LIVE")
                    if r.get("agent_version") == AGENT_VERSION]  # another prompt would diverge at once
        run_id = args.replay_run or (recorded[-1] if recorded else None)
        if run_id is None:
            print(f"No recorded LIVE run of {args.case} to replay.")
            return 2
        replay_dir = audit.RUNS_DIR / run_id
        if not (replay_dir / "llm_responses.jsonl").exists():
            print(f"No recording found in runs/{run_id}/.")
            return 2
    llm = create_llm(mode, args.case, model=config.model, effort=config.effort,
                     max_tokens=config.limits.max_tokens_per_call, replay_dir=replay_dir)
    print(f"{llm.label} | {args.case}")
    state = run_agent(args.case, llm, config=config, on_event=_print_event)
    _print_summary(state, config.limits)
    return 0 if state.status == RunStatus.COMPLETED else 1


if __name__ == "__main__":
    raise SystemExit(main())
