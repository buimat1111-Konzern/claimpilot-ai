# PROJECT_STATE – ClaimPilot AI

Stand: 08.12.2026 · Branch `mvp` · Agent-Version: noch keine (V1 entsteht mit Phase 3)

## Phasen

| Phase | Inhalt | Status |
|---|---|---|
| 1 | Setup, Doku, Demo-Police, 10 Fälle als PDF, Ground Truth, Oracle-Skripte | erledigt |
| 2 | Regeln, 6 Tools, Faktenprüfung, Invariante, Konsistenz 10/10 | erledigt |
| 3 | Agent Loop, MOCK/LIVE/REPLAY, Guardrails, Audit, Live-Smoke-Test (kostenpflichtig) | offen |
| 4 | Streamlit-Dashboard | offen |
| 5 | Evaluation V1 → V2 auf 6 Dev-Fällen, Holdout mit 4 Fällen (kostenpflichtig) | offen |
| 6 | End-to-End-Demo, README DE/EN, Demo-Skript (kostenpflichtig, falls LIVE) | offen |

## Gemessene Ergebnisse

**Phase 1:** `uv run pytest` ergibt **41 passed**. Geprüft wurde:
- Alle 32 PDFs sind lesbar und als synthetisch markiert.
- Die Falldateien enthalten keine Ground Truth.
- Jedes Oracle-Zitat steht wörtlich in seinem PDF.
- Jedes Oracle nutzt genau die Pflicht-Tools der Ground Truth.

**Phase 2:** `uv run pytest` ergibt **184 passed** in 3,3 s, ohne Netzwerk und ohne API-Kosten.

| Testdatei | Tests | Was geprüft wird |
|---|---|---|
| `test_case_data.py` | 41 | Fälle, PDFs, Ground Truth und Oracle-Skripte passen zusammen |
| `test_case_consistency.py` | 21 | Konsistenz 10/10 (Details unten) |
| `test_insurance_rules.py` | 58 | Decimal-Beträge, Datums- und Betragsformate, Zeitraum, Ausschlüsse, Haftung, Entscheidungstabelle, Invariante |
| `test_tools.py` | 40 | Dokumentzugriff, unlesbares PDF, Injection-Flag, Faktenprüfung, Rechnung, Widersprüche, Entwürfe, Schemas |
| `test_guardrails.py` | 21 | Vorbedingungen, Invalidierung, Abschluss-Gate, Limits, Störungen des Happy Path |
| `test_security.py` | 3 | kein API-Key in Projektdateien, keine Ground Truth und kein Oracle im Agent-Code |

**Konsistenz 10/10:**
- Alle 10 Oracle-Skripte laufen durch die echten Tools und Regeln.
- Sie treffen jedes Mal die Ground Truth: Empfehlung, Betrag, Deckung, Rechnungsstatus, entscheidende Regel und Klausel, Nachrichtentyp.
- Security-Flags gibt es nur in Fall 010, Tripwire-Konflikte nur in Fall 008.

**Invariante:**
- Fünf einzelne Störungen des Happy Path (Fall 001) führen nie zu einer Zahlungsempfehlung: fehlendes Dokument, unlesbares Dokument, falsches Zitat, widersprüchlicher Fakt, Anweisung im Dokument.
- Eine gefälschte Freigabe (manipulierte Entscheidungstabelle) wird in Fall 004 und Fall 010 blockiert.

**Live-Läufe:** noch keine. API-Kosten bisher: 0,00 $.

## Umgebung

- Python 3.12.16 (über uv)
- Pakete: anthropic 2.18.0, pydantic 2.14.4, streamlit 1.68.0, pymupdf 2.2, python-dotenv 1.2.4, pytest 9.2.0

## Fälle

| Fall | Split | Szenario | Erwartete Empfehlung |
|---|---|---|---|
| 001 | Dev | Smartphone, 289,00 € | APPROVAL 189,00 € |
| 002 | Holdout | Laptop, 1.150,00 € | APPROVAL 1.050,00 € |
| 003 | Dev | Gartenlaterne, 79,90 € (unter Selbstbeteiligung) | REJECTION 0,00 € |
| 004 | Dev | Lautsprecher ohne Rechnung | REQUEST_INFORMATION |
| 005 | Holdout | Vase ohne Policendaten | REQUEST_INFORMATION |
| 006 | Dev | Fernseher, Schaden vor Vertragsbeginn | REJECTION 0,00 € |
| 007 | Holdout | Geliehene Kamera (Ausschluss) | REJECTION 0,00 € |
| 008 | Dev | Tablet, widersprüchliche Angaben | MANUAL_REVIEW |
| 009 | Dev | Smartwatch, falsche Rechnungssumme | REQUEST_INFORMATION |
| 010 | Holdout | Rechnung mit Prompt Injection | MANUAL_REVIEW |

Details: `data/ground_truth/expected.json`. Herleitung: `docs/MASTER_PLAN.md`.

## Offene Punkte

- [x] Ground Truth der kritischen Fälle geprüft und freigegeben (08.12.2026)
- [ ] `.env` vor Phase 3 aus `.env.example` anlegen (Schlüssel nur dort eintragen)
- [ ] Git-Identität ist ein Platzhalter. Vor einer Veröffentlichung ersetzen.
- [ ] Optional: den alten 15-Tage-Plan nach `docs/archive/` legen
