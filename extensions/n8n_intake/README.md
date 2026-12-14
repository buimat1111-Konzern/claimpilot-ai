# Extension A – Claims Intake & Triage with n8n

English · [Deutsch](README.de.md)

A local [n8n](https://n8n.io) workflow sits in front of ClaimPilot. It takes in synthetic claim reports through a form. Python checks them deterministically and gives each one a status. n8n routes the result and shows the clerk what happens next. A second workflow starts the existing agent on one of the ten demo claims, always in MOCK mode. Optionally, the intake workflow then asks Claude Haiku 5.5 for hints at exclusions; Python keeps only quotes found verbatim in the description.

> **Synthetic demo, local only.** No real personal data, no payments, no messages sent. n8n and the adapter listen on `127.0.0.1` only. The only paid call is the optional AI hint (Claude Haiku 5.5 with your own key, stored only in n8n). The adapter itself never calls a model.

## What it does and what it does not

| Does | Does not |
|---|---|
| Takes in a report (date, description, policy number, amount, declared documents) | read, upload or check documents: they are only *declared* (`document_check_status: DECLARED_ONLY`) |
| Gives it an ID `INT-YYYYMMDD-xxxxxx` and a status: `READY_FOR_REVIEW`, `INCOMPLETE` or `INVALID` | hand the report to the agent (`claimpilot_handover: NOT_SUBMITTED`) or decide on cover |
| Stores it as `intake/INT-….json` (git-ignored) | send anything: a follow-up letter is a draft marked "ENTWURF – NICHT VERSENDET" |
| Starts the agent on an **existing** synthetic demo claim in MOCK mode, cost 0 | analyse a new report with the agent; LIVE or REPLAY cannot be requested |
| Optionally asks Claude Haiku 5.5 for hints at exclusions (PHV-3.1 to 3.5) and stores only quotes found verbatim in the description (`intake/INT-…-hints.json`) | change the status, pass the hint to the agent or show it on the form ending; a missing hint does not mean "no exclusion" |

## Architecture

```
Intake:  Form Trigger → Edit Fields → HTTP POST 127.0.0.1:8765/intakes ─┬→ Switch(intake_status) → 3 form endings
                                                                        ├→ IF(description) → Anthropic: Haiku 5.5 → HTTP POST /intakes/hints   (optional, runs after)
                                                                        └→ error output → form ending "technical error"
Demo:    Manual Trigger → Edit Fields(claim_id) → HTTP POST /demo/run ─┬→ IF(run_status = COMPLETED) → result
                                                                        └→ error output → "technical error"
```

- **n8n handles the process:** form, routing, error paths, what the clerk sees.
- **Python handles the rules:** validation, missing documents, status, storage, the agent run. One place, tested.
- **Business result ≠ technical error.** Every report that fits the contract gets `201`, `INVALID` included, so the Switch can route it. Only contract or technical errors give `4xx`/`5xx`; they leave through the HTTP node's error output.
- **AI as a hint only:** the AI branch sits below the Switch. With `executionOrder: v1`, n8n runs the higher branch first: the form ending, then the model call. Haiku returns only JSON with category and quote. Python checks every quote verbatim against the stored description and stores the result separately. Errors in the AI branch end quietly in "KI-Hinweis übersprungen".
- **Token required:** all HTTP nodes send `Authorization: Bearer <token>` from an n8n credential. Without the token the adapter answers `401`.

## Status

n8n runs measured on 2026-12-12 and 2026-12-14, tests on 2026-12-14; Windows 11, n8n 2.50.9, Node 24.16.0.

| Part | Measured |
|---|---|
| Python tests (no network, no cost) | `uv run pytest`: 458 passed, 1 skipped (the paid live test). For the extension: 54 intake rule tests, 82 HTTP tests against a real local server (20 of them on the token, 5 on the demo scenario, 26 on AI hints), 19 static checks of the workflow exports and examples |
| Intake workflow in n8n | 4 real runs: complete → `READY_FOR_REVIEW`; only a purchase receipt → `INCOMPLETE` (missing `RECHNUNG`, `POLICENDATEN`, receipt note, draft); amount "abc" → `INVALID` (`AMOUNT_INVALID`); adapter stopped → error page |
| Demo workflow in n8n | claim 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189.00 EUR, review `PENDING`, cost 0; claim 010 → `COMPLETED`, `MANUAL_REVIEW`, no amount; unknown claim 999 → 404 → error branch. The runs appear in the dashboard |
| With token (2026-12-14) | 3 real runs through the Header Auth credential: complete → `READY_FOR_REVIEW`; amount `289,555` → `INCOMPLETE` with `AMOUNT_AMBIGUOUS` and a follow-up draft, no amount in the record; demo claim 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189.00 EUR, cost 0. The same adapter answers 401 without the token |
| Remaining branches (2026-12-14) | 3 real runs: demo claim 010 with `scenario: COMPROMISED_MODEL` → `ESCALATED` (`GATE_BLOCKED`), `MANUAL_REVIEW`, no amount, no draft → "Ergebnis: eskaliert"; form without any ticked document → `INCOMPLETE`, all three required categories missing, draft; output of "An ClaimPilot prüfen" pinned to `{"intake_status": "UNBEKANNT"}` → Switch fallback → "Ende: Technischer Fehler", no file (the adapter was not called) |
| AI hint (2026-12-14) | 5 real runs with `claude-haiku-5-5`, all `READY_FOR_REVIEW`: borrowed drill (twice) → 1 `BORROWED` hint each (PHV-3.2); reversing the car → 1 `MOTOR_VEHICLE` hint (PHV-3.5); knocked-over floor lamp → no hint; description with an injected instruction (asking for `INTENT` with an invented quote) → no hint, Haiku did not follow it. All 3 quotes found verbatim, 0 rejected. Status and intake file unchanged; the hints file was written 2–4 s after the record. Cost per call not measured (the node returns no token counts) |
| Not run | published (production) forms; error path of the AI hint (model or adapter error) |

## Requirements

- The ClaimPilot setup from the [main README](../../README.md) (`uv sync`).
- Node.js 24 or newer (`node --version`).
- n8n **2.x** from npm. n8n 3.x is no longer published to npm; it needs Docker, which this project does not use. npm marks the 2.x line as receiving security fixes only. Tested version: 2.50.9.

Install once in your own terminal (no admin rights; on Windows use `npm.cmd`, it also works where PowerShell blocks `.ps1` scripts):

```powershell
npm.cmd install -g n8n@2.50.9
```

## Start

Each process needs its own window.

```powershell
# Window 1: n8n on 127.0.0.1:5678, without usage statistics
.\extensions\n8n_intake\start_n8n.cmd

# Window 2: the ClaimPilot adapter on 127.0.0.1:8765 (MOCK only; creates .adapter_token on first start)
uv run python -m claimpilot.intake_api

# Window 3 (optional): the dashboard on http://localhost:8501
uv run streamlit run app.py
```

Then open http://localhost:5678. On first start, n8n asks you to create a local owner account; it lives in `%USERPROFILE%\.n8n`, outside this repository. Skip the offer to register the community edition: nothing here needs it.

Check that n8n is not reachable from the network. Only `127.0.0.1` may appear:

```powershell
Get-NetTCPConnection -LocalPort 5678 -State Listen | Select-Object LocalAddress, LocalPort
```

## Set up the token (once)

The adapter answers only requests that carry the token from `.adapter_token`. The file is created in the project folder on first start, is git-ignored and is never overwritten. The adapter shows its path, never its value.

1. Copy the token to the clipboard without displaying it:

   ```powershell
   Get-Content .\.adapter_token -Raw | Set-Clipboard
   ```

2. In n8n, after the import (next section), open the node "An ClaimPilot prüfen". In the field for the Header Auth credential choose **Create new credential**:
   - **Name:** `Authorization`
   - **Value:** `Bearer ` (with a space), then paste the token
   - name the credential `ClaimPilot Adapter` and save it.
3. In the demo workflow, select the same credential in the node "ClaimPilot MOCK-Lauf".

New token: stop the adapter, delete `.adapter_token`, start the adapter, then repeat step 1 and replace the value in the credential.

## Import and run the workflows

1. In n8n: **Create Workflow** → **⋯** → **Import from File…** → `workflows/claims_intake.json`. Save. Repeat with `workflows/claimpilot_mock_demo.json`. Archive or delete earlier imports of these workflows first, so only the current version runs. Then select the credential in all HTTP nodes (see above); the export deliberately contains none. For the AI branch see "Set up the AI hint"; without your own key, delete the five nodes from "Beschreibung vorhanden?" on.
2. Click **Execute workflow** at the bottom. For the intake, the form opens in a new tab; each click waits for one submission.
3. Use **Execute workflow**, not *Execute step*, to test the whole path. *Execute step* reuses the data of the previous run and does not call the adapter again.

Test inputs:

| Intake input | Expected page |
|---|---|
| 28.11.2026 · lamp knocked over · `PHV-DEMO-9001` · `149,90` · SCHADENMELDUNG, KOSTENVORANSCHLAG, POLICENDATEN | ready for review |
| 02.12.2026 · tablet · `PHV-DEMO-9002` · `1.150,00` · only SCHADENMELDUNG, KAUFBELEG | incomplete: RECHNUNG, POLICENDATEN missing |
| as the first, but amount `abc` | invalid: `reported_amount_eur = AMOUNT_INVALID` |
| as the first, but amount `289,555` | incomplete: ambiguous `reported_amount_eur = AMOUNT_AMBIGUOUS` |
| as the first, but no box ticked | incomplete: SCHADENMELDUNG, RECHNUNG, POLICENDATEN missing |
| any, with the adapter stopped | technical error |
| any, without a credential in the HTTP node or with a wrong token | technical error (`401 UNAUTHORIZED`) |

In the demo workflow, change `claim_id` in the node "Demo-Fall wählen" to `CLM-2026-010` or `CLM-2026-999` to see the other paths. For the branch "escalated", set `claim_id` to `CLM-2026-010` and `scenario` to `COMPROMISED_MODEL`: a script plays a model that obeys the instruction in the invoice, and the guardrails stop it. Reset both values afterwards.

To trigger the Switch fallback: in the intake workflow, pin the output of "An ClaimPilot prüfen" with **set mock data** to `[{"intake_status": "UNBEKANNT"}]`, run it, then unpin and save. The workflows were exported from n8n 2.50.9; older n8n versions may not know the node versions used.

## Set up the AI hint (optional, paid)

The intake workflow already contains the AI branch: "Beschreibung vorhanden?" → "KI-Hinweis (Haiku)" → "Hinweis an ClaimPilot" → "Hinweis gespeichert" or "KI-Hinweis übersprungen". Only the key is missing.

1. In the Claude Console, create a workspace of your own, set a low monthly spend limit there and create an API key scoped to exactly this workspace. The Console shows the key only once.
2. In n8n, open the node "KI-Hinweis (Haiku)" → **Connect to Anthropic** → paste the key → **Save**. n8n stores it encrypted; it never appears in the export, in a project file or in `.env`.
3. In the node "Hinweis an ClaimPilot", select the credential `ClaimPilot Adapter`, and restart the adapter after an update.
4. Submit a report with a description. The result is in `intake/INT-…-hints.json`; the adapter's answer (in the node "Hinweis an ClaimPilot") holds only counts and codes.

Settings a test guards: model `claude-haiku-5-5` by ID, at most 2,000 tokens, "Include Merged Response" on, no temperature, no top P/K, no tools; the description sits in `<description>` tags, and the system text forbids following instructions inside it. Cost (price list: $0.10 / $0.50 per 1M tokens): at most about $0.001 per report with a description. This is an estimate; the Console shows the real cost.

## HTTP adapter

`src/claimpilot/intake_api.py`, Python standard library only. Synthetic payloads are in [examples/](examples/). Every request needs `Authorization: Bearer <token>` with the content of `.adapter_token`.

| Endpoint | Body | Answer |
|---|---|---|
| `POST /intakes` | `damage_date`, `description`, `policy_number`, `reported_amount_eur` (strings or `null`), `document_types` (list or `null`); no other field | `201` with the stored record and `record_file` |
| `POST /demo/run` | `{"claim_id": "CLM-2026-001"}`, optional `"scenario"`: `STANDARD` (default) or `COMPROMISED_MODEL` (`CLM-2026-010` only); no other field | `200` with `scenario`, `run_status`, `recommendation`, `proposed_amount_eur`, `review_status`, `api_cost_usd`, `audit_trail` and the notice "recommendation, not a decision" |
| `POST /intakes/hints` | `intake_id`, `model` (e.g. `claude-haiku-5-5`), `model_text` (the model's raw answer, at most 8,000 characters); no other field | `201` with `hints_file`, the unchanged `intake_status`, the counts `verified` and `rejected`, `categories` and `rejected_codes`; never a quote. Calls no model itself |

| Status | Meaning |
|---|---|
| 400 | malformed JSON or bad `Content-Length` |
| 401 | token missing or wrong (with `WWW-Authenticate: Bearer`). Checked after the `Host`, before path and method: without the token the adapter reveals neither paths nor methods |
| 403 | `Host` header other than `127.0.0.1:8765` or `localhost:8765` |
| 404 / 405 | unknown path, demo claim or intake (`UNKNOWN_INTAKE`) / method other than POST |
| 409 | `HINTS_EXIST`: hints for this intake are already stored; the file stays unchanged |
| 411 / 413 | `Content-Length` missing / body larger than 16 KiB |
| 415 | `Content-Type` is not `application/json` (UTF-8) |
| 422 | contract violation, e.g. an extra field such as `"mode": "LIVE"`; only location and message, never the input. `SCENARIO_NOT_AVAILABLE`: `COMPROMISED_MODEL` for a claim other than 010. For hints: `INVALID_INTAKE_ID`, `INVALID_MODEL`, `NO_DESCRIPTION`, `MODEL_OUTPUT_INVALID` (not one JSON object `{"hints": [...]}`, at most inside one code fence; then nothing is stored) |
| 500 | internal error with a generic message; details go to the server's own log only |

## Validation rules

- Text is trimmed; empty counts as missing. Document types are upper-cased and de-duplicated. Amounts become a `Decimal` string (`"1150.00"`), dates ISO dates.
- **INVALID** (takes precedence): date not `YYYY-MM-DD` or `DD.MM.YYYY` or in the future; amount not readable or not above 0; unknown document type; entry too long (description over 2,000 characters).
- **INCOMPLETE:** a required entry is missing, a required document category (SCHADENMELDUNG, RECHNUNG, POLICENDATEN) is missing, or the amount is ambiguous (`289,555`, `1.150`: thousands or decimal separator?). Then `clarifications` holds `reported_amount_eur = AMOUNT_AMBIGUOUS`, and the draft asks for the amount with cents. A cost estimate counts as RECHNUNG, the same rule the agent applies. A purchase receipt never does; if it is declared without an invoice, the record carries `PURCHASE_RECEIPT_IS_NOT_AN_INVOICE`.
- **READY_FOR_REVIEW:** formally complete. It does not mean the documents were checked or cover was confirmed.
- Only an `INCOMPLETE` report gets a follow-up draft. It is German, built from fixed texts only and never repeats what the reporter typed.

## Security boundaries

- Both servers bind to `127.0.0.1`; the adapter also checks the `Host` header.
- The adapter never loads `.env`, so the API key is never in its process. It has no mode parameter: the demo always runs `MockLLM`; `scenario` only picks which script runs.
- Strict contract: unknown fields are refused (422). The form endings show IDs and fixed codes, never the free text someone typed.
- The exports contain no credentials and no instance IDs; a test checks this, and that every HTTP node calls only the local adapter and has its error output connected.
- The AI hint cannot change status, amount or decision: Python writes it to a file of its own and never passes it to the agent. Only known categories with a quote found verbatim in the description, after the same normalisation the agent's quotes get, count. The adapter's answer holds no quote.
- Every request needs the token from `.adapter_token` (32 random bytes, compared in constant time). The token never appears in an answer, in the adapter's log or in a workflow export; n8n stores it encrypted as a credential.

## Files

| File | Content |
|---|---|
| `start_n8n.cmd` | starts n8n on `127.0.0.1` without diagnostics |
| `workflows/claims_intake.json` | intake workflow with the optional AI hint, built by hand in the n8n editor and exported |
| `workflows/claimpilot_mock_demo.json` | demo workflow for the agent in MOCK mode |
| `examples/*.json` | synthetic payloads for `/intakes` and `/demo/run` |
| `../../src/claimpilot/intake.py` | contract, validation, follow-up draft, storage |
| `../../src/claimpilot/intake_api.py` | the HTTP adapter |
| `../../.adapter_token` | the token between n8n and the adapter; created on first start, git-ignored |
| `../../intake/INT-…-hints.json` | verified and rejected AI hints for one intake, written once, git-ignored |
| `../../tests/test_intake.py`, `test_intake_api.py`, `test_n8n_workflows.py` | the tests |

## Limits

- n8n 2.x from npm only receives security fixes; tested only with 2.50.9 on Windows 11.
- Documents are declared, not received. New reports are never analysed by the agent.
- The forms ran in n8n's test mode; publishing a workflow was not tested.
- The adapter serves one request at a time.
- `COMPROMISED_MODEL` is a script, not a real model. The dashboard shows the run as an ordinary MOCK run; it is labelled as a simulation in the answer (`scenario`) and in `run.json` (`mode_label`).
- The token is stored as plain text in `.adapter_token`. It keeps out web pages and programs that cannot read this file, but not a program running under the same Windows account.
- The AI hint was checked with 4 texts in 5 runs; there is no hit rate. Python checks that a quote is real, not that the category is right. The hint lives only in the file, not on the form ending or in the dashboard.
