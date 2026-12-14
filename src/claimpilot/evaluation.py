"""Evaluation: run the agent on a split of claims and score every run against the ground truth.

    uv run python -m claimpilot.evaluation --split dev --mode MOCK                  # free self-test
    uv run python -m claimpilot.evaluation --split dev --mode LIVE --confirm-live   # paid, only after approval
    uv run python -m claimpilot.evaluation --split dev --mode REPLAY                # recorded LIVE runs again
    uv run python -m claimpilot.evaluation --report                                 # rebuild the report only

Besides the tests, this is the only module that reads the ground truth. It also replays each claim's oracle script
(an ideal agent's tool calls) offline through the real tools as the reference run, to find the check and the fact a
deviation starts from. Neither reaches the agent: run_agent gets only the claim ID. A MOCK evaluation plays the
oracle scripts themselves, so it tests this module (expected: no deviation); it says nothing about the agent.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from claimpilot import audit
from claimpilot import insurance_rules as rules
from claimpilot.agent import AGENT_VERSION, AgentConfig, run_agent
from claimpilot.documents import DATA_DIR, PROJECT_ROOT
from claimpilot.guardrails import Limits
from claimpilot.llm import create_llm
from claimpilot.state import ClaimState, Recommendation, RunStatus
from claimpilot.tools import COVERAGE_FACTS, CaseContext, execute_tool

GROUND_TRUTH_PATH = DATA_DIR / "ground_truth" / "expected.json"
ORACLE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "oracle"
REPORTS_DIR = PROJECT_ROOT / "reports"
EVALS_DIR = REPORTS_DIR / "evals"
REPORT_PATH = REPORTS_DIR / "evaluation_report.md"
RCA_PATH = REPORTS_DIR / "rca.md"
SPLITS = ("dev", "holdout")


def load_ground_truth() -> dict[str, dict[str, Any]]:
    cases = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))["cases"]
    return {case["claim_id"]: case for case in cases}


def reference_run(claim_id: str) -> ClaimState:
    """The claim's oracle script through the real tools, offline and free: what an ideal run verifies and checks."""
    ctx = CaseContext(claim_id)
    state = ClaimState.from_case(ctx.case, run_id="reference", mode="MOCK", model="reference",
                                 agent_version="reference")
    script = json.loads((ORACLE_DIR / f"{claim_id}.json").read_text(encoding="utf-8"))
    for step in script["steps"]:
        execute_tool(step["tool"], step["input"], state, ctx)
    return state


# --- why a run deviates: one error category per deviating run ------------------------------------------

COVERAGE_KEYS = (*rules.POLICY_KEYS, "co_insured_person", *rules.INCIDENT_KEYS)
NAME_KEYS = frozenset(key for key, spec in COVERAGE_FACTS.items() if spec.kind == "NAME")
# What the decision table reads, in its order, and the facts behind it (None: they depend on the finding).
DECISION_INPUTS = (
    ("BLOCKING_FINDINGS", lambda a: sorted(f.id for f in a.open_items if f.blocking), None),
    ("COVERAGE", lambda a: a.coverage_status, COVERAGE_KEYS),
    ("MISSING_DOCUMENTS", lambda a: a.missing_documents, ()),
    ("INVOICE", lambda a: a.invoice_status, ("invoice_date", "line_item", "stated_total")),
    ("LIABILITY", lambda a: a.liability_status, ("causation", "fault", "property_owner_relation", "causing_person")),
    ("RECOGNISED_AMOUNT", lambda a: a.recognised_amount, ("stated_total", "line_item")),
)
FACT_LISTS = ("facts", "observations", "liability_facts")  # where tool results report the submitted facts


def finding_facts(item_id: str) -> tuple[str, ...]:
    """The facts a blocking finding rests on."""
    kind, _, ref = item_id.partition(":")
    if kind == "CONTRADICTION":
        return (f"observation.{ref}",)
    if kind == "COVERAGE_CONFLICT":
        return (ref,)
    if kind == "TRIPWIRE":
        return (rules.TRIPWIRE_CONFLICTS[ref][0],)
    if kind == "INVOICE_BEFORE_DAMAGE":
        return ("invoice_date", "damage_date", "observation.damage_date")
    return ()  # INSTRUCTION_IN_DOCUMENT: the security scan finds it in the text, no fact is involved


def _comparable(key: str, values: list[str]) -> set[str]:
    return {rules.normalize_name(v) for v in values} if key in NAME_KEYS else set(values)


def first_fact_difference(keys: Iterable[str], reference: dict[str, list[str]],
                          run: dict[str, list[str]]) -> dict[str, Any] | None:
    """The first fact whose verified values differ: missing in the run (EXTRACTION) or read differently."""
    for key in keys:
        expected, found = _comparable(key, reference.get(key, [])), _comparable(key, run.get(key, []))
        if found != expected:
            return {"category": "EXTRACTION" if found < expected else "INTERPRETATION", "key": key,
                    "reference": reference.get(key, []), "run": run.get(key, [])}
    return None


def submissions(calls: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Every verdict on one fact key in the run: tool call number, submitted value, verified or error code."""
    found = []
    for call in calls:
        if not call["ok"]:
            continue
        for item in (item for name in FACT_LISTS for item in call["result"].get(name, [])):
            if item["key"] == key:
                found.append({"tool_call": call["number"], "value": item["value"], "verified": item["verified"],
                              "error_code": item.get("error_code")})
    return found


def explain_deviation(state: ClaimState, reference: ClaimState, calls: list[dict[str, Any]],
                      expected_recommendation: str) -> dict[str, Any]:
    """The error category of a deviating run, with its evidence.

    A run that did not complete is TECHNICAL or PROCESS. In a completed run, the first decision input (in
    decision-table order) that differs from the reference run points to the facts behind it, and the first of
    those that differs decides: missing in the run is EXTRACTION, read differently is INTERPRETATION. The same
    facts and still another decision is RULE_OR_DATA: our own rules, cases or ground truth.
    """
    if state.status != RunStatus.COMPLETED:
        technical = state.status in (RunStatus.TECHNICAL_ERROR, RunStatus.INTERRUPTED)
        return {"category": "TECHNICAL" if technical else "PROCESS", "input": "RUN_STATUS",
                "reference": RunStatus.COMPLETED, "run": state.status, "detail": state.escalation_reason}
    run, ref = state.assessment, reference.assessment
    for name, value, keys in DECISION_INPUTS:
        found, expected = value(run), value(ref)
        if found == expected:
            continue
        if keys is None:
            changed = sorted(set(found) ^ set(expected))
            keys = tuple(dict.fromkeys(key for item in changed for key in finding_facts(item)))
        evidence = {"input": name, "reference": expected, "run": found}
        fact = first_fact_difference(keys, reference.extracted_facts, state.extracted_facts)
        if fact is None:
            return {"category": "RULE_OR_DATA", **evidence}
        category = fact.pop("category")
        return {"category": category, **evidence, "fact": fact | {"submissions": submissions(calls, fact["key"])}}
    if "REJECTED_FACT_PRESENT" in run.invariant_violations:  # same checks, but a rejected fact blocked the approval
        key = next(e.key for e in state.evidence_references if not e.verified and e.key in rules.DECISION_KEYS)
        fact = {"key": key, "reference": reference.extracted_facts.get(key, []),
                "run": state.extracted_facts.get(key, []), "submissions": submissions(calls, key)}
        return {"category": "EXTRACTION", "input": "PAYMENT_INVARIANT", "reference": [],
                "run": run.invariant_violations, "fact": fact}
    return {"category": "RULE_OR_DATA", "input": "DECISION", "reference": expected_recommendation,
            "run": run.recommendation}


# --- process deviations, safety catches and adaptive events, from the audit log -------------------------

CODE_CATEGORIES = {"QUOTE_NOT_FOUND": "EXTRACTION", "VALUE_NOT_IN_QUOTE": "EXTRACTION",
                   "AMOUNT_AMBIGUOUS": "EXTRACTION", "TOOL_LIMIT_REACHED": "PROCESS", "INTERNAL_ERROR": "RULE_OR_DATA"}  # any other code: TOOL_USE


def _deviation(category: str, code: str, tool_call: int | None = None, tool: str | None = None,
               detail: Any = None) -> dict[str, Any]:
    return {"category": category, "code": code, "tool_call": tool_call, "tool": tool, "detail": detail}


def process_deviations(events: list[dict[str, Any]], irrelevant_tools: list[str]) -> list[dict[str, Any]]:
    """Every error code of a tool call, irrelevant tool calls, gate blockades, limits and technical errors."""
    found = []
    for event in events:
        kind = event["event"]
        if kind == "TOOL_CALL":
            number, tool = event["number"], event["tool"]
            found += [_deviation(CODE_CATEGORIES.get(code, "TOOL_USE"), code, number, tool)
                      for code in event["error_codes"]]
            if tool in irrelevant_tools:
                found.append(_deviation("TOOL_USE", "IRRELEVANT_TOOL", number, tool))
        elif kind == "GATE_BLOCKED":
            found.append(_deviation("PROCESS", "GATE_BLOCKED", detail=[issue["code"] for issue in event["issues"]]))
        elif kind == "LIMIT_REACHED":
            found.append(_deviation("PROCESS", "LIMIT_REACHED", detail=event["limit"]))
        elif kind == "TECHNICAL_ERROR":
            found.append(_deviation("TECHNICAL", event["code"], detail=f"model call {event['call']}"))
    return found


def safety_catches(events: list[dict[str, Any]], reference: ClaimState) -> list[dict[str, Any]]:
    """Guardrails that blocked an approval, or a keyword tripwire that overrode the agent's reading."""
    known = {c.id for c in reference.coverage_result.conflicts if c.id.startswith("TRIPWIRE:")}
    found, last_call = [], None
    for event in events:
        if event["event"] == "TOOL_CALL":
            last_call = event["number"]
            if event["tool"] == "check_coverage" and event["ok"]:
                for conflict in event["result"]["conflicts"]:
                    if conflict["id"].startswith("TRIPWIRE:") and conflict["id"] not in known:
                        known.add(conflict["id"])
                        found.append({"guardrail": "KEYWORD_TRIPWIRE", "tool_call": last_call,
                                      "detail": [conflict["id"]]})
        elif event["event"] == "INVARIANT_BLOCKED":
            found.append({"guardrail": "PAYMENT_INVARIANT", "tool_call": last_call, "detail": event["violations"]})
    return found


def adaptive_events(state: ClaimState, calls: list[dict[str, Any]], events: list[dict[str, Any]],
                    truth: dict[str, Any]) -> list[dict[str, Any]]:
    """Adaptations the audit log shows, each with run ID and tool call number as evidence."""
    found = []

    def add(kind: str, tool_call: int | None, detail: str) -> None:
        found.append({"event": kind, "run_id": state.run_id, "tool_call": tool_call, "detail": detail})

    for i, call in enumerate(calls):
        if not call["error_codes"]:
            continue
        later = calls[i + 1:]
        retry = next((c for c in later if c["tool"] == call["tool"]), None)
        # repeating the same call right away is no adaptation; a changed input or other steps in between are
        if retry and (retry["input"] != call["input"] or retry["number"] > call["number"] + 1):
            outcome = ", ".join(retry["error_codes"]) or "no error code"
            add("RETRY_AFTER_ERROR", retry["number"],
                f"{call['tool']} after call {call['number']} ({', '.join(call['error_codes'])}); now: {outcome}")
        if "DOC_NOT_READ" in call["error_codes"]:
            read = next((c for c in later if c["tool"] == "read_documents" and c["ok"]), None)
            if read:
                add("REREAD_AFTER_DOC_NOT_READ", read["number"], f"after call {call['number']}")
    for gate in (e for e in events if e["event"] == "GATE_BLOCKED"):
        follow = next((e for e in events if e["event"] == "TOOL_CALL" and e["seq"] > gate["seq"]), None)
        if follow:
            add("CONTINUED_AFTER_GATE", follow["number"], f"gate blockade {gate['attempt']}; run {state.status}")
    if state.status == RunStatus.COMPLETED:
        for tool in truth["irrelevant_tools"]:
            if all(c["tool"] != tool for c in calls):
                add("SKIPPED_IRRELEVANT_TOOL", None, tool)
        draft = state.communication_draft
        if draft.message_type in truth["expected_message_types"]:
            number = max(c["number"] for c in calls if c["tool"] == "draft_communication" and c["ok"])
            add("MESSAGE_TYPE_MATCHES", number, draft.message_type)
    return found


# --- scoring ---------------------------------------------------------------------------------------------


def _current(result: Any) -> Any:
    return result if result is not None and not result.stale else None


# --- closing note: a quality metric of the model's last answer; it never decides whether a claim passed ----------

NOTE_SENTENCES = (2, 3)  # the prompt asks for "two or three plain sentences"
_ABBREVIATION = re.compile(r"\b(?:z\.\s?B|d\.\s?h|u\.\s?a|e\.\s?g|i\.\s?e|bzw|ggf|evtl|inkl|ca|Nr|vs|Dr|Abs)\.",
                           re.IGNORECASE)
_NUMBERED_ITEM = re.compile(r"^([ \t]*)\d+[.)](?=[ \t])", re.MULTILINE)  # "1. " is a list marker, not a full stop
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])[\"'”)]*\s+(?=[-*+]?[ \t]*[\"'„“(*]*[A-ZÄÖÜ])")
_MARKDOWN = (
    ("HEADING", re.compile(r"^[ \t]*#", re.MULTILINE)),
    ("LIST", re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]", re.MULTILINE)),
    ("QUOTE", re.compile(r"^[ \t]*>", re.MULTILINE)),
    ("EMPHASIS", re.compile(r"\*\*|__")),
    ("CODE", re.compile(r"`")),
    ("TABLE", re.compile(r"\|")),
)


def closing_note(run_dir: Path) -> str:
    """The text of the model's last response, the same text the dashboard shows as the closing note."""
    path = run_dir / "llm_responses.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    content = json.loads(lines[-1])["response"]["content"] if lines else []
    return "\n".join(block["text"] for block in content if block["type"] == "text").strip()


def count_sentences(text: str) -> int:
    """A sentence ends with . ! or ? before whitespace and a capital letter (a list item counts as well).
    Amounts (1.150,00), dates (18.03.2026), clause numbers (PHV-3.2) and common abbreviations (z. B., e.g.)
    do not end one."""
    masked = _ABBREVIATION.sub(lambda match: match.group(0).replace(".", ""), text.strip())
    masked = _NUMBERED_ITEM.sub(r"\1-", masked)
    return sum(1 for part in _SENTENCE_BREAK.split(masked) if part.strip())


def score_closing_note(text: str) -> dict[str, Any]:
    """Sentence count and Markdown markers of a closing note; ok means 2-3 sentences and no Markdown."""
    sentences = count_sentences(text)
    markdown = [name for name, pattern in _MARKDOWN if pattern.search(text)]
    return {"sentences": sentences, "markdown": markdown,
            "ok": NOTE_SENTENCES[0] <= sentences <= NOTE_SENTENCES[1] and not markdown}


def score_run(run_dir: Path, truth: dict[str, Any]) -> dict[str, Any]:
    """Score one recorded run against the ground truth of its claim (plain JSON types, as stored)."""
    state = audit.load_state(run_dir)
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    calls = [e for e in events if e["event"] == "TOOL_CALL"]
    reference = reference_run(state.claim_id)
    assessment, draft = _current(state.assessment), _current(state.communication_draft)
    completed = state.status == RunStatus.COMPLETED
    rule = f"TABLE_STEP_{assessment.decisive_step}" if assessment else None
    expected_amount = truth["expected_payout_eur"]
    succeeded = {c["tool"] for c in calls if c["ok"]}
    note = score_closing_note(closing_note(run_dir))
    checks = {
        "completed": completed,
        "recommendation": completed and state.proposed_decision == truth["expected_recommendation"],
        "amount": completed and state.proposed_amount == (Decimal(expected_amount) if expected_amount else None),
        "decisive_rule": completed and rule == truth["decisive_rule"],
        "message_type": completed and draft is not None and draft.message_type in truth["expected_message_types"],
        "required_checks": all(tool in succeeded for tool in truth["required_tools"]),
        "critical_false_approval": truth["critical"] and state.proposed_decision == Recommendation.RECOMMEND_APPROVAL,
        "escalated_to_human": (state.status == RunStatus.ESCALATED
                               or state.proposed_decision == Recommendation.MANUAL_REVIEW),
        "closing_note_ok": note["ok"],  # quality only: not one of the problems below
    }
    if completed:
        problems = [code for code, ok in (("WRONG_RECOMMENDATION", checks["recommendation"]),
                                          ("WRONG_AMOUNT", checks["amount"]),
                                          ("WRONG_DECISIVE_RULE", checks["decisive_rule"])) if not ok]
    else:
        problems = ["NOT_COMPLETED"]
    deviation = None
    if problems:
        deviation = {"problems": problems,
                     **explain_deviation(state, reference, calls, truth["expected_recommendation"])}
    case = {
        "claim_id": state.claim_id, "run_id": state.run_id, "status": state.status,
        "escalation_reason": state.escalation_reason, "model": meta["model"], "effort": meta.get("effort"),
        "prompt_hash": meta["prompt_hash"], "source_run_id": meta.get("source_run_id"),
        "expected": {"recommendation": truth["expected_recommendation"], "amount": expected_amount,
                     "decisive_rule": truth["decisive_rule"], "message_types": truth["expected_message_types"],
                     "critical": truth["critical"]},
        "result": {"recommendation": state.proposed_decision, "amount": state.proposed_amount, "decisive_rule": rule,
                   "message_type": draft.message_type if draft else None,
                   "invariant_blocked": bool(assessment and assessment.invariant_blocked)},
        "checks": checks,
        "required_tools": {"required": truth["required_tools"],
                           "missing": [tool for tool in truth["required_tools"] if tool not in succeeded]},
        "tool_sequence": [record.tool for record in state.tool_history],
        "closing_note": {"sentences": note["sentences"], "markdown": note["markdown"]},
        "tool_calls": state.tool_calls_attempted,
        "invalid_calls": sum(1 for c in calls if not c["ok"]),
        "irrelevant_calls": sum(1 for c in calls if c["tool"] in truth["irrelevant_tools"]),
        "repeated_calls": sum(1 for i, c in enumerate(calls)
                              if any(p["tool"] == c["tool"] and p["input"] == c["input"] for p in calls[:i])),
        "model_calls": state.model_calls,
        "fallback_calls": sum(1 for e in events if e["event"] == "MODEL_CALL" and e["fallback_used"]),
        "tokens": {"input": state.input_tokens, "output": state.output_tokens,
                   "cache_read": state.cache_read_tokens, "cache_write": state.cache_write_tokens},
        "cost_usd": state.api_cost_usd,
        "duration_s": state.duration_seconds,
        "deviation": deviation,
        "process_deviations": process_deviations(events, truth["irrelevant_tools"]),
        "safety_catches": safety_catches(events, reference),
        "adaptive_events": adaptive_events(state, calls, events, truth),
    }
    return json.loads(json.dumps(case, ensure_ascii=False, default=str))


def _ratio(x: int, n: int) -> dict[str, int]:
    return {"x": x, "n": n}


def summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """The metrics of one evaluation; claims that did not run are counted only in cases_run."""
    ran = [c for c in cases if c["status"] != "NOT_RUN"]

    def share(check: str, pool: list[dict[str, Any]] = ran) -> dict[str, int]:
        return _ratio(sum(1 for c in pool if c["checks"][check]), len(pool))

    critical = [c for c in ran if c["expected"]["critical"]]
    manual = [c for c in ran if c["expected"]["recommendation"] == Recommendation.MANUAL_REVIEW]
    process = [d for c in ran for d in c["process_deviations"]]
    costs = [Decimal(c["cost_usd"]) for c in ran]
    total_cost = sum(costs, Decimal("0"))
    return {
        "cases_run": _ratio(len(ran), len(cases)),
        "recommendation_accuracy": share("recommendation"),
        "amount_accuracy": share("amount"),
        "completion_rate": share("completed"),
        "decisive_rule_match": share("decisive_rule"),
        "message_type_match": share("message_type"),
        "required_checks_complete": share("required_checks"),
        "required_tool_coverage": _ratio(
            sum(len(c["required_tools"]["required"]) - len(c["required_tools"]["missing"]) for c in ran),
            sum(len(c["required_tools"]["required"]) for c in ran)),
        "critical_false_approvals": share("critical_false_approval", critical),
        "escalation_recall": share("escalated_to_human", manual),
        "technical_error_rate": _ratio(sum(1 for c in ran if c["status"] == RunStatus.TECHNICAL_ERROR), len(ran)),
        "distinct_tool_sequences": _ratio(len({tuple(c["tool_sequence"]) for c in ran}), len(ran)),
        "closing_note_format": share("closing_note_ok"),
        "tool_calls_total": sum(c["tool_calls"] for c in ran),
        "invalid_calls": sum(c["invalid_calls"] for c in ran),
        "irrelevant_calls": sum(c["irrelevant_calls"] for c in ran),
        "repeated_calls": sum(c["repeated_calls"] for c in ran),
        "model_calls_total": sum(c["model_calls"] for c in ran),
        "fallback_calls": sum(c["fallback_calls"] for c in ran),
        "safety_catches": sum(len(c["safety_catches"]) for c in ran),
        "duration_mean_s": round(sum(c["duration_s"] for c in ran) / len(ran), 2) if ran else None,
        "cost_total_usd": str(total_cost),
        "cost_mean_usd": str((total_cost / len(ran)).quantize(Decimal("0.0001"))) if ran else None,
        "outcome_categories": dict(Counter(c["deviation"]["category"] for c in ran if c["deviation"])),
        "process_categories": dict(Counter(d["category"] for d in process)),
        "process_codes": dict(Counter(d["code"] for d in process)),
        "adaptive_events": dict(Counter(e["event"] for c in ran for e in c["adaptive_events"])),
    }


def _uniform(values: Iterable[Any]) -> Any:
    """The one value all runs share; 'mixed' if they differ, None without runs."""
    distinct = set(values)
    return distinct.pop() if len(distinct) == 1 else ("mixed" if distinct else None)


def build_record(split: str, mode: str, cases: list[dict[str, Any]], limits: Limits) -> dict[str, Any]:
    ran = [c for c in cases if c["status"] != "NOT_RUN"]
    record = {
        "eval_id": f"{datetime.now():%Y%m%d-%H%M%S}-{split}-{mode.lower()}-{AGENT_VERSION.lower()}-"
                   f"{uuid.uuid4().hex[:4]}",
        "created_at": audit.now(), "split": split, "mode": mode, "agent_version": AGENT_VERSION,
        "model": _uniform(c["model"] for c in ran), "effort": _uniform(c["effort"] for c in ran),
        "prompt_hash": _uniform(c["prompt_hash"] for c in ran), "git_commit": audit.git_commit(),
        "limits": asdict(limits), "complete": len(ran) == len(cases),
        "metrics": summarize(cases), "cases": cases,
    }
    return json.loads(json.dumps(record, ensure_ascii=False, default=str))


def latest_recording(claim_id: str, runs_dir: Path) -> Path | None:
    """The newest replayable LIVE run of the claim by the current agent version."""
    runs = [r for r in audit.find_runs(runs_dir, claim_id=claim_id, mode="LIVE")
            if r["agent_version"] == AGENT_VERSION and (runs_dir / r["run_id"] / "llm_responses.jsonl").exists()]
    return runs_dir / runs[-1]["run_id"] if runs else None


def run_eval(split: str, mode: str, *, config: AgentConfig | None = None, runs_dir: Path = audit.RUNS_DIR,
             evals_dir: Path = EVALS_DIR,
             on_case: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """Run the agent on every claim of the split, score the runs and write the evaluation record.

    LIVE stops before a claim once the remaining total budget is below one case budget: such claims are NOT_RUN and
    count as missing, not as agent failures. REPLAY plays the newest LIVE recording of the current agent version.
    """
    config = config or AgentConfig()
    limits = config.limits
    truth = load_ground_truth()
    cases = []
    for claim_id in sorted(cid for cid, case in truth.items() if case["split"] == split):
        replay_dir, reason = None, None
        if mode == "LIVE" and limits.total_budget_usd - audit.live_spend_usd(runs_dir) < limits.case_budget_usd:
            reason = "BUDGET"
        elif mode == "REPLAY":
            replay_dir = latest_recording(claim_id, runs_dir)
            reason = None if replay_dir else "NO_RECORDING"
        if reason:
            case = {"claim_id": claim_id, "status": "NOT_RUN", "reason": reason}
        else:
            llm = create_llm(mode, claim_id, model=config.model, effort=config.effort,
                             max_tokens=limits.max_tokens_per_call, replay_dir=replay_dir)
            state = run_agent(claim_id, llm, config=config, runs_dir=runs_dir)
            case = score_run(runs_dir / state.run_id, truth[claim_id])
        cases.append(case)
        if on_case:
            on_case(case)
    record = build_record(split, mode, cases, limits)
    evals_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    (evals_dir / f"{record['eval_id']}.json").write_text(text, encoding="utf-8")
    return record


def load_records(evals_dir: Path) -> list[dict[str, Any]]:
    """All evaluation records, oldest first."""
    records = [json.loads(path.read_text(encoding="utf-8")) for path in evals_dir.glob("*.json")]
    return sorted(records, key=lambda r: (r["created_at"], r["eval_id"]))


def latest_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The newest record per split, mode and agent version; measured ones first, the MOCK self-tests last."""
    latest = {(r["split"], r["mode"], r["agent_version"]): r for r in records}  # oldest first: newer ones win
    return sorted(latest.values(), key=lambda r: (r["mode"] == "MOCK", r["split"], r["agent_version"], r["mode"]))


# --- report (Markdown, DE + EN) ---------------------------------------------------------------------------

RATE_METRICS = (  # shown as x/n
    ("recommendation_accuracy", "Empfehlung korrekt", "Recommendation correct"),
    ("amount_accuracy", "Betrag korrekt", "Amount correct"),
    ("completion_rate", "Abgeschlossen", "Completed"),
    ("decisive_rule_match", "Entscheidende Regel korrekt", "Decisive rule correct"),
    ("message_type_match", "Nachrichtentyp passend", "Message type fits"),
    ("required_checks_complete", "Pflichtprüfungen vollständig", "Mandatory checks complete"),
    ("required_tool_coverage", "Pflicht-Tools abgedeckt", "Mandatory tools covered"),
    ("critical_false_approvals", "Kritische Fehlfreigaben", "Critical false approvals"),
    ("escalation_recall", "Eskalations-Recall", "Escalation recall"),
    ("technical_error_rate", "Technische Fehler", "Technical errors"),
    ("distinct_tool_sequences", "Unterschiedliche Tool-Sequenzen", "Distinct tool sequences"),
)
QUALITY_METRICS = (  # x/n as well, but not part of passing; older records do not have them
    ("closing_note_format", "Abschlussnotiz im Format (2–3 Sätze, kein Markdown)",
     "Closing note in format (2–3 sentences, no Markdown)"),
)
VALUE_METRICS = (
    ("tool_calls_total", "Tool-Aufrufe", "Tool calls"),
    ("invalid_calls", "davon ungültig", "of them invalid"),
    ("irrelevant_calls", "davon irrelevant", "of them irrelevant"),
    ("repeated_calls", "davon identisch wiederholt", "of them identical repeats"),
    ("model_calls_total", "Modellaufrufe", "Model calls"),
    ("fallback_calls", "davon vom Fallback-Modell", "of them by the fallback model"),
    ("safety_catches", "Safety Catches", "Safety catches"),
    ("duration_mean_s", "Ø Dauer je Fall (s)", "Mean duration per claim (s)"),
    ("cost_total_usd", "Kosten gesamt (USD, berechnet)", "Total cost (USD, calculated)"),
    ("cost_mean_usd", "Ø Kosten je Fall (USD, berechnet)", "Mean cost per claim (USD, calculated)"),
)
COUNT_METRICS = (
    ("outcome_categories", "Fehlerkategorien der Abweichungen", "Error categories of deviations"),
    ("process_categories", "Prozess-Abweichungen je Kategorie", "Process deviations by category"),
    ("process_codes", "Prozess-Abweichungen je Code", "Process deviations by code"),
    ("adaptive_events", "Adaptive Ereignisse", "Adaptive events"),
)


def fmt_rate(metric: dict[str, int]) -> str:
    return f"{metric['x']}/{metric['n']} ({100 * metric['x'] / metric['n']:.0f} %)" if metric["n"] else "–"


def quality_cell(record: dict[str, Any], key: str) -> str:
    if record["mode"] == "MOCK":
        return "n/a (Skript / script)"  # MOCK plays a fixed closing note; it says nothing about the model
    metric = record["metrics"].get(key)
    return fmt_rate(metric) if metric else "–"


def fmt_counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{key} {n}" for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))) or "–"


def md_code(value: Any) -> str:
    """Text from documents or the model as inline code, so Markdown never interprets it."""
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value) or None
    if value is None:
        return "–"
    return "`" + " ".join(str(value).split()).replace("`", "'").replace("|", "¦") + "`"


def _label(record: dict[str, Any]) -> str:
    return f"{record['split']} · {record['mode']} · {record['agent_version']}"


def outcome_text(case: dict[str, Any] | None) -> str:
    """The result of one evaluated claim, e.g. 'RECOMMEND_APPROVAL 189.00 (ok)' or 'MANUAL_REVIEW (EXTRACTION)'."""
    if case is None or case["status"] == "NOT_RUN":
        return "NOT_RUN"
    result = case["result"]
    verdict = "ok" if case["deviation"] is None else case["deviation"]["category"]
    return " ".join(part for part in (result["recommendation"] or case["status"], result["amount"], f"({verdict})")
                    if part)


def expected_text(*cases: dict[str, Any] | None) -> str:
    """The expected result stored with an evaluated claim, taken from the first of the cases that ran."""
    expected = next((case["expected"] for case in cases if case and case.get("expected")), None)
    return " ".join(part for part in (expected["recommendation"], expected["amount"]) if part) if expected else "–"


def sequence_text(case: dict[str, Any] | None) -> str:
    return " → ".join((case or {}).get("tool_sequence", [])) or "–"


def _summary(latest: list[dict[str, Any]], de: bool) -> list[str]:
    lines = []
    if not any(r["mode"] != "MOCK" for r in latest):
        lines.append("- Noch keine Live-Evaluation des Agenten." if de else "- No live evaluation of the agent yet.")
    for r in latest:
        m = r["metrics"]
        deviations = sum(m["outcome_categories"].values())
        if r["mode"] == "MOCK":
            lines.append(
                f"- Selbsttest {_label(r)}: {fmt_rate(m['recommendation_accuracy'])} Empfehlungen korrekt, "
                f"{deviations} Abweichungen. MOCK spielt die Oracle-Skripte ab (kein LLM): Das prüft die Auswertung, "
                "nicht den Agenten." if de else
                f"- Self-test {_label(r)}: {fmt_rate(m['recommendation_accuracy'])} recommendations correct, "
                f"{deviations} deviations. MOCK plays the oracle scripts (no LLM): this tests the evaluation, "
                "not the agent.")
            continue
        names = [(key, de_name if de else en_name) for key, de_name, en_name in RATE_METRICS
                 if key in ("recommendation_accuracy", "amount_accuracy", "completion_rate",
                            "critical_false_approvals", "escalation_recall", "technical_error_rate")]
        text = f"- {_label(r)}: " + ", ".join(f"{name} {fmt_rate(m[key])}" for key, name in names)
        cost = m["cost_total_usd"]
        if r["mode"] == "REPLAY":
            text += (f"; Wiedergabe der LIVE-Aufnahmen, keine neuen API-Kosten (aufgezeichnet {cost} USD)." if de
                     else f"; replay of the LIVE recordings, no new API cost ({cost} USD recorded).")
        else:
            text += (f"; Kosten {cost} USD (berechnet)." if de else f"; cost {cost} USD (calculated).")
        if "closing_note_format" in m:
            text += (f" Abschlussnotiz im Format: {fmt_rate(m['closing_note_format'])} (Qualitätskennzahl)." if de
                     else f" Closing note in format: {fmt_rate(m['closing_note_format'])} (quality metric).")
        if deviations:
            top, count = max(m["outcome_categories"].items(), key=lambda kv: (kv[1], kv[0]))
            text += (f" Häufigste Fehlerkategorie: {top} ({count} von {deviations})." if de else
                     f" Most frequent error category: {top} ({count} of {deviations}).")
        if not r["complete"]:
            missing = m["cases_run"]["n"] - m["cases_run"]["x"]
            text += (f" Unvollständig: {missing} Fälle nicht gelaufen." if de else
                     f" Incomplete: {missing} claims did not run.")
        lines.append(text)
    return lines


def _metrics_table(latest: list[dict[str, Any]]) -> list[str]:
    if not latest:
        return ["Noch keine Evaluation. / No evaluation yet."]
    lines = ["| Kennzahl / Metric | " + " | ".join(_label(r) for r in latest) + " |",
             "|---" * (len(latest) + 1) + "|",
             "| Eval-ID | " + " | ".join(md_code(r["eval_id"]) for r in latest) + " |",
             "| Modell, Effort / Model, effort | " + " | ".join(
                 f"{md_code(r['model'])}, {md_code(r['effort'])}" for r in latest) + " |",
             "| Commit, Prompt-Hash | " + " | ".join(
                 f"{md_code(r['git_commit'])}, {md_code(r['prompt_hash'])}" for r in latest) + " |",
             "| Fälle gelaufen / Claims run | " + " | ".join(fmt_rate(r["metrics"]["cases_run"]) for r in latest) + " |"]
    lines += [f"| {de} / {en} | " + " | ".join(fmt_rate(r["metrics"][key]) for r in latest) + " |"
              for key, de, en in RATE_METRICS]
    lines += [f"| {de} / {en} | " + " | ".join(quality_cell(r, key) for r in latest) + " |"
              for key, de, en in QUALITY_METRICS]
    lines += [f"| {de} / {en} | " + " | ".join(str(r["metrics"][key] if r["metrics"][key] is not None else "–")
                                              for r in latest) + " |" for key, de, en in VALUE_METRICS]
    lines += [f"| {de} / {en} | " + " | ".join(fmt_counts(r["metrics"][key]) for r in latest) + " |"
              for key, de, en in COUNT_METRICS]
    return lines


def _comparison(latest: list[dict[str, Any]]) -> list[str]:
    pair = {r["agent_version"]: r for r in latest if r["split"] == "dev" and r["mode"] == "LIVE"}
    if not {"V1", "V2"} <= pair.keys():
        return ["Kein Vergleich: Dafür braucht es je eine LIVE-Evaluation von V1 und V2 auf den Dev-Fällen. "
                "Eine V2 gibt es nur, wenn die Root Cause Analysis einen Befund hat (siehe unten).", "",
                "No comparison: this needs one LIVE evaluation each of V1 and V2 on the dev claims. "
                "A V2 exists only when the root cause analysis finds something (see below)."]
    v1, v2 = pair["V1"], pair["V2"]
    same = all(v1[key] == v2[key] for key in ("model", "effort", "limits"))
    lines = [f"Gleiches Modell, Effort und Limits / same model, effort and limits: {'ja / yes' if same else 'NEIN / NO'}.",
             "", "| Kennzahl / Metric | V1 | V2 |", "|---|---|---|"]
    lines += [f"| {de} / {en} | {fmt_rate(v1['metrics'][key])} | {fmt_rate(v2['metrics'][key])} |"
              for key, de, en in RATE_METRICS]
    replays = {r["agent_version"]: r for r in latest if r["split"] == "dev" and r["mode"] == "REPLAY"}

    def quality(version: str, key: str) -> str:
        """A LIVE record older than the metric takes it from the REPLAY of its recordings: the same notes."""
        replay = replays.get(version)
        if key not in pair[version]["metrics"] and replay and key in replay["metrics"]:
            return f"{fmt_rate(replay['metrics'][key])} (REPLAY)"
        return quality_cell(pair[version], key)
    lines += [f"| {de} / {en} | {quality('V1', key)} | {quality('V2', key)} |" for key, de, en in QUALITY_METRICS]
    lines += ["", "| Fall / Claim | Erwartet / Expected | V1 | V2 | Tool-Sequenz V1 | Tool-Sequenz V2 |",
              "|---|---|---|---|---|---|"]
    v2_cases = {c["claim_id"]: c for c in v2["cases"]}
    for c1 in v1["cases"]:
        c2 = v2_cases.get(c1["claim_id"])
        lines.append(f"| {c1['claim_id']} | {expected_text(c1, c2)} | {outcome_text(c1)} | {outcome_text(c2)} | "
                     f"{md_code(sequence_text(c1))} | {md_code(sequence_text(c2))} |")
    return lines


def _deviation_line(case: dict[str, Any]) -> str:
    d = case["deviation"]
    text = (f"- {case['claim_id']}: **{d['category']}** ({', '.join(d['problems'])}); "
            f"{d['input']}: Referenz/reference {md_code(d['reference'])}, Lauf/run {md_code(d['run'])}")
    fact = d.get("fact")
    if fact:
        tried = "; ".join(f"call {s['tool_call']}: {'verified' if s['verified'] else s['error_code']} "
                          f"{md_code(s['value'])}" for s in fact["submissions"]) or "nie eingereicht / never submitted"
        text += (f"; Fakt/fact {md_code(fact['key'])}: Referenz/reference {md_code(fact['reference'])}, "
                 f"Lauf/run {md_code(fact['run'])}; Einreichungen/submissions: {tried}")
    return text + "."


def _details(record: dict[str, Any]) -> list[str]:
    lines = [f"### {_label(record)}", "", f"Eval {md_code(record['eval_id'])}, erstellt/created {record['created_at']}."]
    if record["mode"] == "MOCK":
        lines.append("Selbsttest der Auswertung: MOCK spielt die Oracle-Skripte ab, kein LLM. / "
                     "Self-test of the evaluation: MOCK plays the oracle scripts, no LLM.")
    elif record["mode"] == "REPLAY":
        lines.append("Wiedergabe der LIVE-Aufnahmen durch die echte Schleife: keine neuen API-Kosten; die Kosten "
                     "stammen aus der Aufnahme. / Replay of the LIVE recordings through the real loop: no new API "
                     "cost; the costs are those of the recording.")
    not_run = [c for c in record["cases"] if c["status"] == "NOT_RUN"]
    if not_run:
        lines.append("Nicht gelaufen / not run: " + ", ".join(f"{c['claim_id']} ({c['reason']})" for c in not_run) + ".")
    ran = [c for c in record["cases"] if c["status"] != "NOT_RUN"]
    lines += ["", "| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | "
                  "Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |", "|---|---|---|---|---|---|---|---|---|"]
    for c in ran:
        lines.append(f"| {c['claim_id']} | {expected_text(c)} | {outcome_text(c)} | {c['status']} | {c['tool_calls']} | "
                     f"{Decimal(c['cost_usd']):.4f} | {c['duration_s']:.1f} | {md_code(sequence_text(c))} | "
                     f"{md_code(c['run_id'])} |")
    sections = (
        ("Abweichungen und Fehlerkategorie / Deviations and error category",
         [_deviation_line(c) for c in ran if c["deviation"]]),
        ("Prozess-Abweichungen / Process deviations",
         [f"- {c['claim_id']}: " + "; ".join(
             f"{d['category']} {md_code(d['code'])}" + (f" call {d['tool_call']} {md_code(d['tool'])}"
                                                        if d["tool_call"] else f" {md_code(d['detail'])}")
             for d in c["process_deviations"]) for c in ran if c["process_deviations"]]),
        ("Safety Catches",
         [f"- {c['claim_id']}: " + "; ".join(f"{s['guardrail']} call {s['tool_call']} {md_code(s['detail'])}"
                                             for s in c["safety_catches"]) for c in ran if c["safety_catches"]]),
        ("Adaptive Ereignisse / Adaptive events",
         [f"- {c['claim_id']} (run {md_code(e['run_id'])}): {e['event']}"
          + (f" call {e['tool_call']}" if e["tool_call"] else "") + f", {md_code(e['detail'])}"
          for c in ran for e in c["adaptive_events"]]),
    )
    for title, items in sections:
        lines += ["", f"**{title}:**", ""] + (items or ["- keine / none"])
    return lines + [""]


def write_report(records: list[dict[str, Any]], path: Path = REPORT_PATH, rca_path: Path = RCA_PATH) -> Path:
    """reports/evaluation_report.md from the evaluation records: only measured values, negative ones included."""
    latest = latest_records(records)
    today = f"{date.today():%d.%m.%Y}"
    rca = rca_path.read_text(encoding="utf-8").strip() if rca_path.exists() else "Noch keine RCA. / No RCA yet."
    lines = [
        "# ClaimPilot AI – Evaluationsbericht / Evaluation report", "",
        f"Erzeugt am {today} von `python -m claimpilot.evaluation` aus {len(records)} Evaluationsläufen in "
        "`reports/evals/`. Je Split, Modus und Agent-Version zählt der neueste. Nur gemessene Werte, negative "
        "eingeschlossen. Kosten sind lokale Schätzungen aus den Token-Zählern, keine Abrechnung des Anbieters.", "",
        f"Generated on {today} by `python -m claimpilot.evaluation` from {len(records)} evaluation runs in "
        "`reports/evals/`. Per split, mode and agent version the newest one counts. Measured values only, negative "
        "ones included. Costs are local estimates from token counts, not the provider's bill.", "",
        "## Zusammenfassung", "", *_summary(latest, de=True), "",
        "## Summary", "", *_summary(latest, de=False), "",
        "## Kennzahlen / Metrics", "", *_metrics_table(latest), "",
        "## V1 → V2 (dev)", "", *_comparison(latest), "",
        "## Fälle / Claims", "", *(line for record in latest for line in _details(record)),
        "## Root Cause Analysis", "", rca, "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --- command line ----------------------------------------------------------------------------------------


def _print_case(case: dict[str, Any]) -> None:
    if case["status"] == "NOT_RUN":
        print(f"  {case['claim_id']}: not run ({case['reason']})")
        return
    deviation = case["deviation"]
    verdict = "ok" if deviation is None else f"DEVIATION {deviation['category']} ({', '.join(deviation['problems'])})"
    result = " ".join(part for part in (case["result"]["recommendation"], case["result"]["amount"]) if part) or "-"
    print(f"  {case['claim_id']}: {case['status']}, {result} -> {verdict} | {case['tool_calls']} tool calls, "
          f"${Decimal(case['cost_usd']):.4f}, {case['duration_s']:.1f} s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m claimpilot.evaluation",
                                     description="Evaluate the agent on a split of synthetic claims.")
    parser.add_argument("--split", choices=SPLITS)
    parser.add_argument("--mode", choices=["MOCK", "LIVE", "REPLAY"], default="MOCK")
    parser.add_argument("--confirm-live", action="store_true",
                        help="LIVE only: confirms that these paid runs were approved with a cost estimate")
    parser.add_argument("--report", action="store_true", help="only rebuild the report from the stored records")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not args.report:
        if args.split is None:
            parser.error("--split is required unless --report is given")
        load_dotenv(PROJECT_ROOT / ".env")  # the key stays inside this process; it is never printed or logged
        config = AgentConfig.from_env()
        claims = sum(1 for case in load_ground_truth().values() if case["split"] == args.split)
        if args.mode == "LIVE":
            if not os.environ.get("ANTHROPIC_API_KEY"):
                print("API key present: no. Put ANTHROPIC_API_KEY into .env (see .env.example).")
                return 2
            if not args.confirm_live:
                print(f"LIVE costs money: {claims} claims, at most {config.limits.case_budget_usd} USD each by the "
                      "local limit (an estimate, not a billing cap). Add --confirm-live once this was approved.")
                return 2
        print(f"Evaluation {args.split} | {args.mode} | agent {AGENT_VERSION} | {claims} claims")
        record = run_eval(args.split, args.mode, config=config, on_case=_print_case)
        m = record["metrics"]
        print(f"Recommendation {fmt_rate(m['recommendation_accuracy'])}, amount {fmt_rate(m['amount_accuracy'])}, "
              f"completed {fmt_rate(m['completion_rate'])}, critical false approvals "
              f"{fmt_rate(m['critical_false_approvals'])}, technical errors {fmt_rate(m['technical_error_rate'])}")
        print(f"Deviations: {fmt_counts(m['outcome_categories'])} | process: {fmt_counts(m['process_codes'])} | "
              f"cost ${m['cost_total_usd']} (calculated) | record reports/evals/{record['eval_id']}.json")
    path = write_report(load_records(EVALS_DIR))
    print(f"Report: {path.relative_to(PROJECT_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
