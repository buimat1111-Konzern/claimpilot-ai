# Extension A – Claims Intake & Triage with n8n

English · [Deutsch](README.de.md)

A local [n8n](https://n8n.io) workflow sits in front of ClaimPilot. It takes in synthetic claim reports through a form. Python checks them deterministically and gives each one a status. n8n routes the result and shows the clerk what happens next. A second workflow starts the existing agent on one of the ten demo claims, always in MOCK mode.

> **Synthetic demo, local only.** No real personal data, no payments, no messages sent. n8n and the adapter listen on `127.0.0.1` only. Nothing in this extension calls a paid API.

## What it does and what it does not

| Does | Does not |
|---|---|
| Takes in a report (date, description, policy number, amount, declared documents) | read, upload or check documents: they are only *declared* (`document_check_status: DECLARED_ONLY`) |
| Gives it an ID `INT-YYYYMMDD-xxxxxx` and a status: `READY_FOR_REVIEW`, `INCOMPLETE` or `INVALID` | hand the report to the agent (`claimpilot_handover: NOT_SUBMITTED`) or decide on cover |
| Stores it as `intake/INT-….json` (git-ignored) | send anything: a follow-up letter is a draft marked "ENTWURF – NICHT VERSENDET" |
| Starts the agent on an **existing** synthetic demo claim in MOCK mode, cost 0 | analyse a new report with the agent; LIVE or REPLAY cannot be requested |

## Architecture

```
Intake:  Form Trigger → Edit Fields → HTTP POST 127.0.0.1:8765/intakes ─┬→ Switch(intake_status) → 3 form endings
                                                                        └→ error output → form ending "technical error"
Demo:    Manual Trigger → Edit Fields(claim_id) → HTTP POST /demo/run ─┬→ IF(run_status = COMPLETED) → result
                                                                        └→ error output → "technical error"
```

- **n8n handles the process:** form, routing, error paths, what the clerk sees.
- **Python handles the rules:** validation, missing documents, status, storage, the agent run. One place, tested.
- **Business result ≠ technical error.** Every report that fits the contract gets `201`, `INVALID` included, so the Switch can route it. Only contract or technical errors give `4xx`/`5xx`; they leave through the HTTP node's error output.

## Status

Measured on 2026-12-12, Windows 11, n8n 2.50.9, Node 24.16.0.

| Part | Measured |
|---|---|
| Python tests (no network, no cost) | `uv run pytest`: 350 passed, 1 skipped (the paid live test). Of these, new: 48 intake rules, 31 HTTP tests against a real local server, 14 static checks of the workflow exports and examples |
| Intake workflow in n8n | 4 real runs: complete → `READY_FOR_REVIEW`; only a purchase receipt → `INCOMPLETE` (missing `RECHNUNG`, `POLICENDATEN`, receipt note, draft); amount "abc" → `INVALID` (`AMOUNT_INVALID`); adapter stopped → error page |
| Demo workflow in n8n | claim 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189.00 EUR, review `PENDING`, cost 0; claim 010 → `COMPLETED`, `MANUAL_REVIEW`, no amount; unknown claim 999 → 404 → error branch. The runs appear in the dashboard |
| Not run | the IF branch "escalated" (claims 001 and 010 end regularly), the Switch fallback, a form without any ticked document, published (production) forms |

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

# Window 2: the ClaimPilot adapter on 127.0.0.1:8765 (MOCK only)
uv run python -m claimpilot.intake_api

# Window 3 (optional): the dashboard on http://localhost:8501
uv run streamlit run app.py
```

Then open http://localhost:5678. On first start, n8n asks you to create a local owner account; it lives in `%USERPROFILE%\.n8n`, outside this repository. Skip the offer to register the community edition: nothing here needs it.

Check that n8n is not reachable from the network. Only `127.0.0.1` may appear:

```powershell
Get-NetTCPConnection -LocalPort 5678 -State Listen | Select-Object LocalAddress, LocalPort
```

## Import and run the workflows

1. In n8n: **Create Workflow** → **⋯** → **Import from File…** → `workflows/claims_intake.json`. Save. Repeat with `workflows/claimpilot_mock_demo.json`.
2. Click **Execute workflow** at the bottom. For the intake, the form opens in a new tab; each click waits for one submission.
3. Use **Execute workflow**, not *Execute step*, to test the whole path. *Execute step* reuses the data of the previous run and does not call the adapter again.

Test inputs:

| Intake input | Expected page |
|---|---|
| 28.11.2026 · lamp knocked over · `PHV-DEMO-9001` · `149,90` · SCHADENMELDUNG, KOSTENVORANSCHLAG, POLICENDATEN | ready for review |
| 02.12.2026 · tablet · `PHV-DEMO-9002` · `1.150,00` · only SCHADENMELDUNG, KAUFBELEG | incomplete: RECHNUNG, POLICENDATEN missing |
| as the first, but amount `abc` | invalid: `reported_amount_eur = AMOUNT_INVALID` |
| any, with the adapter stopped | technical error |

In the demo workflow, change `claim_id` in the node "Demo-Fall wählen" to `CLM-2026-010` or `CLM-2026-999` to see the other paths. The workflows were exported from n8n 2.50.9; older n8n versions may not know the node versions used.

## HTTP adapter

`src/claimpilot/intake_api.py`, Python standard library only. Synthetic payloads are in [examples/](examples/).

| Endpoint | Body | Answer |
|---|---|---|
| `POST /intakes` | `damage_date`, `description`, `policy_number`, `reported_amount_eur` (strings or `null`), `document_types` (list or `null`); no other field | `201` with the stored record and `record_file` |
| `POST /demo/run` | exactly `{"claim_id": "CLM-2026-001"}` | `200` with `run_status`, `recommendation`, `proposed_amount_eur`, `review_status`, `api_cost_usd`, `audit_trail` and the notice "recommendation, not a decision" |

| Status | Meaning |
|---|---|
| 400 | malformed JSON or bad `Content-Length` |
| 403 | `Host` header other than `127.0.0.1:8765` or `localhost:8765` |
| 404 / 405 | unknown path or demo claim / method other than POST |
| 411 / 413 | `Content-Length` missing / body larger than 16 KiB |
| 415 | `Content-Type` is not `application/json` (UTF-8) |
| 422 | contract violation, e.g. an extra field such as `"mode": "LIVE"`; only location and message, never the input |
| 500 | internal error with a generic message; details go to the server's own log only |

## Validation rules

- Text is trimmed; empty counts as missing. Document types are upper-cased and de-duplicated. Amounts become a `Decimal` string (`"1150.00"`), dates ISO dates.
- **INVALID** (takes precedence): date not `YYYY-MM-DD` or `DD.MM.YYYY` or in the future; amount not readable or not above 0; unknown document type; entry too long (description over 2,000 characters).
- **INCOMPLETE:** a required entry is missing, or a required document category (SCHADENMELDUNG, RECHNUNG, POLICENDATEN) is missing. A cost estimate counts as RECHNUNG, the same rule the agent applies. A purchase receipt never does; if it is declared without an invoice, the record carries `PURCHASE_RECEIPT_IS_NOT_AN_INVOICE`.
- **READY_FOR_REVIEW:** formally complete. It does not mean the documents were checked or cover was confirmed.
- Only an `INCOMPLETE` report gets a follow-up draft. It is German, built from fixed texts only and never repeats what the reporter typed.

## Security boundaries

- Both servers bind to `127.0.0.1`; the adapter also checks the `Host` header.
- The adapter never loads `.env`, so the API key is never in its process. It has no mode parameter: the demo always runs `MockLLM`.
- Strict contract: unknown fields are refused (422). The form endings show IDs and fixed codes, never the free text someone typed.
- The exports contain no credentials and no instance IDs; a test checks this, and that every HTTP node calls only the local adapter and has its error output connected.
- No authentication between n8n and the adapter: any program on the same computer could call it. Acceptable for a local demo, not for a shared machine (see [backlog](../../docs/BACKLOG.md)).

## Files

| File | Content |
|---|---|
| `start_n8n.cmd` | starts n8n on `127.0.0.1` without diagnostics |
| `workflows/claims_intake.json` | intake workflow, built by hand in the n8n editor and exported |
| `workflows/claimpilot_mock_demo.json` | demo workflow for the agent in MOCK mode |
| `examples/*.json` | synthetic payloads for both endpoints |
| `../../src/claimpilot/intake.py` | contract, validation, follow-up draft, storage |
| `../../src/claimpilot/intake_api.py` | the HTTP adapter |
| `../../tests/test_intake.py`, `test_intake_api.py`, `test_n8n_workflows.py` | the tests |

## Limits

- n8n 2.x from npm only receives security fixes; tested only with 2.50.9 on Windows 11.
- Documents are declared, not received. New reports are never analysed by the agent.
- The forms ran in n8n's test mode; publishing a workflow was not tested.
- The adapter serves one request at a time.
- `parse_amount` reads `289,555` as 289,555.00 (English thousands separator). The intake keeps this behaviour of the agent's rules; see the backlog.
