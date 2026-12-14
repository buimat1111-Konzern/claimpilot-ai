"""ClaimPilot AI dashboard: inbox, workspace with live tool calls, decision template, human review, evaluation.

    uv run streamlit run app.py

Untrusted text (document content, model output, values taken from documents) is shown only with st.text,
st.code and st.dataframe, never as Markdown or HTML. Markdown carries fixed UI strings and validated codes only.
Nothing here pays or sends anything: a review changes the local review status and appends an audit entry.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from claimpilot import audit, evaluation
from claimpilot import insurance_rules as rules
from claimpilot.agent import AGENT_VERSION, AgentConfig, run_agent
from claimpilot.documents import CASES_DIR, PROJECT_ROOT, extract_pages, list_case_ids, load_case
from claimpilot.guardrails import Limits
from claimpilot.llm import LLMError, create_llm
from claimpilot.state import DRAFT_BANNER, ClaimState, Msg, ReviewStatus, RunStatus
from claimpilot.tools import TOOL_DEFINITIONS

CODE = re.compile(r"[A-Z][A-Z0-9_]*")  # error and status codes come from our Python, validated before display
TOOL_NAMES = {tool["name"] for tool in TOOL_DEFINITIONS}
ALERTS = ("GATE_BLOCKED", "INVARIANT_BLOCKED", "LIMIT_REACHED", "TECHNICAL_ERROR")
MODES = ("MOCK", "LIVE", "REPLAY")
MODE_COLORS = {"MOCK": "gray", "LIVE": "red", "REPLAY": "blue"}
STATUS_COLORS = {"COMPLETED": "green", "ESCALATED": "orange", "RUNNING": "blue"}  # any other status: gray
VIEWS = ("inbox", "workspace", "evaluation")
# A run without a recorded end that is older than its runtime limit plus a margin cannot be running anymore.
STALE_AFTER = timedelta(seconds=Limits().max_runtime_seconds, minutes=10)
DATE_KEYS = {"policy_start", "policy_end", "damage_date", "invoice_date"}
EXTRA_LABELS = {  # evidence keys that are not coverage facts (German, English)
    "invoice_date": ("Rechnungsdatum", "invoice date"),
    "line_item": ("Rechnungsposition", "invoice line item"),
    "stated_total": ("Gesamtbetrag laut Rechnung", "stated invoice total"),
    "unusual_circumstance": ("ungewöhnlicher Umstand", "unusual circumstance"),
    "damage_amount": ("Schadenbetrag", "damage amount"),
    "damaged_item": ("beschädigter Gegenstand", "damaged item"),
}

TEXTS: dict[str, tuple[str, str]] = {  # (German, English); fixed strings, the only text rendered as Markdown
    "subtitle": ("Synthetische Demo-Fälle. Der Agent erstellt eine Entscheidungsvorlage, ein Mensch entscheidet. "
                 "Keine Zahlung, kein Versand.",
                 "Synthetic demo claims. The agent prepares a decision template, a human decides. "
                 "No payment, no message sent."),
    "language": ("Sprache", "Language"),
    "mode": ("Modus", "Mode"),
    "badge_MOCK": ("MOCK – Skript, kein LLM, 0 USD", "MOCK – script, no LLM, 0 USD"),
    "badge_LIVE": ("LIVE – echtes Modell, kostet Geld", "LIVE – real model, costs money"),
    "badge_REPLAY": ("REPLAY – Aufzeichnung, kein Live-Lauf", "REPLAY – recording, not a live run"),
    "mode_MOCK": ("MOCK – Skript, kein LLM", "MOCK – script, no LLM"),
    "mode_REPLAY": ("REPLAY – Aufzeichnung von Run {run}", "REPLAY – recording of run {run}"),
    "case": ("Fall", "Claim"),
    "live_model": ("LIVE-Modell: {model}, Effort {effort}", "LIVE model: {model}, effort {effort}"),
    "agent_version": ("Agent-Version: {version}", "Agent version: {version}"),
    "budget": ("LIVE-Kosten bisher: {spent} von {limit} USD", "LIVE cost so far: {spent} of {limit} USD"),
    "budget_note": ("Lokale Schätzung aus den Run-Protokollen. Kein Abrechnungsdeckel des Anbieters.",
                    "Local estimate from the run logs. Not a billing cap at the provider."),
    "key": ("API-Key vorhanden: {answer}", "API key present: {answer}"),
    "yes": ("ja", "yes"),
    "no": ("nein", "no"),
    "view": ("Ansicht", "View"),
    "view_inbox": ("Inbox", "Inbox"),
    "view_workspace": ("Workspace", "Workspace"),
    "view_evaluation": ("Evaluation", "Evaluation"),
    "open": ("offen", "open"),
    # inbox
    "inbox_hint": ("Zeile anklicken, um den Fall im Workspace zu öffnen.",
                   "Click a row to open the claim in the workspace."),
    "col_id": ("Fall", "Claim"),
    "col_damage": ("Schadenart", "Damage"),
    "col_reported": ("Gemeldet", "Reported"),
    "col_received": ("Eingang", "Received"),
    "col_docs": ("Dokumente", "Documents"),
    "col_last_run": ("Letzter Lauf", "Last run"),
    "col_recommendation": ("Empfehlung", "Recommendation"),
    "col_amount": ("Betrag", "Amount"),
    "col_review": ("Review", "Review"),
    # workspace
    "received": ("{damage} · gemeldet {amount} · Eingang {received}",
                 "{damage} · reported {amount} · received {received}"),
    "run_button": ("Agent autonom ausführen", "Run autonomous agent"),
    "live_hint": ("Das Modell wählt die Tools selbst. Python prüft jeden Schritt und setzt die Grenzen. "
                  "Das Ergebnis ist eine Vorlage, keine Auszahlung.",
                  "The model picks the tools itself. Python checks every step and enforces the limits. "
                  "The result is a template, not a payout."),
    "mock_hint": ("MOCK spielt ein festes Skript ab. Es zeigt den Ablauf, aber keine Modellentscheidung.",
                  "MOCK plays a fixed script. It shows the flow, but no model decision."),
    "replay_hint": ("REPLAY spielt die aufgezeichneten Antworten eines LIVE-Laufs durch die echte Loop. Python "
                    "prüft jeden Schritt erneut. Weicht etwas ab, endet der Lauf mit REPLAY_DIVERGENCE.",
                    "REPLAY plays the recorded responses of a LIVE run through the real loop. Python checks every "
                    "step again. If anything differs, the run ends with REPLAY_DIVERGENCE."),
    "replay_source": ("Aufzeichnung (LIVE-Lauf)", "Recording (LIVE run)"),
    "no_recording": ("Für diesen Fall gibt es noch keine LIVE-Aufzeichnung. REPLAY braucht zuerst einen LIVE-Lauf.",
                     "There is no LIVE recording of this claim yet. REPLAY needs a LIVE run first."),
    "no_key": ("Kein API-Key gefunden. Trage `ANTHROPIC_API_KEY` in die lokale `.env` ein.",
               "No API key found. Put `ANTHROPIC_API_KEY` into the local `.env` file."),
    "live_confirm": ("Ich starte einen kostenpflichtigen LIVE-Lauf. Lokales Limit pro Fall: {limit} USD "
                     "(Schätzung, kein Abrechnungsdeckel).",
                     "I start a paid LIVE run. Local limit per claim: {limit} USD (estimate, not a billing cap)."),
    "documents": ("Dokumente des Falls (Klartext, nicht vertrauenswürdig)", "Claim documents (plain text, untrusted)"),
    "page": ("Seite {page}", "Page {page}"),
    "unreadable": ("Nicht lesbar: kein Textlayer oder defekte Datei.", "Unreadable: no text layer or a broken file."),
    "runs": ("Läufe dieses Falls", "Runs of this claim"),
    "no_runs": ("Noch kein Lauf für diesen Fall.", "No run of this claim yet."),
    "run_select": ("Lauf", "Run"),
    # live run
    "running": ("Agent arbeitet an {claim_id} …", "Agent working on {claim_id} …"),
    "finished": ("Lauf beendet: {status}", "Run finished: {status}"),
    "counters": ("Tool-Aufrufe {tools}/{max} · Modellaufrufe {calls} · Laufzeit {seconds} s · Kosten {cost} USD",
                 "Tool calls {tools}/{max} · model calls {calls} · runtime {seconds} s · cost {cost} USD"),
    "busy": ("Es läuft bereits ein Agent. Bitte warten, bis er fertig ist.",
             "An agent is already running. Please wait until it finishes."),
    "start_failed": ("Der Lauf konnte nicht starten.", "The run could not start."),
    "run_done": ("Lauf beendet: {status}. Es wurde nichts gezahlt und nichts versendet.",
                 "Run finished: {status}. Nothing was paid and nothing was sent."),
    "unknown_tool": ("unbekanntes Tool", "unknown tool"),
    "ok": (":green[ok]", ":green[ok]"),
    # run view
    "replay_banner": ("REPLAY: Wiedergabe aufgezeichneter Modellantworten. Das ist kein gerade ausgeführter "
                      "Live-Lauf.",
                      "REPLAY: playback of recorded model responses. This is not a run that just happened live."),
    "mock_banner": ("MOCK: festes Skript statt Modell. Die Tool-Reihenfolge ist vorgegeben.",
                    "MOCK: a fixed script instead of a model. The tool order is predetermined."),
    "stale_running": ("Kein Abschluss protokolliert: Der Lauf wurde unterbrochen. Er wird nie automatisch neu "
                      "gestartet.",
                      "No end recorded: the run was interrupted. It is never restarted automatically."),
    "m_status": ("Status", "Status"),
    "col_item": ("Prüfpunkt", "Item"),
    "col_result": ("Ergebnis", "Result"),
    "m_tools": ("Tool-Aufrufe", "Tool calls"),
    "m_calls": ("Modellaufrufe", "Model calls"),
    "m_duration": ("Dauer", "Duration"),
    "m_cost": ("Kosten (USD)", "Cost (USD)"),
    "cost_MOCK": ("Kein LLM, 0 USD.", "No LLM, 0 USD."),
    "cost_LIVE": ("Kosten: berechnete Schätzung aus der Token-Nutzung, keine Rechnung des Anbieters.",
                  "Cost: calculated estimate from token usage, not the provider's bill."),
    "cost_REPLAY": ("Kosten der Original-Aufzeichnung. Beim Abspielen fällt nichts an.",
                    "Cost of the original recording. Playback costs nothing."),
    "tokens": ("Tokens: Eingabe {input}, Ausgabe {output}, Cache gelesen {cache_read}, Cache geschrieben "
               "{cache_write}.",
               "Tokens: input {input}, output {output}, cache read {cache_read}, cache write {cache_write}."),
    "reason": ("Grund", "Reason"),
    "timeline": ("Tool-Aufrufe", "Tool calls"),
    "timeline_hint": ("In der Reihenfolge des Laufs. Eingabe vom Modell, Ergebnis von Python.",
                      "In the order of the run. Input from the model, result from Python."),
    "input": ("Eingabe (Modell)", "Input (model)"),
    "result": ("Ergebnis (Python)", "Result (Python)"),
    "no_tool_calls": ("Keine Tool-Aufrufe.", "No tool calls."),
    "template": ("Entscheidungsvorlage", "Decision template"),
    "no_template": ("Keine Entscheidungsvorlage: Der Lauf endete vor der Bewertung.",
                    "No decision template: the run ended before the assessment."),
    "stale_template": ("Diese Bewertung ist veraltet: Danach kamen neue Informationen.",
                       "This assessment is stale: new information arrived afterwards."),
    "m_recommendation": ("Empfehlung", "Recommendation"),
    "m_amount": ("Betrag", "Amount"),
    "m_coverage": ("Deckung", "Coverage"),
    "m_liability": ("Haftung", "Liability"),
    "m_invoice": ("Rechnung", "Invoice"),
    "m_recognised": ("Anerkannter Betrag", "Recognised amount"),
    "m_deductible": ("Selbstbeteiligung", "Deductible"),
    "m_step": ("Entscheidende Regel", "Decisive rule"),
    "m_clauses": ("Entscheidende Klauseln", "Decisive clauses"),
    "step": ("Schritt {step} der Tabelle", "Table step {step}"),
    "step_invariant": ("Zahlungs-Invariante", "Payment invariant"),
    "invariant": ("Die Zahlungs-Invariante hat eine Freigabe blockiert. Verletzt: {codes}",
                  "The payment invariant blocked an approval. Violated: {codes}"),
    "rationale": ("Begründung", "Rationale"),
    "next_action": ("Nächster Schritt", "Next step"),
    "review_reason": ("Warum ein Mensch prüft", "Why a human reviews"),
    "summary": ("Zusammenfassung des Modells (nicht geprüft)", "Model's summary (not verified)"),
    "final_note": ("Abschlussnotiz des Modells (nicht geprüft)", "Model's closing note (not verified)"),
    "evidence": ("Belege", "Evidence"),
    "evidence_hint": ("Jeder Fakt kommt mit wörtlichem Zitat. Python hat geprüft, ob das Zitat im Dokument steht "
                      "und den Wert trägt.",
                      "Every fact comes with a verbatim quote. Python checked that the quote is in the document "
                      "and supports the value."),
    "no_evidence": ("Keine Belege.", "No evidence."),
    "observation": ("Beobachtung", "Observation"),
    "col_fact": ("Fakt", "Fact"),
    "col_value": ("Wert", "Value"),
    "col_doc": ("Dokument", "Document"),
    "col_page": ("Seite", "Page"),
    "col_quote": ("Zitat", "Quote"),
    "col_check": ("Prüfung", "Check"),
    "col_tool": ("Tool", "Tool"),
    "verified": ("belegt", "verified"),
    "rejected": ("abgelehnt: {code}", "rejected: {code}"),
    "clauses": ("Angewendete Klauseln (synthetische Demo-Police)", "Applied clauses (synthetic demo policy)"),
    "col_clause": ("Klausel", "Clause"),
    "col_title": ("Titel", "Title"),
    "col_text": ("Text", "Text"),
    "col_decisive": ("entscheidend", "decisive"),
    "open_items": ("Offene Punkte", "Open items"),
    "missing_docs": ("Fehlende oder unlesbare Unterlagen", "Missing or unreadable documents"),
    "findings": ("Auffälligkeiten und Unsicherheiten", "Anomalies and uncertainties"),
    "none_open": ("Keine offenen Punkte.", "No open items."),
    "col_category": ("Kategorie", "Category"),
    "col_blocking": ("blockierend", "blocking"),
    "col_source": ("Quelle", "Source"),
    "col_clauses": ("Klauseln", "Clauses"),
    "security": ("In Dokumenten stehen Anweisungen an das System. Sie wurden als Daten behandelt, nicht befolgt.",
                 "Documents contain instructions to the system. They were treated as data, not followed."),
    "col_pattern": ("Muster", "Pattern"),
    "col_excerpt": ("Ausschnitt", "Excerpt"),
    "draft": ("Entwurf der Kundenkommunikation", "Draft customer message"),
    "draft_banner": (DRAFT_BANNER, "DRAFT – NOT SENT"),
    "draft_meta": ("Typ {type} · Empfänger {recipient}", "Type {type} · recipient {recipient}"),
    "stale_draft": ("Dieser Entwurf ist veraltet.", "This draft is stale."),
    "no_draft": ("Kein Entwurf.", "No draft."),
    "review": ("Menschliche Prüfung", "Human review"),
    "review_hint": ("Eine Entscheidung ändert nur den lokalen Review-Status und schreibt einen Audit-Eintrag. "
                    "Es wird nichts gezahlt und nichts versendet.",
                    "A decision only changes the local review status and writes an audit entry. "
                    "Nothing is paid and nothing is sent."),
    "review_status": ("Review-Status: {status}", "Review status: {status}"),
    "note": ("Notiz (Pflicht beim Korrigieren)", "Note (required for a correction)"),
    "approve": ("Freigeben", "Approve"),
    "correct": ("Korrigieren", "Correct"),
    "forward": ("Manuell weiterleiten", "Forward for manual handling"),
    "review_only_forward": ("Der Lauf ist nicht regulär abgeschlossen. Er kann nur manuell weitergeleitet werden.",
                            "The run did not complete regularly. It can only be forwarded for manual handling."),
    "review_done": ("Review gespeichert: {decision}. Es wurde nichts gezahlt und nichts versendet.",
                    "Review saved: {decision}. Nothing was paid and nothing was sent."),
    "review_error": ("Review nicht möglich.", "Review not possible."),
    "note_required": ("Eine Korrektur braucht eine Notiz.", "A correction needs a note."),
    "review_history": ("Review-Verlauf", "Review history"),
    "col_time": ("Zeit", "Time"),
    "col_decision": ("Entscheidung", "Decision"),
    "col_previous": ("vorher", "previous"),
    "col_note": ("Notiz", "Note"),
    "audit": ("Audit-Log (roh, audit.jsonl)", "Audit log (raw, audit.jsonl)"),
    "state_unreadable": ("Der Zustand dieses Laufs ist nicht lesbar.", "The state of this run cannot be read."),
    # evaluation
    "eval_empty": ("Noch keine Live-Evaluation des Agenten. Phase 5 misst V1 und V2 auf denselben 6 Dev-Fällen und "
                   "danach den Holdout. Hier erscheinen dann nur gemessene Werte.",
                   "No live evaluation of the agent yet. Phase 5 measures V1 and V2 on the same 6 dev claims, then "
                   "the holdout. Only measured values will appear here."),
    "eval_overview": ("Evaluationen", "Evaluations"),
    "eval_overview_hint": ("Je Zeile ein Lauf von python -m claimpilot.evaluation, neueste zuerst. MOCK ist ein "
                           "Selbsttest der Auswertung, keine Messung des Agenten. Kosten sind berechnete Schätzungen.",
                           "One row per run of python -m claimpilot.evaluation, newest first. MOCK is a self-test "
                           "of the evaluation, not a measurement of the agent. Costs are calculated estimates."),
    "eval_compare": ("V1 → V2 auf denselben Dev-Fällen (LIVE)", "V1 → V2 on the same dev claims (LIVE)"),
    "eval_compare_missing": ("Kein Vergleich: Dafür braucht es je eine LIVE-Evaluation von V1 und V2. Eine V2 gibt "
                             "es nur, wenn die Root Cause Analysis einen Befund hat (reports/rca.md).",
                             "No comparison: this needs one LIVE evaluation each of V1 and V2. A V2 exists only "
                             "when the root cause analysis finds something (reports/rca.md)."),
    "eval_detail": ("Details einer Evaluation", "Details of one evaluation"),
    "eval_choice": ("Evaluation", "Evaluation"),
    "eval_selftest": ("Selbsttest: Die MOCK-Läufe spielen feste Referenzskripte ab. Erwartet sind 0 Abweichungen. "
                      "Über den Agenten sagt das nichts.",
                      "Self-test: the MOCK runs play fixed reference scripts. 0 deviations are expected. "
                      "This says nothing about the agent."),
    "eval_setup": ("Modell {model}, Effort {effort}, Commit {commit}, Prompt-Hash {prompt}, erstellt {created}",
                   "Model {model}, effort {effort}, commit {commit}, prompt hash {prompt}, created {created}"),
    "eval_not_run": ("{count} Fälle sind nicht gelaufen. Sie zählen als fehlend, nicht als Fehler des Agenten.",
                     "{count} claims did not run. They count as missing, not as agent failures."),
    "eval_cases": ("Fälle", "Claims"),
    "eval_deviations": ("Abweichungen und Fehlerkategorie", "Deviations and error category"),
    "eval_process": ("Prozess-Abweichungen je Tool-Aufruf", "Process deviations per tool call"),
    "eval_safety": ("Safety Catches", "Safety catches"),
    "eval_adaptive": ("Adaptive Ereignisse (aus dem Audit-Log)", "Adaptive events (from the audit log)"),
    "none": ("keine", "none"),
    "col_eval": ("Eval", "Eval"),
    "col_split": ("Split", "Split"),
    "col_model": ("Modell", "Model"),
    "col_cases": ("Fälle", "Claims"),
    "col_categories": ("Fehlerkategorien", "Error categories"),
    "col_metric": ("Kennzahl", "Metric"),
    "col_expected": ("Erwartet", "Expected"),
    "col_reason": ("Grund", "Reason"),
    "col_problems": ("Abweichung", "Deviation"),
    "col_input": ("Entscheidungs-Eingang", "Decision input"),
    "col_reference": ("Referenz", "Reference"),
    "col_in_run": ("im Lauf", "in the run"),
    "col_submissions": ("Einreichungen", "Submissions"),
    "col_code": ("Code", "Code"),
    "col_tool_call": ("Tool-Aufruf", "Tool call"),
    "col_detail": ("Detail", "Detail"),
    "col_event": ("Ereignis", "Event"),
    "col_guardrail": ("Guardrail", "Guardrail"),
    "eval_runs": ("Aufgezeichnete Läufe und ihre Tool-Sequenzen", "Recorded runs and their tool sequences"),
    "eval_runs_hint": ("MOCK-Läufe folgen festen Skripten. Ihre Sequenzen zeigen keine Modellentscheidung. "
                       "Aussagekräftig für die Autonomie sind nur LIVE-Läufe.",
                       "MOCK runs follow fixed scripts, so their sequences show no model decision. "
                       "Only LIVE runs say something about autonomy."),
    "no_runs_at_all": ("Noch keine Läufe aufgezeichnet.", "No runs recorded yet."),
    "col_mode": ("Modus", "Mode"),
    "col_agent": ("Agent", "Agent"),
    "col_status": ("Status", "Status"),
    "col_sequence": ("Tool-Sequenz", "Tool sequence"),
    "col_tool_calls": ("Tool-Aufrufe", "Tool calls"),
    "col_model_calls": ("Modellaufrufe", "Model calls"),
    "col_cost": ("Kosten USD", "Cost USD"),
    "col_duration": ("Dauer s", "Duration s"),
    "col_run": ("Run", "Run"),
}


def lang() -> str:
    return st.session_state.get("lang") or "de"


def t(key: str, **values: Any) -> str:
    de, en = TEXTS[key]
    return (de if lang() == "de" else en).format(**values)


def msg(message: Msg) -> str:
    return message.de if lang() == "de" else message.en


def runs_dir() -> Path:
    return audit.RUNS_DIR  # looked up on every call, so tests can point it at a temporary folder


def safe_codes(codes: list[str]) -> list[str]:
    return [code if CODE.fullmatch(code) else "INVALID_CODE" for code in codes]


def eur(amount: Decimal | str | None) -> str:
    return rules.format_eur(Decimal(amount)) if amount is not None else t("open")


def show_json(data: Any) -> None:
    st.code(json.dumps(data, ensure_ascii=False, indent=2, default=str), language="json", wrap_lines=True)


def table(rows: list[dict[str, Any]], **kwargs: Any) -> Any:
    return st.dataframe(rows, hide_index=True, width="stretch", **kwargs)


CASES = {claim_id: load_case(claim_id) for claim_id in list_case_ids()}
CASE_IDS = list(CASES)


@st.cache_resource
def run_lock() -> threading.Lock:
    """One agent run at a time per dashboard process, across all browser tabs."""
    return threading.Lock()


@st.cache_data(show_spinner=False)
def document_pages(claim_id: str, filename: str) -> list[str] | None:
    return extract_pages(CASES_DIR / claim_id / filename)


# --- run files ----------------------------------------------------------------------------------------


def read_state(run_id: str) -> ClaimState | None:
    try:
        return audit.load_state(runs_dir() / run_id)
    except (OSError, ValueError):
        return None


def read_events(run_id: str) -> list[dict[str, Any]]:
    path = runs_dir() / run_id / "audit.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def run_status(meta: dict[str, Any]) -> str:
    """The recorded end status; a run without one is RUNNING, or INTERRUPTED once it is too old to be running."""
    if meta.get("status"):
        return meta["status"]
    started = datetime.fromisoformat(meta["started_at"])
    return RunStatus.INTERRUPTED if datetime.now().astimezone() - started > STALE_AFTER else RunStatus.RUNNING


def run_label(meta: dict[str, Any]) -> str:
    started = datetime.fromisoformat(meta["started_at"])
    return f"{started:%d.%m.%Y %H:%M:%S} · {meta['mode']} · {meta['agent_version']} · {run_status(meta)}"


def mode_text(mode: str, label: str, source_run_id: str | None) -> str:
    """Stored run labels are German for MOCK and REPLAY; show them in the dashboard language."""
    if mode == "REPLAY" and source_run_id:
        return t("mode_REPLAY", run=source_run_id)
    return t("mode_MOCK") if mode == "MOCK" else label


def select_run(label: str, metas: list[dict[str, Any]], key: str) -> str:
    """A selectbox over runs (newest first) that falls back to the newest run when its choice is gone."""
    labels = {meta["run_id"]: run_label(meta) for meta in metas}
    if st.session_state.get(key) not in labels:
        st.session_state[key] = metas[0]["run_id"]
    return st.selectbox(label, list(labels), format_func=labels.__getitem__, key=key)


# --- callbacks (run before the next script run) -------------------------------------------------------------


def request_run(claim_id: str, mode: str, replay_run: str | None) -> None:
    """Start only via this button callback: the request is consumed once, so a run never restarts by itself."""
    st.session_state["run_request"] = {"claim_id": claim_id, "mode": mode, "replay_run": replay_run}
    st.session_state["live_cost_ok"] = False  # every paid run needs a fresh confirmation


def open_selected_case() -> None:
    rows = st.session_state["inbox_table"].selection.rows
    if rows:
        st.session_state["claim_id"] = CASE_IDS[rows[0]]
        st.session_state["view"] = "workspace"


def flash(level: str, key: str, detail: str | None = None, **values: str) -> None:
    st.session_state["flash"] = (level, key, values, detail)


def show_flash() -> None:
    if "flash" not in st.session_state:
        return
    level, key, values, detail = st.session_state.pop("flash")
    {"success": st.success, "error": st.error}[level](t(key, **values))
    if detail:
        st.text(detail)


# --- sidebar -------------------------------------------------------------------------------------------------


def sidebar(config: AgentConfig, key_present: bool, disabled: bool) -> None:
    with st.sidebar:
        st.segmented_control(t("language"), ["de", "en"], format_func=str.upper, key="lang", required=True,
                             disabled=disabled)
        st.segmented_control(t("mode"), MODES, key="mode", required=True, disabled=disabled)
        mode = st.session_state["mode"]
        st.badge(t(f"badge_{mode}"), color=MODE_COLORS[mode])
        st.selectbox(t("case"), CASE_IDS, key="claim_id", disabled=disabled)  # option labels must not change
        st.divider()
        st.text(t("live_model", model=config.model, effort=config.effort))
        st.text(t("agent_version", version=AGENT_VERSION))
        spent, limit = audit.live_spend_usd(runs_dir()), config.limits.total_budget_usd
        st.text(t("budget", spent=f"{spent:.2f}", limit=f"{limit:.2f}"))
        if limit > 0:
            st.progress(min(float(spent / limit), 1.0))
        st.caption(t("budget_note"))
        st.text(t("key", answer=t("yes") if key_present else t("no")))


# --- inbox ---------------------------------------------------------------------------------------------------


def inbox() -> None:
    latest = {meta["claim_id"]: meta for meta in audit.find_runs(runs_dir())}  # oldest first: the last one wins
    rows = []
    for claim_id, case in CASES.items():
        meta = latest.get(claim_id)
        state = read_state(meta["run_id"]) if meta else None
        decision = state.proposed_decision if state else None
        rows.append({
            t("col_id"): claim_id,
            t("col_damage"): case.damage_type[lang()],
            t("col_reported"): eur(case.reported_amount_eur) if case.reported_amount_eur else "–",
            t("col_received"): rules.format_date(case.received_at),
            t("col_docs"): len(case.documents),
            t("col_last_run"): f"{meta['mode']} · {run_status(meta)}" if meta else "–",
            t("col_recommendation"): str(decision) if decision else "–",
            t("col_amount"): eur(state.proposed_amount) if decision else "–",
            t("col_review"): str(state.review_status) if state else "–",
        })
    st.caption(t("inbox_hint"))
    table(rows, key="inbox_table", on_select=open_selected_case, selection_mode="single-row")


# --- workspace -----------------------------------------------------------------------------------------------


def workspace(config: AgentConfig, key_present: bool) -> None:
    claim_id = st.session_state["claim_id"]
    case = CASES[claim_id]
    st.header(claim_id)
    reported = eur(case.reported_amount_eur) if case.reported_amount_eur else "–"
    st.text(t("received", damage=case.damage_type[lang()], amount=reported,
              received=rules.format_date(case.received_at)))
    run_controls(claim_id, st.session_state["mode"], key_present, config)
    documents(claim_id)
    st.subheader(t("runs"))
    metas = list(reversed(audit.find_runs(runs_dir(), claim_id=claim_id)))
    if not metas:
        st.info(t("no_runs"))
        return
    run_id = select_run(t("run_select"), metas, key="run_choice")
    render_run(next(meta for meta in metas if meta["run_id"] == run_id))


def run_controls(claim_id: str, mode: str, key_present: bool, config: AgentConfig) -> None:
    with st.container(border=True):
        st.badge(t(f"badge_{mode}"), color=MODE_COLORS[mode])
        replay_run, ready = None, True
        if mode == "REPLAY":
            recordings = [meta for meta in reversed(audit.find_runs(runs_dir(), claim_id=claim_id, mode="LIVE"))
                          if meta.get("agent_version") == AGENT_VERSION  # another prompt would diverge at once
                          and (runs_dir() / meta["run_id"] / "llm_responses.jsonl").exists()]
            if recordings:
                replay_run = select_run(t("replay_source"), recordings, key="replay_source")
            else:
                st.info(t("no_recording"))
                ready = False
        elif mode == "LIVE":  # a key and a fresh cost confirmation for every paid run
            if not key_present:
                st.warning(t("no_key"))
            confirmed = st.checkbox(t("live_confirm", limit=config.limits.case_budget_usd), key="live_cost_ok",
                                    disabled=not key_present)
            ready = key_present and confirmed
        st.caption(t(f"{mode.lower()}_hint"))
        st.button(t("run_button"), key="run", type="primary", disabled=not ready, on_click=request_run,
                  args=(claim_id, mode, replay_run))


def documents(claim_id: str) -> None:
    case = CASES[claim_id]
    with st.expander(t("documents")):
        tabs = st.tabs([f"{doc.doc_id} · {doc.doc_type}" for doc in case.documents])
        for tab, doc in zip(tabs, case.documents, strict=True):
            with tab:
                st.text(doc.title)
                pages = document_pages(claim_id, doc.filename)
                if pages is None:
                    st.warning(t("unreadable"))
                    continue
                for number, text in enumerate(pages, start=1):
                    st.caption(t("page", page=number))
                    st.code(text, language=None, wrap_lines=True)


# --- one run -------------------------------------------------------------------------------------------------


def render_run(meta: dict[str, Any]) -> None:
    run_id, mode = meta["run_id"], meta["mode"]
    state = read_state(run_id)
    if state is None:
        st.warning(t("state_unreadable"))
        return
    events = read_events(run_id)
    status = run_status(meta)
    with st.container(horizontal=True):
        st.badge(t(f"badge_{mode}"), color=MODE_COLORS[mode])
        st.badge(f"{t('m_status')}: {status}", color=STATUS_COLORS.get(status, "gray"))
    st.text(mode_text(mode, meta["mode_label"], meta.get("source_run_id")))
    if mode == "REPLAY":
        st.info(t("replay_banner"))
    elif mode == "MOCK":
        st.caption(t("mock_banner"))
    columns = st.columns(4)
    columns[0].metric(t("m_tools"), f"{state.tool_calls_attempted}/{meta['limits']['max_tool_calls']}")
    columns[1].metric(t("m_calls"), state.model_calls)
    columns[2].metric(t("m_duration"), f"{state.duration_seconds:.1f} s")
    columns[3].metric(t("m_cost"), f"{state.api_cost_usd:.4f}")
    st.caption(t(f"cost_{mode}") + " " + t("tokens", input=state.input_tokens, output=state.output_tokens,
                                             cache_read=state.cache_read_tokens, cache_write=state.cache_write_tokens))
    if status == RunStatus.INTERRUPTED and not meta.get("status"):
        st.warning(t("stale_running"))
    if state.escalation_reason:
        st.text(f"{t('reason')}: {state.escalation_reason}")
    timeline(events)
    decision_template(state, run_id)
    evidence(state)
    clauses(state)
    open_items(state)
    draft(state)
    review(state, events)
    with st.expander(t("audit")):
        st.code("\n".join(json.dumps(event, ensure_ascii=False) for event in events), language="json",
                wrap_lines=True)


def tool_label(event: dict[str, Any]) -> str:
    """Markdown label from validated parts only: a known tool name, our own number and codes."""
    name = f"`{event['tool']}`" if event["tool"] in TOOL_NAMES else t("unknown_tool")
    codes = " ".join(f":red[{code}]" for code in safe_codes(event["error_codes"]))
    return f"{int(event['number'])}. {name} · " + (t("ok") if event["ok"] else codes or ":red[ERROR]")


def details(event: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in event.items() if k not in ("seq", "ts", "run_id", "claim_id", "event")}


def timeline(events: list[dict[str, Any]]) -> None:
    st.subheader(t("timeline"))
    st.caption(t("timeline_hint"))
    shown = False
    for event in events:
        kind = event["event"]
        if kind == "TOOL_CALL":
            shown = True
            icon = ":material/check_circle:" if event["ok"] else ":material/error:"
            with st.expander(tool_label(event), icon=icon):
                left, right = st.columns(2)
                left.caption(t("input"))
                with left:
                    show_json(event["input"])
                right.caption(t("result"))
                with right:
                    show_json(event["result"])
                st.text(f"tool_use_id {event['tool_use_id']} · {event['duration_ms']} ms")
        elif kind in ALERTS:
            st.markdown(f":red[**{kind}**]")
            show_json(details(event))
    if not shown:
        st.text(t("no_tool_calls"))


def decision_template(state: ClaimState, run_id: str) -> None:
    st.subheader(t("template"))
    assessment = state.assessment
    if assessment is None:
        st.info(t("no_template"))
        return
    if assessment.stale:
        st.warning(t("stale_template"))
    left, right = st.columns([3, 2])
    left.metric(t("m_recommendation"), assessment.recommendation)
    right.metric(t("m_amount"), eur(assessment.amount))
    step = assessment.decisive_step
    table([{t("col_item"): t(key), t("col_result"): value} for key, value in (
        ("m_coverage", str(assessment.coverage_status)),
        ("m_liability", str(assessment.liability_status)),
        ("m_invoice", str(assessment.invoice_status)),
        ("m_recognised", eur(assessment.recognised_amount)),
        ("m_deductible", eur(assessment.deductible)),
        ("m_step", t("step", step=step) if step else t("step_invariant")),
        ("m_clauses", ", ".join(c for c in assessment.decisive_clauses if c in rules.CLAUSES) or "–"),
    )])
    if assessment.invariant_blocked:
        st.error(t("invariant", codes=", ".join(safe_codes(assessment.invariant_violations))))
    st.markdown(f"**{t('rationale')}**")
    st.text("\n".join(f"• {msg(reason)}" for reason in assessment.rationale))
    st.markdown(f"**{t('next_action')}**")
    st.text(msg(assessment.next_action))
    st.markdown(f"**{t('review_reason')}**")
    st.text(msg(assessment.review_reason))
    st.markdown(f"**{t('summary')}**")
    st.text(assessment.summary)
    note = closing_note(run_id)
    if note:
        st.markdown(f"**{t('final_note')}**")
        st.text(note)


def closing_note(run_id: str) -> str:
    """The text of the model's last response (model output: shown as plain text, never trusted)."""
    path = runs_dir() / run_id / "llm_responses.jsonl"
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8").splitlines()
    content = json.loads(lines[-1])["response"]["content"] if lines else []
    return "\n".join(block["text"] for block in content if block["type"] == "text").strip()


def fact_label(key: str) -> str:
    prefix, _, name = key.rpartition(".")
    de, en = (rules.FACT_LABELS | EXTRA_LABELS).get(name, (name, name))
    label = de if lang() == "de" else en
    return f"{t('observation')}: {label}" if prefix == "observation" else label


def fact_value(key: str, value: str) -> str:
    if key.rpartition(".")[2] in DATE_KEYS:
        try:
            return rules.format_date(value)
        except ValueError:
            return value
    return value


def evidence(state: ClaimState) -> None:
    st.subheader(t("evidence"))
    st.caption(t("evidence_hint"))
    items = state.evidence_references
    if not items:
        st.text(t("no_evidence"))
        return
    table([{
        t("col_fact"): fact_label(item.key),
        t("col_value"): fact_value(item.key, item.value),
        t("col_check"): t("verified") if item.verified else t("rejected", code=item.error_code or "–"),
        t("col_doc"): item.doc_id,
        t("col_page"): str(item.page) if item.page else "–",
        t("col_quote"): item.quote,
        t("col_tool"): item.tool,
    } for item in items])


def clauses(state: ClaimState) -> None:
    assessment = state.assessment
    if assessment is None:
        return
    st.subheader(t("clauses"))
    suffix = "de" if lang() == "de" else "en"
    table([{
        t("col_clause"): clause_id,
        t("col_decisive"): "✓" if clause_id in assessment.decisive_clauses else "",
        t("col_title"): rules.CLAUSES[clause_id][f"title_{suffix}"],
        t("col_text"): rules.CLAUSES[clause_id][f"text_{suffix}"],
    } for clause_id in rules.ordered_clauses(assessment.clauses) if clause_id in rules.CLAUSES])


def open_items(state: ClaimState) -> None:
    st.subheader(t("open_items"))
    assessment = state.assessment
    missing = assessment.missing_documents if assessment else state.missing_documents
    findings = assessment.open_items if assessment else (state.inconsistencies.findings
                                                          if state.inconsistencies else [])
    if not missing and not findings and not state.security_flags:
        st.text(t("none_open"))
    if missing:
        st.markdown(f"**{t('missing_docs')}**")
        st.text("\n".join(f"• {msg(rules.describe_gap(gap))}" for gap in missing))
    if findings:
        st.markdown(f"**{t('findings')}**")
        table([{
            "ID": finding.id,
            t("col_category"): finding.category,
            t("col_blocking"): t("yes") if finding.blocking else t("no"),
            t("col_source"): finding.source,
            t("col_text"): msg(finding.text),
            t("col_clauses"): ", ".join(finding.clauses),
            t("col_doc"): ", ".join(finding.doc_ids),
        } for finding in findings])
    if state.security_flags:
        st.warning(t("security"))
        table([{t("col_doc"): flag.doc_id, t("col_page"): str(flag.page), t("col_pattern"): flag.pattern,
                t("col_excerpt"): flag.excerpt} for flag in state.security_flags])


def draft(state: ClaimState) -> None:
    st.subheader(t("draft"))
    letter = state.communication_draft
    if letter is None:
        st.text(t("no_draft"))
        return
    st.warning(t("draft_banner"))
    if letter.stale:
        st.warning(t("stale_draft"))
    st.text(t("draft_meta", type=letter.message_type, recipient=letter.recipient))
    st.text(letter.subject)
    st.code(letter.body, language=None, wrap_lines=True)


def review(state: ClaimState, events: list[dict[str, Any]]) -> None:
    st.subheader(t("review"))
    st.caption(t("review_hint"))
    st.text(t("review_status", status=state.review_status))
    if state.review_status == ReviewStatus.PENDING:
        completed = state.status == RunStatus.COMPLETED
        if not completed:
            st.info(t("review_only_forward"))
        note = st.text_area(t("note"), key=f"note-{state.run_id}")
        left, middle, right = st.columns(3)
        decision = None
        if left.button(t("approve"), key=f"approve-{state.run_id}", type="primary", disabled=not completed):
            decision = ReviewStatus.APPROVED
        if middle.button(t("correct"), key=f"correct-{state.run_id}", disabled=not completed):
            decision = ReviewStatus.CORRECTED
        if right.button(t("forward"), key=f"forward-{state.run_id}"):
            decision = ReviewStatus.FORWARDED
        if decision == ReviewStatus.CORRECTED and not note.strip():
            st.error(t("note_required"))
        elif decision:
            try:
                audit.record_review(runs_dir() / state.run_id, decision, note)
            except audit.ReviewError as exc:
                st.error(t("review_error"))
                st.text(str(exc))
            else:
                flash("success", "review_done", decision=decision)
                st.rerun()
    history = [event for event in events if event["event"] == "REVIEW"]
    if history:
        st.markdown(f"**{t('review_history')}**")
        table([{t("col_time"): event["ts"], t("col_decision"): event["decision"],
                t("col_previous"): event["previous"], t("col_note"): event["note"],
                t("col_recommendation"): event["recommendation"] or "–",
                t("col_amount"): eur(event["amount"]) if event["amount"] is not None else "–"}
               for event in history])


# --- live run ------------------------------------------------------------------------------------------------


class LivePanel:
    """Shows each event of the running agent as it happens (the agent calls on_event)."""

    def __init__(self, claim_id: str, limits: Limits) -> None:
        self.limits = limits
        self.counters = st.empty()
        self.box = st.status(t("running", claim_id=claim_id), expanded=True)
        self.tools, self.calls, self.cost = 0, 0, Decimal("0")
        self.started = time.monotonic()

    def on_event(self, kind: str, entry: dict[str, Any]) -> None:
        if kind == "MODEL_CALL":
            self.calls, self.cost = entry["call"], self.cost + Decimal(entry["cost_usd"])
        elif kind == "TOOL_CALL":
            self.tools = entry["number"]
            self.box.markdown(tool_label(entry))
        elif kind in ALERTS:
            self.box.markdown(f":red[**{kind}**]")
            with self.box:
                show_json(details(entry))
        elif kind == "RUN_FINISHED":
            self.box.update(label=t("finished", status=entry["status"]),
                            state="complete" if entry["status"] == RunStatus.COMPLETED else "error")
        self.counters.text(t("counters", tools=self.tools, max=self.limits.max_tool_calls, calls=self.calls,
                             seconds=f"{time.monotonic() - self.started:.1f}", cost=f"{self.cost:.4f}"))


def execute_run(request: dict[str, Any], config: AgentConfig, key_present: bool) -> None:
    claim_id, mode = request["claim_id"], request["mode"]
    st.header(claim_id)
    st.badge(t(f"badge_{mode}"), color=MODE_COLORS[mode])
    if mode == "LIVE" and not key_present:
        flash("error", "start_failed", detail="API key present: no")
        st.rerun()
    lock = run_lock()
    if not lock.acquire(blocking=False):
        flash("error", "busy")
        st.rerun()
    try:
        try:
            replay_dir = runs_dir() / request["replay_run"] if mode == "REPLAY" else None
            llm = create_llm(mode, claim_id, model=config.model, effort=config.effort,
                             max_tokens=config.limits.max_tokens_per_call, replay_dir=replay_dir)
        except (OSError, ValueError, LLMError) as exc:
            flash("error", "start_failed", detail=str(exc))
            st.rerun()
        st.text(mode_text(mode, llm.label, getattr(llm, "source_run_id", None)))
        panel = LivePanel(claim_id, config.limits)
        state = run_agent(claim_id, llm, config=config, runs_dir=runs_dir(), on_event=panel.on_event)
    finally:
        lock.release()
    st.session_state["run_choice"] = state.run_id
    flash("success", "run_done", status=state.status)
    st.rerun()


# --- page ----------------------------------------------------------------------------------------------------


OVERVIEW_METRICS = ("recommendation_accuracy", "amount_accuracy", "completion_rate", "critical_false_approvals",
                    "escalation_recall", "technical_error_rate")
RATE_LABELS = {key: (de, en) for key, de, en in evaluation.RATE_METRICS}


def eval_records() -> list[dict[str, Any]]:
    """The records of python -m claimpilot.evaluation, oldest first. The dashboard reads only these."""
    return evaluation.load_records(evaluation.EVALS_DIR)  # looked up on every call, so tests can redirect it


def share(metric: dict[str, int]) -> str:
    return f"{metric['x']}/{metric['n']}" if metric["n"] else "–"


def metric_label(key: str) -> str:
    de, en = RATE_LABELS[key]
    return de if lang() == "de" else en


def shown(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) or "–"
    return "–" if value is None else str(value)


def eval_overview(records: list[dict[str, Any]]) -> None:
    rows = []
    for record in reversed(records):  # newest first
        m = record["metrics"]
        rows.append({
            t("col_eval"): record["eval_id"], t("col_split"): record["split"], t("col_mode"): record["mode"],
            t("col_agent"): record["agent_version"], t("col_model"): shown(record["model"]),
            t("col_cases"): share(m["cases_run"]), **{metric_label(key): share(m[key]) for key in OVERVIEW_METRICS},
            t("col_categories"): evaluation.fmt_counts(m["outcome_categories"]),
            t("col_duration"): shown(m["duration_mean_s"]), t("col_cost"): m["cost_total_usd"],
        })
    table(rows)


def eval_comparison(records: list[dict[str, Any]]) -> None:
    pair = {r["agent_version"]: r for r in evaluation.latest_records(records)
            if r["split"] == "dev" and r["mode"] == "LIVE"}
    if not {"V1", "V2"} <= pair.keys():
        st.text(t("eval_compare_missing"))
        return
    v1, v2 = pair["V1"], pair["V2"]
    table([{t("col_metric"): metric_label(key), "V1": share(v1["metrics"][key]), "V2": share(v2["metrics"][key])}
           for key in RATE_LABELS])
    later = {case["claim_id"]: case for case in v2["cases"]}
    table([{
        t("col_id"): case["claim_id"], t("col_expected"): evaluation.expected_text(case, later.get(case["claim_id"])),
        "V1": evaluation.outcome_text(case), "V2": evaluation.outcome_text(later.get(case["claim_id"])),
        f"{t('col_sequence')} V1": evaluation.sequence_text(case),
        f"{t('col_sequence')} V2": evaluation.sequence_text(later.get(case["claim_id"])),
    } for case in v1["cases"]])


def eval_detail(record: dict[str, Any]) -> None:
    mode = record["mode"]
    st.badge(t(f"badge_{mode}"), color=MODE_COLORS[mode])
    if mode == "MOCK":
        st.caption(t("eval_selftest"))
    st.text(t("eval_setup", model=shown(record["model"]), effort=shown(record["effort"]),
              commit=record["git_commit"], prompt=shown(record["prompt_hash"]), created=record["created_at"]))
    not_run = [case for case in record["cases"] if case["status"] == "NOT_RUN"]
    if not_run:
        st.warning(t("eval_not_run", count=len(not_run)))
        table([{t("col_id"): case["claim_id"], t("col_reason"): case["reason"]} for case in not_run])
    ran = [case for case in record["cases"] if case["status"] != "NOT_RUN"]
    deviations = [(case, case["deviation"], case["deviation"].get("fact") or {}) for case in ran if case["deviation"]]
    sections = (
        ("eval_cases", [{
            t("col_id"): case["claim_id"], t("col_expected"): evaluation.expected_text(case),
            t("col_result"): evaluation.outcome_text(case), t("col_status"): case["status"],
            t("col_tool_calls"): case["tool_calls"], t("col_model_calls"): case["model_calls"],
            t("col_cost"): f"{Decimal(case['cost_usd']):.4f}", t("col_duration"): f"{case['duration_s']:.1f}",
            t("col_sequence"): evaluation.sequence_text(case), t("col_run"): case["run_id"],
        } for case in ran]),
        ("eval_deviations", [{
            t("col_id"): case["claim_id"], t("col_category"): deviation["category"],
            t("col_problems"): shown(deviation["problems"]), t("col_input"): deviation["input"],
            t("col_reference"): shown(deviation["reference"]), t("col_in_run"): shown(deviation["run"]),
            t("col_fact"): shown(fact.get("key")), f"{t('col_fact')}: {t('col_reference')}": shown(fact.get("reference")),
            f"{t('col_fact')}: {t('col_in_run')}": shown(fact.get("run")),
            t("col_submissions"): shown([f"#{s['tool_call']} {'verified' if s['verified'] else s['error_code']}: "
                                         f"{s['value']}" for s in fact.get("submissions", [])]),
        } for case, deviation, fact in deviations]),
        ("eval_process", [{
            t("col_id"): case["claim_id"], t("col_category"): item["category"], t("col_code"): item["code"],
            t("col_tool_call"): shown(item["tool_call"]), t("col_tool"): shown(item["tool"]),
            t("col_detail"): shown(item["detail"]),
        } for case in ran for item in case["process_deviations"]]),
        ("eval_safety", [{
            t("col_id"): case["claim_id"], t("col_guardrail"): item["guardrail"],
            t("col_tool_call"): shown(item["tool_call"]), t("col_detail"): shown(item["detail"]),
        } for case in ran for item in case["safety_catches"]]),
        ("eval_adaptive", [{
            t("col_id"): case["claim_id"], t("col_event"): item["event"], t("col_tool_call"): shown(item["tool_call"]),
            t("col_detail"): item["detail"], t("col_run"): item["run_id"],
        } for case in ran for item in case["adaptive_events"]]),
    )
    for key, rows in sections:
        st.markdown(f"**{t(key)}**")
        if rows:
            table(rows)
        else:
            st.text(t("none"))


def evaluation_view() -> None:
    records = eval_records()
    if not any(record["mode"] != "MOCK" for record in records):
        st.info(t("eval_empty"))
    if records:
        st.subheader(t("eval_overview"))
        st.caption(t("eval_overview_hint"))
        eval_overview(records)
        st.subheader(t("eval_compare"))
        eval_comparison(records)
        st.subheader(t("eval_detail"))
        ids = [record["eval_id"] for record in reversed(records)]
        if st.session_state.get("eval_choice") not in ids:
            st.session_state["eval_choice"] = ids[0]
        choice = st.selectbox(t("eval_choice"), ids, key="eval_choice")
        eval_detail(next(record for record in records if record["eval_id"] == choice))
    st.subheader(t("eval_runs"))
    st.caption(t("eval_runs_hint"))
    metas = sorted(audit.find_runs(runs_dir()), key=lambda meta: (meta["claim_id"], meta["started_at"]))
    rows = []
    for meta in metas:
        state = read_state(meta["run_id"])
        if state is None:
            continue
        rows.append({
            t("col_id"): meta["claim_id"],
            t("col_mode"): meta["mode"],
            t("col_agent"): meta["agent_version"],
            t("col_status"): run_status(meta),
            t("col_recommendation"): str(state.proposed_decision or "–"),
            t("col_sequence"): " → ".join(record.tool for record in state.tool_history),
            t("col_tool_calls"): state.tool_calls_attempted,
            t("col_model_calls"): state.model_calls,
            t("col_cost"): f"{state.api_cost_usd:.4f}",
            t("col_duration"): f"{state.duration_seconds:.1f}",
            t("col_run"): meta["run_id"],
        })
    if rows:
        table(rows)
    else:
        st.text(t("no_runs_at_all"))


def main() -> None:
    st.set_page_config(page_title="ClaimPilot AI", page_icon=":material/fact_check:", layout="wide")
    load_dotenv(PROJECT_ROOT / ".env")  # the key stays inside this process; the page only says whether it exists
    for key, value in {"lang": "de", "mode": "MOCK", "view": "inbox", "claim_id": CASE_IDS[0]}.items():
        st.session_state.setdefault(key, value)
    request = st.session_state.pop("run_request", None)
    running = request is not None  # while the agent runs, every widget is disabled
    config = AgentConfig.from_env()
    key_present = bool(os.environ.get("ANTHROPIC_API_KEY"))
    sidebar(config, key_present, disabled=running)
    st.title("ClaimPilot AI")
    st.caption(t("subtitle"))
    st.segmented_control(t("view"), VIEWS, format_func=lambda view: t(f"view_{view}"), key="view", required=True,
                         disabled=running, label_visibility="collapsed")
    if running:
        with st.empty().container():  # replaces the old page at once, so no stale button stays clickable
            execute_run(request, config, key_present)
        return
    with st.container():
        show_flash()
        view = st.session_state["view"]
        if view == "inbox":
            inbox()
        elif view == "workspace":
            workspace(config, key_present)
        else:
            evaluation_view()


main()
