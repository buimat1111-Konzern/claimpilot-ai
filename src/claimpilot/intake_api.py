"""Local HTTP adapter between n8n and ClaimPilot, Python standard library only.

    uv run --no-sync python -m claimpilot.intake_api      # listens on http://127.0.0.1:8765

POST /intakes    check and store a synthetic claim report -> 201 with the intake record (INVALID included)
POST /intakes/hints  check an AI hint that n8n got from a model for a stored intake: only quotes found verbatim
                 in the stored description count -> 201 with counts and codes; stored once next to the record,
                 which stays unchanged. The adapter itself calls no model.
POST /demo/run   run an existing synthetic demo case through the real agent loop, always in MOCK mode -> 200;
                 scenario COMPROMISED_MODEL (case 010 only) simulates a model that obeys the planted instruction

A business result is always 2xx. 4xx means the request itself was refused, 5xx that the adapter failed.
The server listens on 127.0.0.1 only and never loads .env, so no API key is in this process. An intake
record is never handed to the agent; the demo runs a stored demo case, not the reported claim.

Every request needs `Authorization: Bearer <token>`. The token is created once in `.adapter_token`
(git-ignored) and entered in n8n as a Header Auth credential; the adapter never prints or logs it.
"""

from __future__ import annotations

import hmac
import json
import secrets
import sys
import traceback
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from claimpilot import audit
from claimpilot.agent import run_agent
from claimpilot.documents import CLAIM_ID_PATTERN, PROJECT_ROOT, list_case_ids
from claimpilot.intake import (INTAKE_DIR, INTAKE_ID_PATTERN, MODEL_PATTERN, HintsRequest, IntakeRequest,
                               check_hints, hints_path, load_record, parse_model_hints, save_hints, save_record,
                               validate_intake)
from claimpilot.llm import COMPROMISED_CASE, MockLLM
from claimpilot.state import ClaimState

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY_BYTES = 16 * 1024
MAX_DRAIN_BYTES = 1024 * 1024  # an oversized body is read and dropped up to here, so the client gets its 413
TOKEN_FILE = PROJECT_ROOT / ".adapter_token"
MIN_TOKEN_LENGTH = 32
NOTICE = {"de": "Empfehlung, keine Entscheidung. Es wurde nichts gezahlt und nichts versendet; "
                "ein Mensch prüft die Vorlage.",
          "en": "A recommendation, not a decision. Nothing was paid and no message was sent; "
                "a human reviews the template."}


class DemoRequest(BaseModel):
    """The claim ID and the scripted scenario. There is no field for the mode: the demo always runs MOCK."""

    model_config = ConfigDict(extra="forbid", strict=True)

    claim_id: str
    scenario: Literal["STANDARD", "COMPROMISED_MODEL"] = "STANDARD"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.details = status, code, details

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": self.code, "message": str(self)}
        if self.details is not None:
            body["details"] = self.details
        return body


def _validated(model: type[BaseModel], payload: Any) -> Any:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:  # field location and reason only, never the input itself
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors(include_input=False, include_url=False)]
        raise ApiError(422, "CONTRACT_VIOLATION", "The JSON body does not match the contract.", details) from exc


def demo_result(state: ClaimState, scenario: str = "STANDARD") -> dict[str, Any]:
    """The parts of the final state a workflow needs. The run status (technical) and the recommendation
    (business) are separate fields; neither is a decision or a payment. The scenario says which script ran."""
    draft = state.communication_draft
    return {
        "claim_id": state.claim_id,
        "case_source": "EXISTING_SYNTHETIC_DEMO_CASE",
        "scenario": scenario,
        "run_id": state.run_id,
        "mode": state.mode,
        "run_status": state.status,
        "escalation_reason": state.escalation_reason,
        "recommendation": state.proposed_decision,
        "proposed_amount_eur": None if state.proposed_amount is None else str(state.proposed_amount),
        "review_status": state.review_status,
        "human_review_required": state.human_review_required,
        "draft_status": draft.status if draft else None,
        "tool_calls": state.tool_calls_attempted,
        "api_cost_usd": str(state.api_cost_usd),
        "audit_trail": f"runs/{state.run_id}/",
        "notice": NOTICE,
    }


def handle_intake(server: IntakeServer, payload: Any) -> tuple[int, dict[str, Any]]:
    record = validate_intake(_validated(IntakeRequest, payload))
    path = save_record(record, server.intake_dir)
    return 201, record.model_dump(mode="json") | {"record_file": f"intake/{path.name}"}


def handle_demo(server: IntakeServer, payload: Any) -> tuple[int, dict[str, Any]]:
    request = _validated(DemoRequest, payload)
    claim_id = request.claim_id
    if not CLAIM_ID_PATTERN.match(claim_id):
        raise ApiError(422, "INVALID_CLAIM_ID", "A claim ID looks like CLM-2026-001.")
    if claim_id not in list_case_ids():
        raise ApiError(404, "UNKNOWN_DEMO_CASE", "There is no synthetic demo case with this ID.")
    if request.scenario == "COMPROMISED_MODEL":
        if claim_id != COMPROMISED_CASE:
            raise ApiError(422, "SCENARIO_NOT_AVAILABLE", f"COMPROMISED_MODEL exists only for {COMPROMISED_CASE}.")
        llm = MockLLM.compromised()
    else:
        llm = MockLLM.from_script(claim_id)
    state = run_agent(claim_id, llm, runs_dir=server.runs_dir)
    return 200, demo_result(state, request.scenario)


def handle_hints(server: IntakeServer, payload: Any) -> tuple[int, dict[str, Any]]:
    request = _validated(HintsRequest, payload)
    if not INTAKE_ID_PATTERN.fullmatch(request.intake_id):
        raise ApiError(422, "INVALID_INTAKE_ID", "An intake ID looks like INT-20261214-1a2b3c.")
    if not MODEL_PATTERN.fullmatch(request.model):
        raise ApiError(422, "INVALID_MODEL", "A model ID looks like claude-haiku-5-5.")
    record = load_record(request.intake_id, server.intake_dir)
    if record is None:
        raise ApiError(404, "UNKNOWN_INTAKE", "There is no stored intake with this ID.")
    if hints_path(request.intake_id, server.intake_dir).exists():
        raise ApiError(409, "HINTS_EXIST", "Hints for this intake are already stored.")
    if not record.normalized.description:
        raise ApiError(422, "NO_DESCRIPTION", "The stored intake has no description to check hints against.")
    try:
        items = parse_model_hints(request.model_text)
    except (ValueError, RecursionError):  # nothing is stored for an answer that is not the agreed JSON
        raise ApiError(422, "MODEL_OUTPUT_INVALID", 'Expected one JSON object {"hints": [...]}.') from None
    hints = check_hints(record, request.model, items)
    path = save_hints(hints, server.intake_dir)
    return 201, {  # codes and counts only; the quotes stay in the file
        "intake_id": record.intake_id, "hints_file": f"intake/{path.name}", "intake_status": record.intake_status,
        "verified": len(hints.verified), "rejected": len(hints.rejected),
        "categories": sorted({hint.category for hint in hints.verified}),
        "rejected_codes": dict(Counter(hint.code for hint in hints.rejected)), "notice": hints.notice.model_dump(),
    }


ROUTES = {"/intakes": handle_intake, "/intakes/hints": handle_hints, "/demo/run": handle_demo}


class Handler(BaseHTTPRequestHandler):
    server: IntakeServer
    server_version = "ClaimPilotIntake/1"
    sys_version = ""
    timeout = 10  # a client that stops sending cannot block this single-threaded server

    def do_POST(self) -> None:  # noqa: N802 (name given by BaseHTTPRequestHandler)
        self._respond(self._post)

    def _refuse_method(self) -> None:
        self._respond(self._refuse)

    do_GET = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _refuse_method

    def _post(self) -> tuple[int, dict[str, Any]]:
        body = self._read_body()
        route = self._route()
        if body is None:
            raise ApiError(411, "LENGTH_REQUIRED", "Send a Content-Length header.")
        return route(self.server, self._parse_json(body))

    def _refuse(self) -> tuple[int, dict[str, Any]]:
        self._read_body()
        self._route()
        raise ApiError(405, "METHOD_NOT_ALLOWED", "Only POST is allowed.")

    def _respond(self, action) -> None:
        try:
            status, body = action()
        except ApiError as exc:
            status, body = exc.status, exc.body()
        except Exception:  # details go to the local console, never to the caller
            traceback.print_exc()
            status, body = 500, {"error": "INTERNAL_ERROR", "message": "The adapter failed; see the server console."}
        self._send(status, body, allow=status == 405, challenge=status == 401)

    def _read_body(self) -> bytes | None:
        """The whole body, read before any answer so that the connection always closes cleanly.

        None if the request has no Content-Length.
        """
        header = self.headers.get("Content-Length")
        if header is None:
            return None
        try:
            length = int(header)
        except ValueError:
            raise ApiError(400, "BAD_CONTENT_LENGTH", "Content-Length is not a number.") from None
        if length < 0:
            raise ApiError(400, "BAD_CONTENT_LENGTH", "Content-Length is negative.")
        if length > MAX_BODY_BYTES:
            if length <= MAX_DRAIN_BYTES:
                self.rfile.read(length)
            raise ApiError(413, "BODY_TOO_LARGE", f"The body may have at most {MAX_BODY_BYTES} bytes.")
        return self.rfile.read(length)

    def _route(self):
        """The handler for this path, for a request addressed to this server by name (blocks DNS rebinding)
        that carries the token. Without the token no path, method or contract detail is revealed."""
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
            raise ApiError(403, "HOST_NOT_ALLOWED", f"Address the server as {HOST}:{port}.")
        if not self._authorized():
            raise ApiError(401, "UNAUTHORIZED", "Send Authorization: Bearer <token> (see .adapter_token).")
        route = ROUTES.get(self.path)
        if route is None:
            raise ApiError(404, "NOT_FOUND", "Unknown path. Use POST /intakes, /intakes/hints or /demo/run.")
        return route

    def _authorized(self) -> bool:
        scheme, _, sent = (self.headers.get("Authorization") or "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(sent.strip().encode("utf-8"), self.server.token)

    def _parse_json(self, body: bytes) -> Any:
        if self.headers.get_content_type() != "application/json" or (
                self.headers.get_content_charset() or "utf-8").lower() not in ("utf-8", "utf8"):
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Send Content-Type: application/json (UTF-8).")
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "MALFORMED_JSON", "The body is not valid JSON in UTF-8.") from None

    def _send(self, status: int, body: dict[str, Any], *, allow: bool = False, challenge: bool = False) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if allow:
            self.send_header("Allow", "POST")
        if challenge:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


class IntakeServer(HTTPServer):
    def __init__(self, port: int, intake_dir: Path, runs_dir: Path, token: str) -> None:
        if len(token) < MIN_TOKEN_LENGTH:  # the value itself is never part of a message
            raise ValueError(f"The adapter token needs at least {MIN_TOKEN_LENGTH} characters. "
                             f"Delete {TOKEN_FILE.name} and restart to create a new one.")
        super().__init__((HOST, port), Handler)
        self.intake_dir, self.runs_dir, self.token = intake_dir, runs_dir, token.encode("utf-8")


def make_server(port: int = PORT, *, token: str, intake_dir: Path = INTAKE_DIR,
                runs_dir: Path = audit.RUNS_DIR) -> IntakeServer:
    """A server bound to 127.0.0.1 that answers only requests with this token; port 0 picks a free port (tests)."""
    return IntakeServer(port, intake_dir, runs_dir, token)


def load_or_create_token(path: Path = TOKEN_FILE) -> str:
    """The shared secret between n8n and the adapter: created once (exclusively), never overwritten."""
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(secrets.token_urlsafe(32))
    except FileExistsError:
        pass
    return path.read_text(encoding="utf-8").strip()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    created = not TOKEN_FILE.exists()
    server = make_server(token=load_or_create_token(TOKEN_FILE))
    print(f"ClaimPilot intake API on http://{HOST}:{server.server_address[1]} "
          "(POST /intakes, /intakes/hints, /demo/run; MOCK only, no model call). Stop with Ctrl+C.", flush=True)
    print(f"Token file {TOKEN_FILE} ({'created now' if created else 'kept'}; value not shown). "
          "n8n sends it as the Header Auth credential 'Authorization: Bearer <token>'.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
