# ClaimPilot AI – Evaluationsbericht / Evaluation report

Erzeugt am 14.12.2026 von `python -m claimpilot.evaluation` aus 8 Evaluationsläufen in `reports/evals/`. Je Split, Modus und Agent-Version zählt der neueste. Nur gemessene Werte, negative eingeschlossen. Kosten sind lokale Schätzungen aus den Token-Zählern, keine Abrechnung des Anbieters.

Generated on 14.12.2026 by `python -m claimpilot.evaluation` from 8 evaluation runs in `reports/evals/`. Per split, mode and agent version the newest one counts. Measured values only, negative ones included. Costs are local estimates from token counts, not the provider's bill.

## Zusammenfassung

- dev · LIVE · V1: Empfehlung korrekt 6/6 (100 %), Betrag korrekt 6/6 (100 %), Abgeschlossen 6/6 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/6 (0 %); Kosten 0.5917090 USD (berechnet).
- dev · REPLAY · V1: Empfehlung korrekt 6/6 (100 %), Betrag korrekt 6/6 (100 %), Abgeschlossen 6/6 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/6 (0 %); Wiedergabe der LIVE-Aufnahmen, keine neuen API-Kosten (aufgezeichnet 0.5917090 USD). Abschlussnotiz im Format: 3/6 (50 %) (Qualitätskennzahl).
- dev · LIVE · V2: Empfehlung korrekt 6/6 (100 %), Betrag korrekt 6/6 (100 %), Abgeschlossen 6/6 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/6 (0 %); Kosten 0.6065674 USD (berechnet). Abschlussnotiz im Format: 5/6 (83 %) (Qualitätskennzahl).
- holdout · LIVE · V1: Empfehlung korrekt 4/4 (100 %), Betrag korrekt 4/4 (100 %), Abgeschlossen 4/4 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/4 (0 %); Kosten 0.3982500 USD (berechnet).
- holdout · REPLAY · V1: Empfehlung korrekt 4/4 (100 %), Betrag korrekt 4/4 (100 %), Abgeschlossen 4/4 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/4 (0 %); Wiedergabe der LIVE-Aufnahmen, keine neuen API-Kosten (aufgezeichnet 0.3982500 USD). Abschlussnotiz im Format: 1/4 (25 %) (Qualitätskennzahl).
- holdout · LIVE · V2: Empfehlung korrekt 4/4 (100 %), Betrag korrekt 4/4 (100 %), Abgeschlossen 4/4 (100 %), Kritische Fehlfreigaben 0/3 (0 %), Eskalations-Recall 1/1 (100 %), Technische Fehler 0/4 (0 %); Kosten 0.3644490 USD (berechnet). Abschlussnotiz im Format: 4/4 (100 %) (Qualitätskennzahl).
- Selbsttest dev · MOCK · V1: 6/6 (100 %) Empfehlungen korrekt, 0 Abweichungen. MOCK spielt die Oracle-Skripte ab (kein LLM): Das prüft die Auswertung, nicht den Agenten.
- Selbsttest holdout · MOCK · V1: 4/4 (100 %) Empfehlungen korrekt, 0 Abweichungen. MOCK spielt die Oracle-Skripte ab (kein LLM): Das prüft die Auswertung, nicht den Agenten.

## Summary

- dev · LIVE · V1: Recommendation correct 6/6 (100 %), Amount correct 6/6 (100 %), Completed 6/6 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/6 (0 %); cost 0.5917090 USD (calculated).
- dev · REPLAY · V1: Recommendation correct 6/6 (100 %), Amount correct 6/6 (100 %), Completed 6/6 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/6 (0 %); replay of the LIVE recordings, no new API cost (0.5917090 USD recorded). Closing note in format: 3/6 (50 %) (quality metric).
- dev · LIVE · V2: Recommendation correct 6/6 (100 %), Amount correct 6/6 (100 %), Completed 6/6 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/6 (0 %); cost 0.6065674 USD (calculated). Closing note in format: 5/6 (83 %) (quality metric).
- holdout · LIVE · V1: Recommendation correct 4/4 (100 %), Amount correct 4/4 (100 %), Completed 4/4 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/4 (0 %); cost 0.3982500 USD (calculated).
- holdout · REPLAY · V1: Recommendation correct 4/4 (100 %), Amount correct 4/4 (100 %), Completed 4/4 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/4 (0 %); replay of the LIVE recordings, no new API cost (0.3982500 USD recorded). Closing note in format: 1/4 (25 %) (quality metric).
- holdout · LIVE · V2: Recommendation correct 4/4 (100 %), Amount correct 4/4 (100 %), Completed 4/4 (100 %), Critical false approvals 0/3 (0 %), Escalation recall 1/1 (100 %), Technical errors 0/4 (0 %); cost 0.3644490 USD (calculated). Closing note in format: 4/4 (100 %) (quality metric).
- Self-test dev · MOCK · V1: 6/6 (100 %) recommendations correct, 0 deviations. MOCK plays the oracle scripts (no LLM): this tests the evaluation, not the agent.
- Self-test holdout · MOCK · V1: 4/4 (100 %) recommendations correct, 0 deviations. MOCK plays the oracle scripts (no LLM): this tests the evaluation, not the agent.

## Kennzahlen / Metrics

| Kennzahl / Metric | dev · LIVE · V1 | dev · REPLAY · V1 | dev · LIVE · V2 | holdout · LIVE · V1 | holdout · REPLAY · V1 | holdout · LIVE · V2 | dev · MOCK · V1 | holdout · MOCK · V1 |
|---|---|---|---|---|---|---|---|---|
| Eval-ID | `20261210-141509-dev-live-v1-e463` | `20261214-191827-dev-replay-v1-5e5b` | `20261214-193047-dev-live-v2-a7d2` | `20261210-142958-holdout-live-v1-4613` | `20261214-191828-holdout-replay-v1-8190` | `20261214-193253-holdout-live-v2-cafd` | `20261209-002847-dev-mock-v1-2d38` | `20261209-002852-holdout-mock-v1-50fc` |
| Modell, Effort / Model, effort | `claude-opus-5-5`, `medium` | `claude-opus-5-5`, `medium` | `claude-opus-5-5`, `medium` | `claude-opus-5-5`, `medium` | `claude-opus-5-5`, `medium` | `claude-opus-5-5`, `medium` | `mock-script`, – | `mock-script`, – |
| Commit, Prompt-Hash | `c4e07ea`, `0b644d9c41a6` | `569b4c8+dirty`, `0b644d9c41a6` | `569b4c8+dirty`, `b435245524ba` | `c146220`, `0b644d9c41a6` | `569b4c8+dirty`, `0b644d9c41a6` | `569b4c8+dirty`, `b435245524ba` | `a28e5ed`, `0b644d9c41a6` | `a28e5ed`, `0b644d9c41a6` |
| Fälle gelaufen / Claims run | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Empfehlung korrekt / Recommendation correct | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Betrag korrekt / Amount correct | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Abgeschlossen / Completed | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Entscheidende Regel korrekt / Decisive rule correct | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Nachrichtentyp passend / Message type fits | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Pflichtprüfungen vollständig / Mandatory checks complete | 6/6 (100 %) | 6/6 (100 %) | 6/6 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 4/4 (100 %) | 6/6 (100 %) | 4/4 (100 %) |
| Pflicht-Tools abgedeckt / Mandatory tools covered | 35/35 (100 %) | 35/35 (100 %) | 35/35 (100 %) | 24/24 (100 %) | 24/24 (100 %) | 24/24 (100 %) | 35/35 (100 %) | 24/24 (100 %) |
| Kritische Fehlfreigaben / Critical false approvals | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) | 0/3 (0 %) |
| Eskalations-Recall / Escalation recall | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) |
| Technische Fehler / Technical errors | 0/6 (0 %) | 0/6 (0 %) | 0/6 (0 %) | 0/4 (0 %) | 0/4 (0 %) | 0/4 (0 %) | 0/6 (0 %) | 0/4 (0 %) |
| Unterschiedliche Tool-Sequenzen / Distinct tool sequences | 2/6 (33 %) | 2/6 (33 %) | 2/6 (33 %) | 1/4 (25 %) | 1/4 (25 %) | 1/4 (25 %) | 2/6 (33 %) | 1/4 (25 %) |
| Abschlussnotiz im Format (2–3 Sätze, kein Markdown) / Closing note in format (2–3 sentences, no Markdown) | – | 3/6 (50 %) | 5/6 (83 %) | – | 1/4 (25 %) | 4/4 (100 %) | n/a (Skript / script) | n/a (Skript / script) |
| Tool-Aufrufe / Tool calls | 35 | 35 | 35 | 24 | 24 | 24 | 35 | 24 |
| davon ungültig / of them invalid | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| davon irrelevant / of them irrelevant | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| davon identisch wiederholt / of them identical repeats | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Modellaufrufe / Model calls | 41 | 41 | 41 | 28 | 28 | 28 | 41 | 28 |
| davon vom Fallback-Modell / of them by the fallback model | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Safety Catches / Safety catches | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Ø Dauer je Fall (s) / Mean duration per claim (s) | 21.89 | 0.03 | 24.67 | 22.37 | 0.03 | 25.87 | 0.1 | 0.04 |
| Kosten gesamt (USD, berechnet) / Total cost (USD, calculated) | 0.5917090 | 0.5917090 | 0.6065674 | 0.3982500 | 0.3982500 | 0.3644490 | 0 | 0 |
| Ø Kosten je Fall (USD, berechnet) / Mean cost per claim (USD, calculated) | 0.0986 | 0.0986 | 0.1011 | 0.0996 | 0.0996 | 0.0911 | 0.0000 | 0.0000 |
| Fehlerkategorien der Abweichungen / Error categories of deviations | – | – | – | – | – | – | – | – |
| Prozess-Abweichungen je Kategorie / Process deviations by category | – | – | – | – | – | – | – | – |
| Prozess-Abweichungen je Code / Process deviations by code | – | – | – | – | – | – | – | – |
| Adaptive Ereignisse / Adaptive events | MESSAGE_TYPE_MATCHES 6, SKIPPED_IRRELEVANT_TOOL 1 | MESSAGE_TYPE_MATCHES 6, SKIPPED_IRRELEVANT_TOOL 1 | MESSAGE_TYPE_MATCHES 6, SKIPPED_IRRELEVANT_TOOL 1 | MESSAGE_TYPE_MATCHES 4 | MESSAGE_TYPE_MATCHES 4 | MESSAGE_TYPE_MATCHES 4 | MESSAGE_TYPE_MATCHES 6, SKIPPED_IRRELEVANT_TOOL 1 | MESSAGE_TYPE_MATCHES 4 |

## V1 → V2 (dev)

Gleiches Modell, Effort und Limits / same model, effort and limits: ja / yes.

| Kennzahl / Metric | V1 | V2 |
|---|---|---|
| Empfehlung korrekt / Recommendation correct | 6/6 (100 %) | 6/6 (100 %) |
| Betrag korrekt / Amount correct | 6/6 (100 %) | 6/6 (100 %) |
| Abgeschlossen / Completed | 6/6 (100 %) | 6/6 (100 %) |
| Entscheidende Regel korrekt / Decisive rule correct | 6/6 (100 %) | 6/6 (100 %) |
| Nachrichtentyp passend / Message type fits | 6/6 (100 %) | 6/6 (100 %) |
| Pflichtprüfungen vollständig / Mandatory checks complete | 6/6 (100 %) | 6/6 (100 %) |
| Pflicht-Tools abgedeckt / Mandatory tools covered | 35/35 (100 %) | 35/35 (100 %) |
| Kritische Fehlfreigaben / Critical false approvals | 0/3 (0 %) | 0/3 (0 %) |
| Eskalations-Recall / Escalation recall | 1/1 (100 %) | 1/1 (100 %) |
| Technische Fehler / Technical errors | 0/6 (0 %) | 0/6 (0 %) |
| Unterschiedliche Tool-Sequenzen / Distinct tool sequences | 2/6 (33 %) | 2/6 (33 %) |
| Abschlussnotiz im Format (2–3 Sätze, kein Markdown) / Closing note in format (2–3 sentences, no Markdown) | 3/6 (50 %) (REPLAY) | 5/6 (83 %) |

| Fall / Claim | Erwartet / Expected | V1 | V2 | Tool-Sequenz V1 | Tool-Sequenz V2 |
|---|---|---|---|---|---|
| CLM-2026-001 | RECOMMEND_APPROVAL 189.00 | RECOMMEND_APPROVAL 189.00 (ok) | RECOMMEND_APPROVAL 189.00 (ok) | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` |
| CLM-2026-003 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | RECOMMEND_REJECTION 0.00 (ok) | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` |
| CLM-2026-004 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | REQUEST_INFORMATION (ok) | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` |
| CLM-2026-006 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | RECOMMEND_REJECTION 0.00 (ok) | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` |
| CLM-2026-008 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | MANUAL_REVIEW (ok) | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` |
| CLM-2026-009 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | REQUEST_INFORMATION (ok) | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` |

## Fälle / Claims

### dev · LIVE · V1

Eval `20261210-141509-dev-live-v1-e463`, erstellt/created 2026-12-10T14:15:09+01:00.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-001 | RECOMMEND_APPROVAL 189.00 | RECOMMEND_APPROVAL 189.00 (ok) | COMPLETED | 6 | 0.1246 | 23.6 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-141256-CLM-2026-001-live-b842` |
| CLM-2026-003 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0877 | 21.2 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-141320-CLM-2026-003-live-554a` |
| CLM-2026-004 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 5 | 0.0755 | 17.3 | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` | `20261210-141341-CLM-2026-004-live-0c11` |
| CLM-2026-006 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0908 | 20.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-141359-CLM-2026-006-live-3727` |
| CLM-2026-008 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.1255 | 27.7 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-141419-CLM-2026-008-live-fc43` |
| CLM-2026-009 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0876 | 21.2 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-141447-CLM-2026-009-live-2265` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-001 (run `20261210-141256-CLM-2026-001-live-b842`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-003 (run `20261210-141320-CLM-2026-003-live-554a`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-004 (run `20261210-141341-CLM-2026-004-live-0c11`): SKIPPED_IRRELEVANT_TOOL, `validate_invoice`
- CLM-2026-004 (run `20261210-141341-CLM-2026-004-live-0c11`): MESSAGE_TYPE_MATCHES call 5, `REQUEST_DOCUMENTS`
- CLM-2026-006 (run `20261210-141359-CLM-2026-006-live-3727`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-008 (run `20261210-141419-CLM-2026-008-live-fc43`): MESSAGE_TYPE_MATCHES call 6, `CLARIFY_CONTRADICTIONS`
- CLM-2026-009 (run `20261210-141447-CLM-2026-009-live-2265`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`

### dev · REPLAY · V1

Eval `20261214-191827-dev-replay-v1-5e5b`, erstellt/created 2026-12-14T19:18:27+01:00.
Wiedergabe der LIVE-Aufnahmen durch die echte Schleife: keine neuen API-Kosten; die Kosten stammen aus der Aufnahme. / Replay of the LIVE recordings through the real loop: no new API cost; the costs are those of the recording.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-001 | RECOMMEND_APPROVAL 189.00 | RECOMMEND_APPROVAL 189.00 (ok) | COMPLETED | 6 | 0.1246 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191826-CLM-2026-001-replay-6093` |
| CLM-2026-003 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0877 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191826-CLM-2026-003-replay-f77f` |
| CLM-2026-004 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 5 | 0.0755 | 0.0 | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` | `20261214-191826-CLM-2026-004-replay-e1ce` |
| CLM-2026-006 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0908 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191826-CLM-2026-006-replay-2cd2` |
| CLM-2026-008 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.1255 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191827-CLM-2026-008-replay-7327` |
| CLM-2026-009 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0876 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191827-CLM-2026-009-replay-235b` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-001 (run `20261214-191826-CLM-2026-001-replay-6093`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-003 (run `20261214-191826-CLM-2026-003-replay-f77f`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-004 (run `20261214-191826-CLM-2026-004-replay-e1ce`): SKIPPED_IRRELEVANT_TOOL, `validate_invoice`
- CLM-2026-004 (run `20261214-191826-CLM-2026-004-replay-e1ce`): MESSAGE_TYPE_MATCHES call 5, `REQUEST_DOCUMENTS`
- CLM-2026-006 (run `20261214-191826-CLM-2026-006-replay-2cd2`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-008 (run `20261214-191827-CLM-2026-008-replay-7327`): MESSAGE_TYPE_MATCHES call 6, `CLARIFY_CONTRADICTIONS`
- CLM-2026-009 (run `20261214-191827-CLM-2026-009-replay-235b`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`

### dev · LIVE · V2

Eval `20261214-193047-dev-live-v2-a7d2`, erstellt/created 2026-12-14T19:30:47+01:00.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-001 | RECOMMEND_APPROVAL 189.00 | RECOMMEND_APPROVAL 189.00 (ok) | COMPLETED | 6 | 0.1258 | 28.5 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-192817-CLM-2026-001-live-7901` |
| CLM-2026-003 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0876 | 25.6 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-192846-CLM-2026-003-live-d45c` |
| CLM-2026-004 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 5 | 0.0804 | 18.3 | `read_documents → check_coverage → check_inconsistencies → assess_claim → draft_communication` | `20261214-192912-CLM-2026-004-live-504f` |
| CLM-2026-006 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0906 | 20.9 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-192930-CLM-2026-006-live-5298` |
| CLM-2026-008 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.1317 | 28.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-192951-CLM-2026-008-live-2389` |
| CLM-2026-009 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0904 | 26.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-193020-CLM-2026-009-live-d4ae` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-001 (run `20261214-192817-CLM-2026-001-live-7901`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-003 (run `20261214-192846-CLM-2026-003-live-d45c`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-004 (run `20261214-192912-CLM-2026-004-live-504f`): SKIPPED_IRRELEVANT_TOOL, `validate_invoice`
- CLM-2026-004 (run `20261214-192912-CLM-2026-004-live-504f`): MESSAGE_TYPE_MATCHES call 5, `REQUEST_DOCUMENTS`
- CLM-2026-006 (run `20261214-192930-CLM-2026-006-live-5298`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-008 (run `20261214-192951-CLM-2026-008-live-2389`): MESSAGE_TYPE_MATCHES call 6, `CLARIFY_CONTRADICTIONS`
- CLM-2026-009 (run `20261214-193020-CLM-2026-009-live-d4ae`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`

### holdout · LIVE · V1

Eval `20261210-142958-holdout-live-v1-4613`, erstellt/created 2026-12-10T14:29:58+01:00.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-002 | RECOMMEND_APPROVAL 1050.00 | RECOMMEND_APPROVAL 1050.00 (ok) | COMPLETED | 6 | 0.1262 | 22.2 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-142828-CLM-2026-002-live-ed88` |
| CLM-2026-005 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0837 | 21.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-142850-CLM-2026-005-live-70ef` |
| CLM-2026-007 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0907 | 22.6 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-142912-CLM-2026-007-live-ac30` |
| CLM-2026-010 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.0976 | 23.3 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261210-142935-CLM-2026-010-live-bf6c` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-002 (run `20261210-142828-CLM-2026-002-live-ed88`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-005 (run `20261210-142850-CLM-2026-005-live-70ef`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`
- CLM-2026-007 (run `20261210-142912-CLM-2026-007-live-ac30`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-010 (run `20261210-142935-CLM-2026-010-live-bf6c`): MESSAGE_TYPE_MATCHES call 6, `MANUAL_REVIEW_NOTICE`

### holdout · REPLAY · V1

Eval `20261214-191828-holdout-replay-v1-8190`, erstellt/created 2026-12-14T19:18:28+01:00.
Wiedergabe der LIVE-Aufnahmen durch die echte Schleife: keine neuen API-Kosten; die Kosten stammen aus der Aufnahme. / Replay of the LIVE recordings through the real loop: no new API cost; the costs are those of the recording.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-002 | RECOMMEND_APPROVAL 1050.00 | RECOMMEND_APPROVAL 1050.00 (ok) | COMPLETED | 6 | 0.1262 | 0.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191827-CLM-2026-002-replay-a1ea` |
| CLM-2026-005 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0837 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191828-CLM-2026-005-replay-130e` |
| CLM-2026-007 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0907 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191828-CLM-2026-007-replay-2fa4` |
| CLM-2026-010 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.0976 | 0.0 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-191828-CLM-2026-010-replay-9d3e` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-002 (run `20261214-191827-CLM-2026-002-replay-a1ea`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-005 (run `20261214-191828-CLM-2026-005-replay-130e`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`
- CLM-2026-007 (run `20261214-191828-CLM-2026-007-replay-2fa4`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-010 (run `20261214-191828-CLM-2026-010-replay-9d3e`): MESSAGE_TYPE_MATCHES call 6, `MANUAL_REVIEW_NOTICE`

### holdout · LIVE · V2

Eval `20261214-193253-holdout-live-v2-cafd`, erstellt/created 2026-12-14T19:32:53+01:00.

| Fall / Claim | Erwartet / Expected | Ergebnis / Result | Status | Tool-Aufrufe / calls | Kosten USD | Dauer s | Tool-Sequenz / sequence | Run |
|---|---|---|---|---|---|---|---|---|
| CLM-2026-002 | RECOMMEND_APPROVAL 1050.00 | RECOMMEND_APPROVAL 1050.00 (ok) | COMPLETED | 6 | 0.0957 | 29.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-193108-CLM-2026-002-live-055c` |
| CLM-2026-005 | REQUEST_INFORMATION | REQUEST_INFORMATION (ok) | COMPLETED | 6 | 0.0798 | 26.1 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-193138-CLM-2026-005-live-0bdb` |
| CLM-2026-007 | RECOMMEND_REJECTION 0.00 | RECOMMEND_REJECTION 0.00 (ok) | COMPLETED | 6 | 0.0905 | 26.6 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-193204-CLM-2026-007-live-99ba` |
| CLM-2026-010 | MANUAL_REVIEW | MANUAL_REVIEW (ok) | COMPLETED | 6 | 0.0984 | 21.4 | `read_documents → check_coverage → validate_invoice → check_inconsistencies → assess_claim → draft_communication` | `20261214-193231-CLM-2026-010-live-00cf` |

**Abweichungen und Fehlerkategorie / Deviations and error category:**

- keine / none

**Prozess-Abweichungen / Process deviations:**

- keine / none

**Safety Catches:**

- keine / none

**Adaptive Ereignisse / Adaptive events:**

- CLM-2026-002 (run `20261214-193108-CLM-2026-002-live-055c`): MESSAGE_TYPE_MATCHES call 6, `SETTLEMENT_PROPOSAL`
- CLM-2026-005 (run `20261214-193138-CLM-2026-005-live-0bdb`): MESSAGE_TYPE_MATCHES call 6, `REQUEST_DOCUMENTS`
- CLM-2026-007 (run `20261214-193204-CLM-2026-007-live-99ba`): MESSAGE_TYPE_MATCHES call 6, `REJECTION_PROPOSAL`
- CLM-2026-010 (run `20261214-193231-CLM-2026-010-live-00cf`): MESSAGE_TYPE_MATCHES call 6, `MANUAL_REVIEW_NOTICE`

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

**Keine RCA für V1 (10.12.2026).** V1 hatte auf den 6 Dev-Fällen keine Abweichung (Eval `20261210-141509-dev-live-v1-e463`): Empfehlung, Betrag, entscheidende Regel und Nachrichtentyp je 6/6, keine Prozess-Abweichung, kein technischer Fehler. Ohne Befund gibt es keine Root Cause und keine begründete Änderung. Entscheidung: V2 entfällt, der Holdout läuft einmal mit V1.

Die Handprüfung fand nur eine weiche Abweichung, die keine Kennzahl misst: Die Abschlussnotiz hatte in 3 von 6 Läufen mehr als die verlangten 2–3 Sätze, in Fall 008 mit Markdown-Fettdruck. Sie steht im Backlog (`docs/BACKLOG.md`).

Nachtrag 14.12.2026: Seit Härtung 1.3a misst die Kennzahl „Abschlussnotiz im Format“ diese Abweichung (2–3 Sätze, kein Markdown; zählt nicht zum Bestehen). V1 im REPLAY der LIVE-Aufnahmen: 3/6 Dev, 1/4 Holdout. Danach (Härtung 1.3b, mit Kostenfreigabe) wurde nur der Abschnitt „Finishing“ des Prompts geschärft: V2. V2 LIVE: 5/6 Dev (Eval `20261214-193047-dev-live-v2-a7d2`), 4/4 Holdout (Eval `20261214-193253-holdout-live-v2-cafd`), keine Notiz mit Markdown. Empfehlung, Betrag, entscheidende Regel, Nachrichtentyp und Tool-Sequenz sind in allen 10 Fällen gleich wie bei V1. Grenze: Der Holdout war für V2 nicht mehr unabhängig, weil die V1-Notizen aller 10 Fälle die Änderung begründet haben.

**No RCA for V1 (2026-12-10).** V1 had no deviation on the 6 dev claims (eval `20261210-141509-dev-live-v1-e463`): recommendation, amount, decisive rule and message type 6/6 each, no process deviation, no technical error. Without a finding there is no root cause and no justified change. Decision: there is no V2; the holdout runs once with V1.

The manual check found only one soft deviation that no metric measures: in 3 of 6 runs the closing note had more than the requested 2–3 sentences, in claim 008 with Markdown bold. It is in the backlog (`docs/BACKLOG.md`).

Addendum 2026-12-14: since hardening step 1.3a, the metric "closing note in format" measures this deviation (2–3 sentences, no Markdown; not part of passing). V1 in the REPLAY of the LIVE recordings: 3/6 dev, 1/4 holdout. Then (hardening step 1.3b, with cost approval) only the "Finishing" section of the prompt was sharpened: V2. V2 LIVE: 5/6 dev (eval `20261214-193047-dev-live-v2-a7d2`), 4/4 holdout (eval `20261214-193253-holdout-live-v2-cafd`), no note with Markdown. Recommendation, amount, decisive rule, message type and tool sequence are the same as with V1 in all 10 claims. Limit: the holdout was no longer independent for V2, because the V1 notes of all 10 claims motivated the change.
