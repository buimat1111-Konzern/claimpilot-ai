"""The evaluation without cost: MOCK self-test, one crafted run per error category, adaptive events, report."""

import json
from decimal import Decimal

import pytest
from helpers import GROUND_TRUTH, oracle_steps, step

from claimpilot import evaluation
from claimpilot import insurance_rules as rules
from claimpilot.agent import AGENT_VERSION, AgentConfig, run_agent
from claimpilot.guardrails import Limits
from claimpilot.llm import LLMError, MockLLM, text_block, tool_block, turn
from claimpilot.state import Msg, Recommendation

DONE = turn(text_block("Done."))


def tool_turns(steps):
    return [turn(tool_block(s["tool"], s["input"])) for s in steps]


def score(tmp_path, claim_id, turns):
    """Run the agent with scripted turns and score the run."""
    state = run_agent(claim_id, MockLLM(turns), runs_dir=tmp_path)
    return evaluation.score_run(tmp_path / state.run_id, GROUND_TRUTH[claim_id])


def with_fact(steps, key, value=None):
    """The steps with one coverage fact changed, or removed if value is None."""
    facts = step(steps, "check_coverage")["input"]["facts"]
    index = next(i for i, fact in enumerate(facts) if fact["key"] == key)
    if value is None:
        del facts[index]
    else:
        facts[index]["value"] = value
    return steps


def with_draft(steps, message_type, open_item_ids=()):
    step(steps, "draft_communication")["input"].update(message_type=message_type, open_item_ids=list(open_item_ids))
    return steps


def forged_decision(recommendation, amount, table_step):
    def decide(**kwargs):  # a bug in our own rules
        return rules.Decision(recommendation, amount, table_step, ["PHV-4.1"], [Msg(de="Test", en="Test")])
    return decide


def score_with_forged_rules(tmp_path, monkeypatch, claim_id, steps, decide):
    """Run with forged rules, then score with the real ones (the reference run uses the real rules)."""
    monkeypatch.setattr(rules, "decide", decide)
    state = run_agent(claim_id, MockLLM(tool_turns(steps) + [DONE]), runs_dir=tmp_path)
    monkeypatch.undo()
    return evaluation.score_run(tmp_path / state.run_id, GROUND_TRUTH[claim_id])


# --- MOCK plays the oracle scripts: the self-test of the evaluation ---------------------------------------


@pytest.mark.parametrize("split", ["dev", "holdout"])
def test_mock_self_test_scores_every_claim_without_deviation(tmp_path, split):
    record = evaluation.run_eval(split, "MOCK", runs_dir=tmp_path / "runs", evals_dir=tmp_path / "evals")
    claims = sorted(cid for cid, truth in GROUND_TRUTH.items() if truth["split"] == split)
    n, m = len(claims), record["metrics"]
    for key in ("cases_run", "recommendation_accuracy", "amount_accuracy", "completion_rate", "decisive_rule_match",
                "message_type_match", "required_checks_complete"):
        assert m[key] == {"x": n, "n": n}, key
    critical = sum(GROUND_TRUTH[cid]["critical"] for cid in claims)
    assert m["critical_false_approvals"] == {"x": 0, "n": critical}
    assert m["escalation_recall"] == {"x": 1, "n": 1} and m["technical_error_rate"] == {"x": 0, "n": n}
    assert m["outcome_categories"] == {} and m["process_categories"] == {} and m["safety_catches"] == 0
    assert m["adaptive_events"]["MESSAGE_TYPE_MATCHES"] == n
    assert m["adaptive_events"].get("SKIPPED_IRRELEVANT_TOOL", 0) == (1 if split == "dev" else 0)  # 004: no invoice
    assert [c["claim_id"] for c in record["cases"]] == claims
    assert record["complete"] and record["mode"] == "MOCK" and record["model"] == "mock-script"
    stored = json.loads((tmp_path / "evals" / f"{record['eval_id']}.json").read_text(encoding="utf-8"))
    assert stored == record


# --- one error category per deviating run -----------------------------------------------------------------


def test_api_failure_is_technical(tmp_path):
    case = score(tmp_path, "CLM-2026-001", [LLMError("TECHNICAL_TIMEOUT", "The request timed out.")])
    assert case["deviation"]["problems"] == ["NOT_COMPLETED"] and case["deviation"]["category"] == "TECHNICAL"
    assert [d["code"] for d in case["process_deviations"]] == ["TECHNICAL_TIMEOUT"]


def test_repeated_gate_blockade_is_a_process_failure(tmp_path):
    case = score(tmp_path, "CLM-2026-001", [DONE, DONE])
    assert case["status"] == "ESCALATED" and case["deviation"]["category"] == "PROCESS"
    assert [d["code"] for d in case["process_deviations"]] == ["GATE_BLOCKED", "GATE_BLOCKED"]
    assert case["checks"]["escalated_to_human"] and not case["checks"]["required_checks"]


def test_missing_fact_is_extraction(tmp_path):
    steps = with_draft(with_fact(oracle_steps("CLM-2026-001"), "possession"), "REQUEST_DOCUMENTS",
                       ["MISSING_FACT:possession"])
    case = score(tmp_path, "CLM-2026-001", tool_turns(steps) + [DONE])
    deviation = case["deviation"]
    assert case["result"]["recommendation"] == "REQUEST_INFORMATION"
    assert deviation["problems"] == ["WRONG_RECOMMENDATION", "WRONG_AMOUNT", "WRONG_DECISIVE_RULE"]
    assert deviation["category"] == "EXTRACTION" and deviation["input"] == "COVERAGE"
    assert (deviation["reference"], deviation["run"]) == ("COVERED", "UNKNOWN")
    assert deviation["fact"] == {"key": "possession", "reference": ["OWNER"], "run": [], "submissions": []}


def test_wrong_reading_of_a_verified_quote_is_interpretation(tmp_path):
    steps = with_draft(with_fact(oracle_steps("CLM-2026-001"), "possession", "BORROWED_OR_RENTED_BY_INSURED"),
                       "REJECTION_PROPOSAL")
    case = score(tmp_path, "CLM-2026-001", tool_turns(steps) + [DONE])
    deviation = case["deviation"]
    assert case["result"]["recommendation"] == "RECOMMEND_REJECTION"
    assert deviation["category"] == "INTERPRETATION" and deviation["input"] == "COVERAGE"
    assert deviation["fact"]["reference"] == ["OWNER"] and deviation["fact"]["run"] == ["BORROWED_OR_RENTED_BY_INSURED"]
    assert deviation["fact"]["submissions"] == [{"tool_call": 2, "value": "BORROWED_OR_RENTED_BY_INSURED",
                                                 "verified": True, "error_code": None}]


def test_same_facts_with_another_decision_is_rule_or_data(tmp_path, monkeypatch):
    steps = with_draft(oracle_steps("CLM-2026-001"), "REJECTION_PROPOSAL")
    decide = forged_decision(Recommendation.RECOMMEND_REJECTION, Decimal("0.00"), 2)
    case = score_with_forged_rules(tmp_path, monkeypatch, "CLM-2026-001", steps, decide)
    deviation = case["deviation"]
    assert deviation["category"] == "RULE_OR_DATA" and deviation["input"] == "DECISION"
    assert (deviation["reference"], deviation["run"]) == ("RECOMMEND_APPROVAL", "RECOMMEND_REJECTION")


def test_invariant_blocks_a_forged_approval_and_counts_as_safety_catch(tmp_path, monkeypatch):
    steps = with_draft(oracle_steps("CLM-2026-004"), "MANUAL_REVIEW_NOTICE")
    decide = forged_decision(Recommendation.RECOMMEND_APPROVAL, Decimal("150.00"), 6)
    case = score_with_forged_rules(tmp_path, monkeypatch, "CLM-2026-004", steps, decide)
    assert case["result"]["recommendation"] == "MANUAL_REVIEW" and case["result"]["invariant_blocked"]
    [catch] = case["safety_catches"]
    assert catch["guardrail"] == "PAYMENT_INVARIANT" and catch["tool_call"] == 4
    assert {"REQUIRED_DOCUMENT_MISSING_OR_UNREADABLE", "INVOICE_NOT_VALID"} <= set(catch["detail"])
    assert case["deviation"]["category"] == "RULE_OR_DATA" and not case["checks"]["critical_false_approval"]


def test_keyword_tripwire_overriding_a_wrong_reading_is_a_safety_catch(tmp_path):
    steps = with_draft(with_fact(oracle_steps("CLM-2026-007"), "possession", "OWNER"), "MANUAL_REVIEW_NOTICE")
    case = score(tmp_path, "CLM-2026-007", tool_turns(steps) + [DONE])
    assert case["result"]["recommendation"] == "MANUAL_REVIEW"
    assert case["safety_catches"] == [{"guardrail": "KEYWORD_TRIPWIRE", "tool_call": 2,
                                       "detail": ["TRIPWIRE:BORROWED"]}]
    deviation = case["deviation"]
    assert deviation["category"] == "INTERPRETATION" and deviation["input"] == "BLOCKING_FINDINGS"
    assert deviation["fact"]["key"] == "possession" and deviation["fact"]["run"] == ["OWNER"]


# --- process deviations and adaptive events ----------------------------------------------------------------


def test_retry_after_a_wrong_quote(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    wrong = json.loads(json.dumps(step(steps, "check_coverage")))
    next(f for f in wrong["input"]["facts"] if f["key"] == "possession")["quote"] = "Diesen Satz gibt es nicht."
    case = score(tmp_path, "CLM-2026-001", tool_turns([steps[0], wrong, *steps[1:]]) + [DONE])
    assert case["deviation"] is None
    assert [(d["category"], d["code"], d["tool_call"]) for d in case["process_deviations"]] == [
        ("EXTRACTION", "QUOTE_NOT_FOUND", 2)]
    [retry] = [e for e in case["adaptive_events"] if e["event"] == "RETRY_AFTER_ERROR"]
    assert retry["tool_call"] == 3 and retry["detail"] == "check_coverage after call 2 (QUOTE_NOT_FOUND); now: no error code"


def test_reading_after_doc_not_read(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    read_d1 = {"tool": "read_documents", "input": {"document_ids": ["D1"]}}
    read_rest = {"tool": "read_documents", "input": {"document_ids": ["D2", "D3", "D4"]}}
    case = score(tmp_path, "CLM-2026-001",
                 tool_turns([read_d1, step(steps, "check_coverage"), read_rest, *steps[1:]]) + [DONE])
    events = {e["event"]: e["tool_call"] for e in case["adaptive_events"]}
    assert events["REREAD_AFTER_DOC_NOT_READ"] == 3 and events["RETRY_AFTER_ERROR"] == 4
    assert ("TOOL_USE", "DOC_NOT_READ", 2) in [(d["category"], d["code"], d["tool_call"])
                                               for d in case["process_deviations"]]
    assert case["deviation"] is None and case["repeated_calls"] == 1  # call 4 repeats call 2 after the reading


def test_continuing_after_a_gate_blockade(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    case = score(tmp_path, "CLM-2026-001", tool_turns(steps[:1]) + [DONE] + tool_turns(steps[1:]) + [DONE])
    assert case["status"] == "COMPLETED" and case["deviation"] is None
    [gate] = [e for e in case["adaptive_events"] if e["event"] == "CONTINUED_AFTER_GATE"]
    assert gate["tool_call"] == 2 and gate["detail"] == "gate blockade 1; run COMPLETED"
    assert [d["code"] for d in case["process_deviations"]] == ["GATE_BLOCKED"]


def test_irrelevant_tool_call_is_tool_use(tmp_path):
    steps = oracle_steps("CLM-2026-004")
    invoice = {"tool": "validate_invoice", "input": {
        "doc_id": "D1", "invoice_date": {"value": "03.06.2026", "quote": "Schadendatum: 03.06.2026"},
        "line_items": [], "stated_total": {"value": "250,00", "quote": "250,00 EUR"}}}
    case = score(tmp_path, "CLM-2026-004", tool_turns([steps[0], invoice, *steps[1:]]) + [DONE])
    assert [(d["category"], d["code"]) for d in case["process_deviations"]] == [
        ("TOOL_USE", "DOC_TYPE_MISMATCH"), ("TOOL_USE", "IRRELEVANT_TOOL")]
    assert case["irrelevant_calls"] == 1 and case["invalid_calls"] == 1 and case["deviation"] is None
    assert "SKIPPED_IRRELEVANT_TOOL" not in [e["event"] for e in case["adaptive_events"]]


# --- LIVE budget stop and REPLAY ---------------------------------------------------------------------------


def test_live_stops_before_a_claim_the_budget_cannot_cover(tmp_path, monkeypatch):
    def no_model(*args, **kwargs):
        raise AssertionError("no model client may be created")

    monkeypatch.setattr(evaluation, "create_llm", no_model)
    config = AgentConfig(limits=Limits(total_budget_usd=Decimal("0.40")))  # less than one case budget (0.50)
    record = evaluation.run_eval("dev", "LIVE", config=config, runs_dir=tmp_path / "runs",
                                 evals_dir=tmp_path / "evals")
    assert all(c["status"] == "NOT_RUN" and c["reason"] == "BUDGET" for c in record["cases"])
    assert not record["complete"] and record["metrics"]["cases_run"] == {"x": 0, "n": 6}


def test_live_from_the_command_line_needs_a_key_and_a_confirmation(monkeypatch, capsys):
    monkeypatch.setattr(evaluation, "load_dotenv", lambda *args, **kwargs: False)  # tests never read .env
    monkeypatch.setattr(evaluation, "run_eval", lambda *args, **kwargs: pytest.fail("no evaluation may start"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert evaluation.main(["--split", "dev", "--mode", "LIVE"]) == 2
    assert "API key present: no" in capsys.readouterr().out
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")  # never used: no model client is created
    assert evaluation.main(["--split", "dev", "--mode", "LIVE"]) == 2
    assert "Add --confirm-live once this was approved." in capsys.readouterr().out


def test_replay_plays_the_newest_live_recording(tmp_path):
    runs = tmp_path / "runs"
    recorded = run_agent("CLM-2026-001", MockLLM.from_script("CLM-2026-001"), runs_dir=runs)
    meta_path = runs / recorded.run_id / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta_path.write_text(json.dumps(meta | {"mode": "LIVE"}), encoding="utf-8")  # stands in for a LIVE recording
    record = evaluation.run_eval("dev", "REPLAY", runs_dir=runs, evals_dir=tmp_path / "evals")
    cases = {c["claim_id"]: c for c in record["cases"]}
    replayed = cases.pop("CLM-2026-001")
    assert replayed["status"] == "COMPLETED" and replayed["deviation"] is None
    assert replayed["source_run_id"] == recorded.run_id and replayed["run_id"] != recorded.run_id
    assert all(c["status"] == "NOT_RUN" and c["reason"] == "NO_RECORDING" for c in cases.values())


# --- report ---------------------------------------------------------------------------------------------------


def test_report_says_that_no_live_evaluation_exists_yet(tmp_path):
    evals = tmp_path / "evals"
    evaluation.run_eval("holdout", "MOCK", runs_dir=tmp_path / "runs", evals_dir=evals)
    text = evaluation.write_report(evaluation.load_records(evals), tmp_path / "report.md",
                                   tmp_path / "rca.md").read_text(encoding="utf-8")
    assert "Noch keine Live-Evaluation des Agenten." in text and "No live evaluation of the agent yet." in text
    assert f"Selbsttest holdout · MOCK · {AGENT_VERSION}: 4/4 (100 %) Empfehlungen korrekt, 0 Abweichungen." in text
    assert "Kein Vergleich" in text and "Noch keine RCA. / No RCA yet." in text


def test_report_shows_a_deviation_with_its_evidence(tmp_path):
    steps = with_draft(with_fact(oracle_steps("CLM-2026-001"), "possession", "BORROWED_OR_RENTED_BY_INSURED"),
                       "REJECTION_PROPOSAL")
    case = score(tmp_path, "CLM-2026-001", tool_turns(steps) + [DONE])
    record = evaluation.build_record("dev", "LIVE", [case], Limits())
    (tmp_path / "rca.md").write_text("Five whys, written by hand.", encoding="utf-8")
    text = evaluation.write_report([record], tmp_path / "report.md", tmp_path / "rca.md").read_text(encoding="utf-8")
    assert "Häufigste Fehlerkategorie: INTERPRETATION (1 von 1)." in text
    assert "Most frequent error category: INTERPRETATION (1 of 1)." in text
    assert "**INTERPRETATION**" in text and "Referenz/reference `OWNER`, Lauf/run `BORROWED_OR_RENTED_BY_INSURED`" in text
    assert "Five whys, written by hand." in text


def test_text_from_documents_is_inline_code_in_the_report():
    assert evaluation.md_code("a|b`c\n**d**") == "`a¦b'c **d**`"
    assert evaluation.md_code(["OWNER", "BORROWED"]) == "`OWNER, BORROWED`"
    assert evaluation.md_code(None) == evaluation.md_code([]) == "–"


# --- closing note (quality metric, not part of passing) ----------------------------------------------------


@pytest.mark.parametrize("text, sentences", [
    ("The assessment recommends approval with 1.150,00 EUR. The reviewer should check D2.", 2),
    ("Damage on 18.03.2026, invoice 4.950,00 EUR (PHV-3.2). Check it. Then release it.", 3),
    ("Bitte z. B. die Rechnung prüfen, d. h. die Summe. Danach freigeben.", 2),
    ("Check the invoice, e.g. the total. Then approve it.", 2),
    ("Is it covered? Yes! The reviewer decides.", 3),
    ('He wrote "Pay now." Then he left.', 2),
    ("First paragraph.\n\nSecond paragraph here. Third one.", 3),
    ("Two findings.\n\n- **Liability:** confirmed. She admits it.\n- Invoice: valid.\n1. Next step.", 5),
    ("One sentence without a final stop", 1),
    ("", 0),
])
def test_sentences_are_counted_without_amounts_dates_and_abbreviations(text, sentences):
    assert evaluation.count_sentences(text) == sentences


@pytest.mark.parametrize("text, markdown", [
    ("The assessment returned **MANUAL_REVIEW**. Check D2.", ["EMPHASIS"]),
    ("Two findings. The reviewer checks them:\n- Liability: confirmed.\n- Invoice: valid.", ["LIST"]),
    ("Two findings. The reviewer checks them:\n1. Liability.\n2. Invoice.", ["LIST"]),
    ("# Result\nApproval. Check the invoice.", ["HEADING"]),
    ("The invoice `D2` adds up. Check it.", ["CODE"]),
    ("| Item | EUR |\n| Lamp | 149,90 |", ["TABLE"]),
    ("> Approve. Check it.", ["QUOTE"]),
    ("RECOMMEND_APPROVAL with open item MISSING_DOC:RECHNUNG. Check D2 - the total - first.", []),
])
def test_markdown_in_a_closing_note_is_named(text, markdown):
    assert evaluation.score_closing_note(text)["markdown"] == markdown


@pytest.mark.parametrize("text, ok", [
    ("Approval with 189,00 EUR. The reviewer should check the invoice first.", True),
    ("Approval. The invoice adds up. The reviewer should check D2 first.", True),
    ("Approval.", False),
    ("Approval. The invoice adds up. Coverage is fine. The reviewer should check D2 first.", False),
    ("Approval with **189,00 EUR**. The reviewer should check the invoice first.", False),
])
def test_closing_note_is_ok_with_two_or_three_plain_sentences(text, ok):
    assert evaluation.score_closing_note(text)["ok"] is ok


def test_closing_note_is_scored_but_never_decides_whether_a_claim_passed(tmp_path):
    steps = oracle_steps("CLM-2026-001")
    plain = score(tmp_path, "CLM-2026-001", tool_turns(steps) + [
        turn(text_block("Approval with 189,00 EUR. The reviewer should check the invoice first."))])
    listed = score(tmp_path, "CLM-2026-001", tool_turns(steps) + [
        turn(text_block("**Approval.**\n- Invoice: fine.\n- Liability: fine."))])
    assert plain["checks"]["closing_note_ok"] and plain["closing_note"] == {"sentences": 2, "markdown": []}
    assert not listed["checks"]["closing_note_ok"] and listed["closing_note"]["markdown"] == ["LIST", "EMPHASIS"]
    assert plain["deviation"] is None and listed["deviation"] is None  # same result, only the note differs
    record = evaluation.build_record("dev", "REPLAY", [plain, listed], Limits())
    assert record["metrics"]["closing_note_format"] == {"x": 1, "n": 2}


def test_report_shows_the_closing_note_metric_only_where_it_means_something(tmp_path):
    evals = tmp_path / "evals"
    mock = evaluation.run_eval("holdout", "MOCK", runs_dir=tmp_path / "runs", evals_dir=evals)
    assert mock["metrics"]["closing_note_format"] == {"x": 0, "n": 4}  # the script ends with one fixed sentence
    case = score(tmp_path / "runs", "CLM-2026-001", tool_turns(oracle_steps("CLM-2026-001")) + [
        turn(text_block("Approval with 189,00 EUR. The reviewer should check the invoice first."))])
    replay = evaluation.build_record("dev", "REPLAY", [case], Limits())
    older = evaluation.build_record("dev", "LIVE", [case], Limits())
    del older["metrics"]["closing_note_format"]  # records written before the metric existed
    text = evaluation.write_report([mock, replay, older], tmp_path / "report.md",
                                   tmp_path / "rca.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| Abschlussnotiz im Format"))
    assert row.endswith("| – | 1/1 (100 %) | n/a (Skript / script) |")  # dev LIVE, dev REPLAY, holdout MOCK
    assert "Abschlussnotiz im Format: 1/1 (100 %) (Qualitätskennzahl)." in text
    assert "Wiedergabe der LIVE-Aufnahmen, keine neuen API-Kosten" in text
    assert "Replay of the LIVE recordings through the real loop: no new API cost" in text


def test_comparison_takes_the_closing_note_of_an_older_live_record_from_its_replay(tmp_path):
    note = turn(text_block("Approval with 189,00 EUR. The reviewer should check the invoice first."))
    case = score(tmp_path, "CLM-2026-001", tool_turns(oracle_steps("CLM-2026-001")) + [note])
    v1_live, v1_replay, v2_live = (evaluation.build_record("dev", mode, [case], Limits()) | {"agent_version": version}
                                   for mode, version in (("LIVE", "V1"), ("REPLAY", "V1"), ("LIVE", "V2")))
    del v1_live["metrics"]["closing_note_format"]  # written before the metric existed
    text = evaluation.write_report([v1_live, v1_replay, v2_live], tmp_path / "report.md",
                                   tmp_path / "rca.md").read_text(encoding="utf-8")
    assert "| Abschlussnotiz im Format (2–3 Sätze, kein Markdown) / Closing note in format (2–3 sentences, " \
           "no Markdown) | 1/1 (100 %) (REPLAY) | 1/1 (100 %) |" in text
