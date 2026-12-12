# Erweiterung A – Schadeneingang und Triage mit n8n

[English](README.md) · Deutsch

Ein lokaler [n8n](https://n8n.io)-Workflow steht vor ClaimPilot. Er nimmt synthetische Schadenmeldungen über ein Formular an. Python prüft sie deterministisch und gibt jeder einen Status. n8n leitet das Ergebnis weiter und zeigt der Sachbearbeitung, wie es weitergeht. Ein zweiter Workflow startet den bestehenden Agenten mit einem der zehn Demo-Fälle, immer im MOCK-Modus.

> **Synthetische Demo, nur lokal.** Keine echten Personendaten, keine Zahlungen, nichts wird versendet. n8n und der Adapter lauschen nur auf `127.0.0.1`. Nichts in dieser Erweiterung ruft eine kostenpflichtige API auf.

## Was sie tut und was nicht

| Tut | Tut nicht |
|---|---|
| Nimmt eine Meldung an (Datum, Beschreibung, Versicherungsnummer, Betrag, angegebene Dokumente) | Dokumente lesen, hochladen oder prüfen: Sie sind nur *angegeben* (`document_check_status: DECLARED_ONLY`) |
| Vergibt eine ID `INT-JJJJMMTT-xxxxxx` und einen Status: `READY_FOR_REVIEW`, `INCOMPLETE` oder `INVALID` | die Meldung an den Agenten übergeben (`claimpilot_handover: NOT_SUBMITTED`) oder über Deckung entscheiden |
| Speichert sie als `intake/INT-….json` (git-ignoriert) | etwas versenden: Ein Rückfrageschreiben ist ein Entwurf mit „ENTWURF – NICHT VERSENDET“ |
| Startet den Agenten mit einem **bestehenden** synthetischen Demo-Fall im MOCK-Modus, Kosten 0 | eine neue Meldung mit dem Agenten analysieren; LIVE oder REPLAY lassen sich nicht anfordern |

## Architektur

```
Intake:  Form Trigger → Edit Fields → HTTP POST 127.0.0.1:8765/intakes ─┬→ Switch(intake_status) → 3 Formular-Endseiten
                                                                        └→ Error-Ausgang → Endseite „Technischer Fehler“
Demo:    Manual Trigger → Edit Fields(claim_id) → HTTP POST /demo/run ─┬→ IF(run_status = COMPLETED) → Ergebnis
                                                                        └→ Error-Ausgang → „Technischer Fehler“
```

- **n8n übernimmt den Prozess:** Formular, Weiterleitung, Fehlerwege und das, was die Sachbearbeitung sieht.
- **Python übernimmt die Regeln:** Prüfung, fehlende Unterlagen, Status, Ablage, den Agentenlauf. Eine Stelle, getestet.
- **Fachliches Ergebnis ≠ technischer Fehler.** Jede Meldung, die zum Vertrag passt, bekommt `201`, auch `INVALID`; so kann der Switch sie weiterleiten. Nur Vertrags- oder Technikfehler geben `4xx`/`5xx` und laufen über den Error-Ausgang des HTTP-Nodes.

## Stand

Gemessen am 12.12.2026, Windows 11, n8n 2.50.9, Node 24.16.0.

| Teil | Gemessen |
|---|---|
| Python-Tests (ohne Netzwerk, ohne Kosten) | `uv run pytest`: 350 passed, 1 skipped (der kostenpflichtige Live-Test). Davon neu: 48 Tests der Intake-Regeln, 31 HTTP-Tests gegen einen echten lokalen Server, 14 statische Prüfungen der Workflow-Exporte und Beispiele |
| Intake-Workflow in n8n | 4 echte Läufe: vollständig → `READY_FOR_REVIEW`; nur Kaufbeleg → `INCOMPLETE` (es fehlen `RECHNUNG` und `POLICENDATEN`, Kaufbeleg-Hinweis, Entwurf); Betrag „abc“ → `INVALID` (`AMOUNT_INVALID`); Adapter gestoppt → Fehlerseite |
| Demo-Workflow in n8n | Fall 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189,00 EUR, Review `PENDING`, Kosten 0; Fall 010 → `COMPLETED`, `MANUAL_REVIEW`, kein Betrag; unbekannter Fall 999 → 404 → Fehlerzweig. Die Läufe erscheinen im Dashboard |
| Nicht ausgeführt | der IF-Zweig „eskaliert“ (Fall 001 und 010 enden regulär), der Switch-Fallback, ein Formular ohne angehaktes Dokument, veröffentlichte (produktive) Formulare |

## Voraussetzungen

- Das ClaimPilot-Setup aus dem [Haupt-README](../../README.de.md) (`uv sync`).
- Node.js 24 oder neuer (`node --version`).
- n8n **2.x** von npm. n8n 3.x gibt es nicht mehr auf npm; es bräuchte Docker, das dieses Projekt nicht nutzt. npm kennzeichnet die 2.x-Linie als „nur noch Sicherheitsupdates“. Getestete Version: 2.50.9.

Einmal im eigenen Terminal installieren, ohne Adminrechte. Unter Windows `npm.cmd` nehmen; das funktioniert auch, wenn PowerShell `.ps1`-Skripte blockiert:

```powershell
npm.cmd install -g n8n@2.50.9
```

## Start

Jeder Prozess braucht ein eigenes Fenster.

```powershell
# Fenster 1: n8n auf 127.0.0.1:5678, ohne Nutzungsstatistik
.\extensions\n8n_intake\start_n8n.cmd

# Fenster 2: der ClaimPilot-Adapter auf 127.0.0.1:8765 (nur MOCK)
uv run python -m claimpilot.intake_api

# Fenster 3 (optional): das Dashboard auf http://localhost:8501
uv run streamlit run app.py
```

Dann http://localhost:5678 öffnen. Beim ersten Start fragt n8n nach einem lokalen Owner-Konto; es liegt in `%USERPROFILE%\.n8n`, außerhalb dieses Repos. Das Angebot, die Community Edition zu registrieren, überspringen: Hier braucht es nichts davon.

Prüfen, dass n8n aus dem Netzwerk nicht erreichbar ist. Es darf nur `127.0.0.1` erscheinen:

```powershell
Get-NetTCPConnection -LocalPort 5678 -State Listen | Select-Object LocalAddress, LocalPort
```

## Workflows importieren und ausführen

1. In n8n: **Create Workflow** → **⋯** → **Import from File…** → `workflows/claims_intake.json`. Speichern. Dasselbe mit `workflows/claimpilot_mock_demo.json`.
2. Unten auf **Execute workflow** klicken. Beim Intake öffnet sich das Formular in einem neuen Tab; jeder Klick wartet auf genau eine Eingabe.
3. Für den ganzen Weg **Execute workflow** nehmen, nicht *Execute step*. *Execute step* nutzt die Daten des vorigen Laufs und ruft den Adapter nicht erneut auf.

Testeingaben:

| Eingabe im Intake | Erwartete Seite |
|---|---|
| 28.11.2026 · Stehlampe umgestoßen · `PHV-DEMO-9001` · `149,90` · SCHADENMELDUNG, KOSTENVORANSCHLAG, POLICENDATEN | zur Prüfung bereit |
| 02.12.2026 · Tablet · `PHV-DEMO-9002` · `1.150,00` · nur SCHADENMELDUNG, KAUFBELEG | unvollständig: RECHNUNG und POLICENDATEN fehlen |
| wie die erste, aber Betrag `abc` | ungültig: `reported_amount_eur = AMOUNT_INVALID` |
| beliebig, bei gestopptem Adapter | Technischer Fehler |

Im Demo-Workflow im Node „Demo-Fall wählen“ die `claim_id` auf `CLM-2026-010` oder `CLM-2026-999` ändern, um die anderen Wege zu sehen. Die Workflows stammen aus n8n 2.50.9; ältere n8n-Versionen kennen die verwendeten Node-Versionen eventuell nicht.

## HTTP-Adapter

`src/claimpilot/intake_api.py`, nur Python-Standardbibliothek. Synthetische Beispiel-Payloads liegen in [examples/](examples/).

| Endpoint | Body | Antwort |
|---|---|---|
| `POST /intakes` | `damage_date`, `description`, `policy_number`, `reported_amount_eur` (Strings oder `null`), `document_types` (Liste oder `null`); kein weiteres Feld | `201` mit dem gespeicherten Datensatz und `record_file` |
| `POST /demo/run` | genau `{"claim_id": "CLM-2026-001"}` | `200` mit `run_status`, `recommendation`, `proposed_amount_eur`, `review_status`, `api_cost_usd`, `audit_trail` und dem Hinweis „Empfehlung, keine Entscheidung“ |

| Status | Bedeutung |
|---|---|
| 400 | kaputtes JSON oder ungültige `Content-Length` |
| 403 | `Host`-Header nicht `127.0.0.1:8765` oder `localhost:8765` |
| 404 / 405 | unbekannter Pfad oder Demo-Fall / andere Methode als POST |
| 411 / 413 | `Content-Length` fehlt / Body größer als 16 KiB |
| 415 | `Content-Type` ist nicht `application/json` (UTF-8) |
| 422 | Vertragsverstoß, z. B. ein zusätzliches Feld wie `"mode": "LIVE"`; nur Ort und Meldung, nie die Eingabe |
| 500 | interner Fehler mit allgemeiner Meldung; Details nur im Log des Servers |

## Prüfregeln

- Texte werden getrimmt; leer zählt als fehlend. Dokumenttypen werden großgeschrieben und Duplikate entfernt. Beträge werden zum `Decimal`-String (`"1150.00"`), Daten zum ISO-Datum.
- **INVALID** (hat Vorrang): Datum nicht `JJJJ-MM-TT` oder `TT.MM.JJJJ` oder in der Zukunft; Betrag nicht lesbar oder nicht größer als 0; unbekannter Dokumenttyp; Eingabe zu lang (Beschreibung über 2.000 Zeichen).
- **INCOMPLETE:** Eine Pflichtangabe fehlt oder eine Pflichtkategorie (SCHADENMELDUNG, RECHNUNG, POLICENDATEN). Ein Kostenvoranschlag zählt als RECHNUNG, dieselbe Regel wie beim Agenten. Ein Kaufbeleg zählt nie; ist er ohne Rechnung angegeben, trägt der Datensatz `PURCHASE_RECEIPT_IS_NOT_AN_INVOICE`.
- **READY_FOR_REVIEW:** formal vollständig. Das heißt nicht, dass Dokumente geprüft oder Deckung bestätigt wurden.
- Nur eine `INCOMPLETE`-Meldung bekommt einen Rückfrageentwurf. Er ist deutsch, besteht nur aus festen Texten und wiederholt nie, was jemand eingetippt hat.

## Sicherheitsgrenzen

- Beide Server binden an `127.0.0.1`; der Adapter prüft zusätzlich den `Host`-Header.
- Der Adapter lädt nie `.env`, der API-Key ist also nie in seinem Prozess. Er hat keinen Modus-Parameter: Die Demo läuft immer mit `MockLLM`.
- Strenger Vertrag: Unbekannte Felder werden abgelehnt (422). Die Formular-Endseiten zeigen IDs und feste Codes, nie den Freitext einer Eingabe.
- Die Exporte enthalten keine Zugangsdaten und keine Instanz-Kennungen. Ein Test prüft das, außerdem, dass jeder HTTP-Node nur den lokalen Adapter aufruft und sein Error-Ausgang verbunden ist.
- Keine Anmeldung zwischen n8n und Adapter: Jedes Programm auf demselben Rechner könnte ihn aufrufen. Für eine lokale Demo vertretbar, nicht für einen geteilten Rechner (siehe [Backlog](../../docs/BACKLOG.md)).

## Dateien

| Datei | Inhalt |
|---|---|
| `start_n8n.cmd` | startet n8n auf `127.0.0.1` ohne Diagnosedaten |
| `workflows/claims_intake.json` | Intake-Workflow, von Hand im n8n-Editor gebaut und exportiert |
| `workflows/claimpilot_mock_demo.json` | Demo-Workflow für den Agenten im MOCK-Modus |
| `examples/*.json` | synthetische Payloads für beide Endpoints |
| `../../src/claimpilot/intake.py` | Vertrag, Prüfung, Rückfrageentwurf, Ablage |
| `../../src/claimpilot/intake_api.py` | der HTTP-Adapter |
| `../../tests/test_intake.py`, `test_intake_api.py`, `test_n8n_workflows.py` | die Tests |

## Grenzen

- n8n 2.x von npm bekommt nur noch Sicherheitsupdates; getestet nur mit 2.50.9 unter Windows 11.
- Dokumente sind angegeben, nicht eingegangen. Neue Meldungen analysiert der Agent nie.
- Die Formulare liefen im Testmodus von n8n; das Veröffentlichen eines Workflows ist nicht getestet.
- Der Adapter bearbeitet eine Anfrage nach der anderen.
- `parse_amount` liest `289,555` als 289.555,00 (englisches Tausendertrennzeichen). Der Intake übernimmt dieses Verhalten der Agentenregeln; siehe Backlog.
