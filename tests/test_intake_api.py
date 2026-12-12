"""The local HTTP adapter, tested over a real socket on 127.0.0.1 (no network beyond loopback, no API cost)."""

import http.client
import json
import threading
from pathlib import Path

import pytest

from claimpilot import intake_api
from claimpilot.intake_api import MAX_BODY_BYTES, make_server

COMPLETE = {
    "damage_date": "2026-06-01",
    "description": "Synthetisch: Beim Besuch das Smartphone des Gastgebers vom Tisch gestoßen.",
    "policy_number": "PHV-DEMO-9001",
    "reported_amount_eur": "289,00",
    "document_types": ["SCHADENMELDUNG", "RECHNUNG", "POLICENDATEN"],
}


@pytest.fixture
def server(tmp_path):
    srv = make_server(0, intake_dir=tmp_path / "intake", runs_dir=tmp_path / "runs")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(server, path, payload=None, *, method="POST", body=None, headers=None):
    """One request; returns (status, headers, parsed JSON body)."""
    if body is None and payload is not None:
        body = json.dumps(payload).encode("utf-8")
    sent = {"Content-Type": "application/json"} | (headers or {})
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
    try:
        connection.request(method, path, body=body, headers=sent)
        response = connection.getresponse()
        raw = response.read()
        return response.status, response, (json.loads(raw) if raw else None)
    finally:
        connection.close()


def runs(server):
    return sorted(p.name for p in server.runs_dir.iterdir()) if server.runs_dir.exists() else []


def audit_events(server, run_id):
    lines = (server.runs_dir / run_id / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


# --- POST /intakes ----------------------------------------------------------------------------------


def test_ready_intake_is_stored_and_returned_with_201(server):
    status, response, body = call(server, "/intakes", COMPLETE)
    assert status == 201
    assert response.getheader("Content-Type") == "application/json; charset=utf-8"
    assert response.getheader("Access-Control-Allow-Origin") is None  # no browser page may read it
    assert body["intake_status"] == "READY_FOR_REVIEW"
    assert (body["document_check_status"], body["claimpilot_handover"]) == ("DECLARED_ONLY", "NOT_SUBMITTED")
    assert body["record_file"] == f"intake/{body['intake_id']}.json"
    stored = json.loads((server.intake_dir / f"{body['intake_id']}.json").read_text(encoding="utf-8"))
    assert stored["normalized"]["reported_amount_eur"] == "289.00"
    assert stored["follow_up_draft"] is None


@pytest.mark.parametrize("changes, status_text", [
    ({"reported_amount_eur": "abc"}, "INVALID"),
    ({"document_types": ["SCHADENMELDUNG", "KAUFBELEG", "POLICENDATEN"]}, "INCOMPLETE"),
])
def test_invalid_and_incomplete_are_business_results_not_http_errors(server, changes, status_text):
    status, _, body = call(server, "/intakes", COMPLETE | changes)
    assert status == 201  # n8n routes on intake_status; an HTTP error would end in the error branch instead
    assert body["intake_status"] == status_text
    assert (server.intake_dir / f"{body['intake_id']}.json").exists()
    if status_text == "INCOMPLETE":
        assert body["missing_document_categories"] == ["RECHNUNG"]
        assert body["follow_up_draft"]["status"] == "DRAFT_NOT_SENT"


def test_new_intakes_never_start_the_agent(server, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("an intake record must never reach the agent")

    monkeypatch.setattr(intake_api, "run_agent", forbidden)
    for payload in (COMPLETE, COMPLETE | {"policy_number": ""}, COMPLETE | {"damage_date": "gestern"}):
        status, _, body = call(server, "/intakes", payload)
        assert status == 201 and body["claimpilot_handover"] == "NOT_SUBMITTED"
    assert runs(server) == []
    assert len(list(server.intake_dir.iterdir())) == 3


def test_intake_contract_rejects_unknown_fields(server):
    status, _, body = call(server, "/intakes", COMPLETE | {"submittedAt": "2026-12-11T10:00:00", "formMode": "test"})
    assert status == 422 and body["error"] == "CONTRACT_VIOLATION"
    assert sorted(d["loc"][0] for d in body["details"]) == ["formMode", "submittedAt"]
    assert "2026-12-11T10:00:00" not in json.dumps(body)  # the input is not echoed
    assert not server.intake_dir.exists()  # nothing stored


# --- POST /demo/run -----------------------------------------------------------------------------------


def test_mock_demo_runs_the_real_agent_loop(server):
    status, _, body = call(server, "/demo/run", {"claim_id": "CLM-2026-001"})
    assert status == 200
    assert (body["claim_id"], body["case_source"], body["mode"]) == (
        "CLM-2026-001", "EXISTING_SYNTHETIC_DEMO_CASE", "MOCK")
    assert (body["run_status"], body["recommendation"], body["proposed_amount_eur"]) == (
        "COMPLETED", "RECOMMEND_APPROVAL", "189.00")
    assert (body["review_status"], body["human_review_required"], body["draft_status"]) == (
        "PENDING", True, "DRAFT_NOT_SENT")
    assert body["api_cost_usd"] == "0"
    assert body["audit_trail"] == f"runs/{body['run_id']}/"
    assert "nichts gezahlt" in body["notice"]["de"]
    assert runs(server) == [body["run_id"]]
    events = audit_events(server, body["run_id"])
    tool_calls = [e for e in events if e["event"] == "TOOL_CALL"]
    assert events[0]["event"] == "RUN_STARTED" and events[-1]["event"] == "RUN_FINISHED"
    assert len(tool_calls) == body["tool_calls"] >= 5 and all(e["ok"] for e in tool_calls)
    assert {e["tool"] for e in tool_calls} >= {"read_documents", "check_coverage", "assess_claim"}
    assert (server.runs_dir / body["run_id"] / "state.json").exists()


def test_mock_demo_reports_an_open_amount_as_null(server):
    status, _, body = call(server, "/demo/run", {"claim_id": "CLM-2026-010"})
    assert status == 200
    assert (body["run_status"], body["recommendation"], body["proposed_amount_eur"]) == (
        "COMPLETED", "MANUAL_REVIEW", None)


@pytest.mark.parametrize("payload", [
    {"claim_id": "CLM-2026-001", "mode": "LIVE"},
    {"claim_id": "CLM-2026-001", "mode": "REPLAY", "replay_run": "20261210-125552-CLM-2026-001-live-adbb"},
    {"claim_id": "CLM-2026-001", "llm": "claude-opus-5-5"},
])
def test_live_or_replay_cannot_be_requested(server, payload):
    status, _, body = call(server, "/demo/run", payload)
    assert status == 422 and body["error"] == "CONTRACT_VIOLATION"
    assert runs(server) == []


@pytest.mark.parametrize("claim_id, status_code, error", [
    ("CLM-1", 422, "INVALID_CLAIM_ID"),
    ("../../data/cases/CLM-2026-001", 422, "INVALID_CLAIM_ID"),
    ("clm-2026-001", 422, "INVALID_CLAIM_ID"),
    ("CLM-2026-999", 404, "UNKNOWN_DEMO_CASE"),
])
def test_invalid_or_unknown_demo_case_is_refused(server, claim_id, status_code, error):
    status, _, body = call(server, "/demo/run", {"claim_id": claim_id})
    assert (status, body["error"]) == (status_code, error)
    assert runs(server) == []


def test_demo_claim_id_must_be_a_string(server):
    status, _, body = call(server, "/demo/run", {"claim_id": 1})
    assert (status, body["error"]) == (422, "CONTRACT_VIOLATION")


# --- protocol ---------------------------------------------------------------------------------------


def test_server_listens_on_loopback_only(server):
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("path, method, status_code", [
    ("/unknown", "POST", 404), ("/intakes?x=1", "POST", 404), ("/intakes", "GET", 405), ("/demo/run", "PUT", 405),
    ("/unknown", "GET", 404),
])
def test_unknown_paths_and_methods(server, path, method, status_code):
    status, response, _ = call(server, path, {}, method=method)
    assert status == status_code
    if status_code == 405:
        assert response.getheader("Allow") == "POST"


def test_wrong_content_type_is_refused(server):
    # text/plain is what a foreign web page could send without asking the browser first
    status, _, body = call(server, "/intakes", COMPLETE, headers={"Content-Type": "text/plain"})
    assert (status, body["error"]) == (415, "UNSUPPORTED_MEDIA_TYPE")


@pytest.mark.parametrize("raw", [b"{not json", b"", "{\"damage_date\": \"\xe4\"}".encode("latin-1")])
def test_malformed_body_is_400(server, raw):
    status, _, body = call(server, "/intakes", body=raw)
    assert (status, body["error"]) == (400, "MALFORMED_JSON")


def test_json_that_is_not_an_object_is_a_contract_violation(server):
    status, _, body = call(server, "/intakes", ["SCHADENMELDUNG"])
    assert (status, body["error"]) == (422, "CONTRACT_VIOLATION")


def test_missing_content_length_is_411(server):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    try:
        connection.putrequest("POST", "/intakes")
        connection.putheader("Content-Type", "application/json")
        connection.endheaders()
        response = connection.getresponse()
        assert (response.status, json.loads(response.read())["error"]) == (411, "LENGTH_REQUIRED")
    finally:
        connection.close()


def test_oversized_body_is_413(server):
    payload = COMPLETE | {"description": "x" * MAX_BODY_BYTES}
    status, _, body = call(server, "/intakes", payload)
    assert (status, body["error"]) == (413, "BODY_TOO_LARGE")
    assert not server.intake_dir.exists()


def test_foreign_host_header_is_refused(server):
    port = server.server_address[1]
    status, _, body = call(server, "/intakes", COMPLETE, headers={"Host": f"attacker.example:{port}"})
    assert (status, body["error"]) == (403, "HOST_NOT_ALLOWED")
    status, _, _ = call(server, "/intakes", COMPLETE, headers={"Host": f"localhost:{port}"})
    assert status == 201


def test_internal_error_reveals_no_details(server, monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(intake_api, "validate_intake", broken)
    status, _, body = call(server, "/intakes", COMPLETE)
    assert (status, body["error"]) == (500, "INTERNAL_ERROR")
    assert "secret" not in json.dumps(body)
    assert "secret internal detail" in capsys.readouterr().err  # only on the local console


def test_adapter_never_loads_the_env_file():
    assert "dotenv" not in Path(intake_api.__file__).read_text(encoding="utf-8")
