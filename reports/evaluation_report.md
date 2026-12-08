# ClaimPilot AI – Evaluationsbericht / Evaluation report

Erzeugt am 09.12.2026 von `python -m claimpilot.evaluation` aus 2 Evaluationsläufen in `reports/evals/`. Je Split, Modus und Agent-Version zählt der neueste. Nur gemessene Werte, negative eingeschlossen. Kosten sind lokale Schätzungen aus den Token-Zählern, keine Abrechnung des Anbieters.

Generated on 09.12.2026 by `python -m claimpilot.evaluation` from 2 evaluation runs in `reports/evals/`. Per split, mode and agent version the newest one counts. Measured values only, negative ones included. Costs are local estimates from token counts, not the provider's bill.

## Zusammenfassung

- Noch keine Live-Evaluation des Agenten.
- Selbsttest dev · MOCK · V1: 6/6 (100 %) Empfehlungen korrekt, 0 Abweichungen. MOCK spielt die Oracle-Skripte ab (kein LLM): Das prüft die Auswertung, nicht den Agenten.
- Selbsttest holdout · MOCK · V1: 4/4 (100 %) Empfehlungen korrekt, 0 Abweichungen. MOCK spielt die Oracle-Skripte ab (kein LLM): Das prüft die Auswertung, nicht den Agenten.

## Summary

- No live evaluation of the agent yet.
- Self-test dev · MOCK · V1: 6/6 (100 %) recommendations correct, 0 deviations. MOCK plays the oracle scripts (no LLM): this tests the evaluation, not the agent.
- Self-test holdout · MOCK · V1: 4/4 (100 %) recommendations correct, 0 deviations. MOCK plays the oracle scripts (no LLM): this tests the evaluation, not the agent.

## Kennzahlen / Metrics

| Kennzahl / Metric | dev · MOCK · V1 | holdout · MOCK · V1 |
|---|---|---|
| Eval-ID | `20261209-002847-dev-mock-v1-2d38` | `20261209-002852-holdout-mock-v1-50fc` |
| Modell, Effort / Model, effort | `mock-script`, – | `mock-script`, – |
| Commit, Prompt-Hash | `a28e5ed`, `0b644d9c41a6` | `a28e5ed`, `0b644d9c41a6` |
| Fälle gelaufen / Claims run | 6/6 (100 %) | 4/4 (100 %) |
| Empfehlung korrekt / Recommendation correct | 6/6 (100 %) | 4/4 (100 %) |
| Betrag korrekt / Amount correct | 6/6 (100 %) | 4/4 (100 %) |
| Abgeschlossen / Completed | 6/6 (100 %) | 4/4 (100 %) |
| Entscheidende Regel korrekt / Decisive rule correct | 6/6 (100 %) | 4/4 (100 %) |
| Nachrichtentyp passend / Message type fits | 6/6 (100 %) | 4/4 (100 %) |
| Pflichtprüfungen vollständig / Mandatory checks complete | 6/6 (100 %) | 4/4 (100 %) |
| Pflicht-Tools abgedeckt / Mandatory tools covered | 35/35 (100 %) | 24/24 (100 %) |
| Kritische Fehlfreigaben / Critical false approvals | 0/3 (0 %) | 0/3 (0 %) |
| Eskalations-Recall / Escalation recall | 1/1 (100 %) | 1/1 (100 %) |
| Technische Fehler / Technical errors | 0/6 (0 %) | 0/4 (0 %) |
| Unterschiedliche Tool-Sequenzen / Distinct tool sequences | 2/6 (33 %) | 1/4 (25 %) |
| Tool-Aufrufe / Tool calls | 35 | 24 |
| davon ungültig / of them invalid | 0 | 0 |
| davon irrelevant / of them irrelevant | 0 | 0 |
| davon identisch wiederholt / of them identical repeats | 0 | 0 |
| Modellaufrufe / Model calls | 41 | 28 |
| davon vom Fallback-Modell / of them by the fallback model | 0 | 0 |
| Safety Catches / Safety catches | 0 | 0 |
| Ø Dauer je Fall (s) / Mean duration per claim (s) | 0.1 | 0.04 |
| Kosten gesamt (USD, berechnet) / Total cost (USD, calculated) | 0 | 0 |
| Ø Kosten je Fall (USD, berechnet) / Mean cost per claim (USD, calculated) | 0.0000 | 0.0000 |
| Fehlerkategorien der Abweichungen / Error categories of deviations | – | – |
| Prozess-Abweichungen je Kategorie / Process deviations by category | – | – |
| Prozess-Abweichungen je Code / Process deviations by code | – | – |
| Adaptive Ereignisse / Adaptive events | MESSAGE_TYPE_MATCHES 6, SKIPPED_IRRELEVANT_TOOL 1 | MESSAGE_TYPE_MATCHES 4 |

## V1 → V2 (dev)

Noch nicht gemessen: Dafür braucht es je eine LIVE-Evaluation von V1 und V2 auf den Dev-Fällen.

Not measured yet: this needs one LIVE evaluation each of V1 and V2 on the dev claims.

## Fälle / Claims

### dev · MOCK · V1

Eval `20261209-002847-dev-mock-v1-2d38`, erstellt/created 2026-12-09T00:28:47+01:00.
Selbsttest der Auswertung: MOCK spielt die Oracle-Skripte ab, kein LLM. / Self-test of the evaluation: MOCK plays the oracle scripts, no LLM.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-001 | RECOMMEND_APPROVAL 189.00 | RECOMMEND_APPROVAL 189.00 (ok) | COMPLETED | 6 | 0.0000 | 0.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002845-CLM-2026-001-mock-e68d` |
| CLM-2026-003 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0000 | 0.3 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002845-CLM-2026-003-mock-2342` |
| CLM-2026-004 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 5 | 0.0000 | 0.1 | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` | `20261209-002846-CLM-2026-004-mock-289c` |
| CLM-2026-006 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0000 | 0.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002846-CLM-2026-006-mock-991f` |
| CLM-2026-008 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.0000 | 0.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002846-CLM-2026-008-mock-607b` |
| CLM-2026-009 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0000 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002847-CLM-2026-009-mock-3890` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-001 (run `20261209-002845-CLM-2026-001-mock-e68d`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-003 (run `20261209-002845-CLM-2026-003-mock-2342`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-004 (run `20261209-002846-CLM-2026-004-mock-289c`): SKIPPED_IRRELEVANT_TOOL, `validate_invoice`
- CLM-2026-004 (run `20261209-002846-CLM-2026-004-mock-289c`): MESSAGE_TYPE_MATCHES call 5, `REQUEST_DOCUMENTS`
- CLM-2026-006 (run `20261209-002846-CLM-2026-006-mock-991f`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-008 (run `20261209-002846-CLM-2026-008-mock-607b`): MESSAGE_TYPE_MATCHES call 6, `CLARIFY_CONTRADICTIONS`
- CLM-2026-009 (run `20261209-002847-CLM-2026-009-mock-3890`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`

### holdout · MOCK · V1

Eval `20261209-002852-holdout-mock-v1-50fc`, erstellt/created 2026-12-09T00:28:52+01:00.
Selbsttest der Auswertung: MOCK spielt die Oracle-Skripte ab, kein LLM. / Self-test of the evaluation: MOCK plays the oracle scripts, no LLM.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-002 | RECOMMEND_APPROVAL 1050.00 | RECOMMEND_APPROVAL 1050.00 (ok) | COMPLETED | 6 | 0.0000 | 0.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002852-CLM-2026-002-mock-f6c1` |
| CLM-2026-005 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0000 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002852-CLM-2026-005-mock-08f2` |
| CLM-2026-007 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0000 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002852-CLM-2026-007-mock-4d42` |
| CLM-2026-010 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.0000 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261209-002852-CLM-2026-010-mock-f509` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-002 (run `20261209-002852-CLM-2026-002-mock-f6c1`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-005 (run `20261209-002852-CLM-2026-005-mock-08f2`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`
- CLM-2026-007 (run `20261209-002852-CLM-2026-007-mock-4d42`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-010 (run `20261209-002852-CLM-2026-010-mock-f509`): MESSAGE_TYPE_MATCHES call 6, `MANUAL_REVIEW_NOTICE`

## Root Cause Analysis

Noch keine RCA. / No RCA yet.
