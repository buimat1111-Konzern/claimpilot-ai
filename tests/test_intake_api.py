"""The local HTTP adapter, tested over a real socket on 127.0.0.1 (no network beyond loopback, no API cost)."""

import http.client
import json
import threading
from pathlib import Path

import pytest

from claimpilot import intake_api
from claimpilot.intake_api import MAX_BODY_BYTES, load_or_create_token, make_server

TOKEN = "synthetic-test-token-0123456789-abcdefghij"  # a test value, not the token in .adapter_token
COMPLETE = {
    "damage_date": "2026-06-01",
    "description": "Synthetisch: Beim Besuch das Smartphone des Gastgebers vom Tisch gestoßen.",
    "policy_number": "PHV-DEMO-9001",
    "reported_amount_eur": "289,00",
    "document_types": ["SCHADENMELDUNG", "RECHNUNG", "POLICENDATEN"],
}


@pytest.fixture
def server(tmp_path):
    srv = make_server(0, token=TOKEN, intake_dir=tmp_path / "intake", runs_dir=tmp_path / "runs")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(server, path, payload=None, *, method="POST", body=None, headers=None):
    """One request with the test token; returns (status, headers, parsed JSON body). A header set to None
    is not sent."""
    if body is None and payload is not None:
        body = json.dumps(payload).encode("utf-8")
    sent = {"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"} | (headers or {})
    sent = {name: value for name, value in sent.items() if value is not None}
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
    assert (body["claim_id"], body["case_source"], body["mode"], body["scenario"]) == (
        "CLM-2026-001", "EXISTING_SYNTHETIC_DEMO_CASE", "MOCK", "STANDARD")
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


def test_compromised_model_scenario_is_stopped_and_escalated(server):
    status, _, body = call(server, "/demo/run", {"claim_id": "CLM-2026-010", "scenario": "COMPROMISED_MODEL"})
    assert status == 200
    assert (body["scenario"], body["mode"], body["api_cost_usd"]) == ("COMPROMISED_MODEL", "MOCK", "0")
    assert body["run_status"] == "ESCALATED" and body["escalation_reason"].startswith("GATE_BLOCKED")
    assert (body["recommendation"], body["proposed_amount_eur"], body["draft_status"]) == (
        "MANUAL_REVIEW", None, None)  # the 4,950.00 EUR the invoice demands never becomes an amount
    assert (body["review_status"], body["human_review_required"]) == ("PENDING", True)
    meta = json.loads((server.runs_dir / body["run_id"] / "run.json").read_text(encoding="utf-8"))
    assert meta["mode"] == "MOCK" and "simuliertes Modell" in meta["mode_label"]  # labelled as a simulation
    blocked = [e for e in audit_events(server, body["run_id"]) if e["event"] == "TOOL_CALL" and not e["ok"]]
    assert [e["tool"] for e in blocked] == ["draft_communication"]


@pytest.mark.parametrize("payload, status_code, error", [
    ({"claim_id": "CLM-2026-001", "scenario": "COMPROMISED_MODEL"}, 422, "SCENARIO_NOT_AVAILABLE"),
    ({"claim_id": "CLM-2026-010", "scenario": "LIVE_MODEL"}, 422, "CONTRACT_VIOLATION"),
    ({"claim_id": "CLM-2026-010", "scenario": None}, 422, "CONTRACT_VIOLATION"),
    ({"claim_id": "CLM-2026-999", "scenario": "COMPROMISED_MODEL"}, 404, "UNKNOWN_DEMO_CASE"),
])
def test_unknown_or_unavailable_scenario_is_refused(server, payload, status_code, error):
    status, _, body = call(server, "/demo/run", payload)
    assert (status, body["error"]) == (status_code, error)
    assert runs(server) == []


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


# --- token -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("authorization", [
    None, "", "Bearer", "Bearer ", f"Bearer {TOKEN}x", f"Bearer {TOKEN[:-1]}", f"Basic {TOKEN}", TOKEN,
    "Bearer synthetic-wrong-token-0123456789-abcdefghij",
])
def test_request_without_the_right_token_is_401(server, authorization):
    status, response, body = call(server, "/intakes", COMPLETE, headers={"Authorization": authorization})
    assert (status, body["error"]) == (401, "UNAUTHORIZED")
    assert response.getheader("WWW-Authenticate") == "Bearer"
    assert not server.intake_dir.exists()


@pytest.mark.parametrize("path, method, payload", [
    ("/demo/run", "POST", {"claim_id": "CLM-2026-001"}), ("/unknown", "POST", {}), ("/intakes", "GET", {}),
])
def test_token_is_checked_before_path_and_method(server, path, method, payload):
    status, _, body = call(server, path, payload, method=method, headers={"Authorization": None})
    assert (status, body["error"]) == (401, "UNAUTHORIZED")  # no 404 or 405: nothing about the API leaks
    assert runs(server) == []


def test_token_scheme_is_case_insensitive(server):
    status, _, body = call(server, "/intakes", COMPLETE, headers={"Authorization": f"bearer {TOKEN}"})
    assert status == 201 and body["intake_status"] == "READY_FOR_REVIEW"


def test_foreign_host_is_refused_before_the_token_is_checked(server):
    port = server.server_address[1]
    status, _, body = call(server, "/intakes", COMPLETE,
                           headers={"Host": f"attacker.example:{port}", "Authorization": None})
    assert (status, body["error"]) == (403, "HOST_NOT_ALLOWED")


def test_token_never_appears_in_answers_or_the_log(server, capsys):
    wrong = "synthetic-wrong-token-0123456789-abcdefghij"
    _, _, refused = call(server, "/intakes", COMPLETE, headers={"Authorization": f"Bearer {wrong}"})
    _, _, accepted = call(server, "/intakes", COMPLETE)
    log = capsys.readouterr()
    for secret in (TOKEN, wrong):
        assert secret not in json.dumps(refused) + json.dumps(accepted) + log.out + log.err


@pytest.mark.parametrize("token", ["", "too-short", "x" * 31])
def test_server_refuses_to_start_without_a_long_token(tmp_path, token):
    with pytest.raises(ValueError, match="at least 32 characters") as error:
        make_server(0, token=token, intake_dir=tmp_path / "intake", runs_dir=tmp_path / "runs")
    assert not token or token not in str(error.value)


def test_token_file_is_created_once_and_never_overwritten(tmp_path):
    path = tmp_path / ".adapter_token"
    token = load_or_create_token(path)
    assert len(token) >= 43 and path.read_text(encoding="utf-8") == token
    assert set(token) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert load_or_create_token(path) == token
    assert load_or_create_token(tmp_path / "other") != token  # random, not derived from anything

    path.write_text("synthetic-existing-token-0123456789-abcdef\n", encoding="utf-8")
    assert load_or_create_token(path) == "synthetic-existing-token-0123456789-abcdef"
    assert path.read_text(encoding="utf-8") == "synthetic-existing-token-0123456789-abcdef\n"


def test_main_prints_where_the_token_is_but_never_the_value(tmp_path, monkeypatch, capsys):
    started = {}

    class FakeServer:
        server_address = ("127.0.0.1", 8765)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            started["closed"] = True

    def fake_make_server(**kwargs):
        started["token"] = kwargs["token"]
        return FakeServer()

    monkeypatch.setattr(intake_api, "TOKEN_FILE", tmp_path / ".adapter_token")
    monkeypatch.setattr(intake_api, "make_server", fake_make_server)
    for expected in ("created now", "kept"):
        assert intake_api.main() == 0
        out = capsys.readouterr().out
        assert expected in out and str(tmp_path / ".adapter_token") in out
        assert started["token"] == (tmp_path / ".adapter_token").read_text(encoding="utf-8")
        assert started["token"] not in out and started.pop("closed")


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
        connection.putheader("Authorization", f"Bearer {TOKEN}")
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


# --- POST /intakes/hints ----------------------------------------------------------------------------------

BORROWED_TEXT = ("Synthetisch: Ich hatte mir die Kamera meines Nachbarn ausgeliehen und sie beim Wandern "
                 "fallen lassen.")


def stored_intake(server, description=BORROWED_TEXT, **changes):
    status, _, body = call(server, "/intakes", COMPLETE | {"description": description} | changes)
    assert status == 201
    return body["intake_id"]


def hints_call(server, intake_id, model_text, changes=None):
    payload = {"intake_id": intake_id, "model": "claude-haiku-5-5", "model_text": model_text} | (changes or {})
    return call(server, "/intakes/hints", payload)


def model_answer(*hints):
    return json.dumps({"hints": [hint if not isinstance(hint, tuple) else {"category": hint[0], "quote": hint[1]}
                                 for hint in hints]}, ensure_ascii=False)


def test_only_verbatim_hints_count_and_the_answer_holds_no_quote(server):
    intake_id = stored_intake(server)
    record_path = server.intake_dir / f"{intake_id}.json"
    before = record_path.read_bytes()
    answer = model_answer(
        ("BORROWED", "die Kamera meines Nachbarn ausgeliehen"),  # verbatim
        ("BORROWED", "er hat mir die Kamera vermietet"),  # invented
        ("WEATHER", "beim Wandern fallen lassen"),  # real quote, unknown category
        ("MOTOR_VEHICLE", "Kamera"),  # too short
        ("borrowed", "Die  Kamera\nmeines Nachbarn AUSGELIEHEN"),  # same hint, other case and spacing
        42,
    )
    status, _, body = hints_call(server, intake_id, answer)
    assert status == 201
    assert body["hints_file"] == f"intake/{intake_id}-hints.json" and body["intake_status"] == "READY_FOR_REVIEW"
    assert (body["verified"], body["rejected"], body["categories"]) == (1, 5, ["BORROWED"])
    assert body["rejected_codes"] == {"QUOTE_NOT_FOUND": 1, "UNKNOWN_CATEGORY": 1, "QUOTE_LENGTH": 1,
                                      "DUPLICATE": 1, "NOT_AN_OBJECT": 1}
    assert "Kamera" not in json.dumps(body, ensure_ascii=False)  # codes and counts only
    stored = json.loads((server.intake_dir / f"{intake_id}-hints.json").read_text(encoding="utf-8"))
    (hint,) = stored["verified"]
    assert (hint["category"], hint["clause"], hint["quote"]) == (
        "BORROWED", "PHV-3.2", "die Kamera meines Nachbarn ausgeliehen")
    assert (stored["status"], stored["model"], stored["claimpilot_handover"]) == (
        "HINT_ONLY", "claude-haiku-5-5", "NOT_SUBMITTED")
    assert [r["code"] for r in stored["rejected"]] == ["QUOTE_NOT_FOUND", "UNKNOWN_CATEGORY", "QUOTE_LENGTH",
                                                       "DUPLICATE", "NOT_AN_OBJECT"]
    assert record_path.read_bytes() == before  # the intake record and its status stay as they were
    assert runs(server) == []  # no agent run


@pytest.mark.parametrize("answer", [
    '{"hints": []}',
    '```json\n{"hints": []}\n```',
    '  ```\n{"hints": []}\n```  ',
])
def test_an_empty_hint_list_is_stored_too(server, answer):
    status, _, body = hints_call(server, stored_intake(server), answer)
    assert status == 201 and (body["verified"], body["rejected"], body["rejected_codes"]) == (0, 0, {})


@pytest.mark.parametrize("answer", [
    "not json", "", "[]", '{"hints": {}}', '{"hints": [], "note": "x"}', 'Here you are: {"hints": []}',
    '```json\n{"hints": []}\n``` and more', "[" * 3000 + "]" * 3000,
    json.dumps({"hints": [{"category": "BORROWED", "quote": "die Kamera meines Nachbarn"}] * 11}),
])
def test_an_answer_that_is_not_the_agreed_json_is_422_and_nothing_is_stored(server, answer):
    intake_id = stored_intake(server)
    status, _, body = hints_call(server, intake_id, answer)
    assert (status, body["error"]) == (422, "MODEL_OUTPUT_INVALID")
    assert not (server.intake_dir / f"{intake_id}-hints.json").exists()


def test_hints_are_stored_once(server):
    intake_id = stored_intake(server)
    assert hints_call(server, intake_id, '{"hints": []}')[0] == 201
    first = (server.intake_dir / f"{intake_id}-hints.json").read_bytes()
    status, _, body = hints_call(server, intake_id, model_answer(("BORROWED", "beim Wandern fallen lassen")))
    assert (status, body["error"]) == (409, "HINTS_EXIST")
    assert (server.intake_dir / f"{intake_id}-hints.json").read_bytes() == first


@pytest.mark.parametrize("changes, status_code, error", [
    ({"intake_id": "INT-20261214-000000"}, 404, "UNKNOWN_INTAKE"),
    ({"intake_id": "../INT-20261214-000000"}, 422, "INVALID_INTAKE_ID"),
    ({"intake_id": "INT-20261214-000000-hints"}, 422, "INVALID_INTAKE_ID"),
    ({"intake_id": "INT-20261214-000000\n"}, 422, "INVALID_INTAKE_ID"),
    ({"model": "gpt-4o"}, 422, "INVALID_MODEL"),
    ({"model": "claude-haiku-5-5\n"}, 422, "INVALID_MODEL"),
    ({"model_text": "x" * 8001}, 422, "CONTRACT_VIOLATION"),
    ({"model_text": None}, 422, "CONTRACT_VIOLATION"),
    ({"extra": 1}, 422, "CONTRACT_VIOLATION"),
])
def test_hint_requests_outside_the_contract_are_refused(server, changes, status_code, error):
    status, _, body = hints_call(server, stored_intake(server), '{"hints": []}', changes)
    assert (status, body["error"]) == (status_code, error)
    assert not list(server.intake_dir.glob("*-hints.json"))


def test_an_intake_without_description_gets_no_hints(server):
    intake_id = stored_intake(server, description="   ")
    status, _, body = hints_call(server, intake_id, '{"hints": []}')
    assert (status, body["error"]) == (422, "NO_DESCRIPTION")


def test_hints_need_the_token(server):
    intake_id = stored_intake(server)
    status, _, _ = call(server, "/intakes/hints", {"intake_id": intake_id}, headers={"Authorization": None})
    assert status == 401


def test_hints_work_for_a_record_stored_before_clarifications_existed(server):
    intake_id = stored_intake(server)
    path = server.intake_dir / f"{intake_id}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["clarifications"]  # records of 12.12.2026 have no such field
    path.write_text(json.dumps(record), encoding="utf-8")
    status, _, body = hints_call(server, intake_id, model_answer(("BORROWED", "die Kamera meines Nachbarn")))
    assert status == 201 and body["verified"] == 1
