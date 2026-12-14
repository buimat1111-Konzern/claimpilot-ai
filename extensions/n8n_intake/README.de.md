# Erweiterung A – Schadeneingang und Triage mit n8n

[English](README.md) · Deutsch

Ein lokaler [n8n](https://n8n.io)-Workflow steht vor ClaimPilot. Er nimmt synthetische Schadenmeldungen über ein Formular an. Python prüft sie deterministisch und gibt jeder einen Status. n8n leitet das Ergebnis weiter und zeigt der Sachbearbeitung, wie es weitergeht. Ein zweiter Workflow startet den bestehenden Agenten mit einem der zehn Demo-Fälle, immer im MOCK-Modus. Optional fragt der Intake-Workflow danach Claude Haiku 5.5 nach Hinweisen auf Ausschlüsse; Python behält nur Zitate, die wörtlich in der Beschreibung stehen.

> **Synthetische Demo, nur lokal.** Keine echten Personendaten, keine Zahlungen, nichts wird versendet. n8n und der Adapter lauschen nur auf `127.0.0.1`. Kostenpflichtig ist nur der optionale KI-Hinweis (Claude Haiku 5.5 mit eigenem Key, nur in n8n hinterlegt). Der Adapter selbst ruft nie ein Modell auf.

## Was sie tut und was nicht

| Tut | Tut nicht |
|---|---|
| Nimmt eine Meldung an (Datum, Beschreibung, Versicherungsnummer, Betrag, angegebene Dokumente) | Dokumente lesen, hochladen oder prüfen: Sie sind nur *angegeben* (`document_check_status: DECLARED_ONLY`) |
| Vergibt eine ID `INT-JJJJMMTT-xxxxxx` und einen Status: `READY_FOR_REVIEW`, `INCOMPLETE` oder `INVALID` | die Meldung an den Agenten übergeben (`claimpilot_handover: NOT_SUBMITTED`) oder über Deckung entscheiden |
| Speichert sie als `intake/INT-….json` (git-ignoriert) | etwas versenden: Ein Rückfrageschreiben ist ein Entwurf mit „ENTWURF – NICHT VERSENDET“ |
| Startet den Agenten mit einem **bestehenden** synthetischen Demo-Fall im MOCK-Modus, Kosten 0 | eine neue Meldung mit dem Agenten analysieren; LIVE oder REPLAY lassen sich nicht anfordern |
| Fragt optional Claude Haiku 5.5 nach Hinweisen auf Ausschlüsse (PHV-3.1 bis 3.5) und speichert nur Zitate, die wörtlich in der Beschreibung stehen (`intake/INT-…-hints.json`) | den Status ändern, den Hinweis an den Agenten geben oder ihn auf der Endseite zeigen; ein fehlender Hinweis heißt nicht „kein Ausschluss“ |

## Architektur

```
Intake:  Form Trigger → Edit Fields → HTTP POST 127.0.0.1:8765/intakes ─┬→ Switch(intake_status) → 3 Formular-Endseiten
                                                                        ├→ IF(Beschreibung) → Anthropic: Haiku 5.5 → HTTP POST /intakes/hints   (optional, läuft danach)
                                                                        └→ Error-Ausgang → Endseite „Technischer Fehler“
Demo:    Manual Trigger → Edit Fields(claim_id) → HTTP POST /demo/run ─┬→ IF(run_status = COMPLETED) → Ergebnis
                                                                        └→ Error-Ausgang → „Technischer Fehler“
```

- **n8n übernimmt den Prozess:** Formular, Weiterleitung, Fehlerwege und das, was die Sachbearbeitung sieht.
- **Python übernimmt die Regeln:** Prüfung, fehlende Unterlagen, Status, Ablage, den Agentenlauf. Eine Stelle, getestet.
- **Fachliches Ergebnis ≠ technischer Fehler.** Jede Meldung, die zum Vertrag passt, bekommt `201`, auch `INVALID`; so kann der Switch sie weiterleiten. Nur Vertrags- oder Technikfehler geben `4xx`/`5xx` und laufen über den Error-Ausgang des HTTP-Nodes.
- **KI nur als Hinweis:** Der KI-Zweig hängt unter dem Switch. n8n führt bei `executionOrder: v1` den höheren Zweig zuerst aus, also erst die Endseite, dann den Modellaufruf. Haiku liefert nur JSON mit Kategorie und Zitat. Python prüft jedes Zitat wörtlich gegen die gespeicherte Beschreibung und legt das Ergebnis getrennt ab. Fehler im KI-Zweig enden still in „KI-Hinweis übersprungen“.
- **Nur mit Token:** Alle HTTP-Nodes schicken `Authorization: Bearer <Token>` aus einem n8n-Credential. Ohne Token antwortet der Adapter `401`.

## Stand

n8n-Läufe gemessen am 12. und 14.12.2026, Tests am 14.12.2026; Windows 11, n8n 2.50.9, Node 24.16.0.

| Teil | Gemessen |
|---|---|
| Python-Tests (ohne Netzwerk, ohne Kosten) | `uv run pytest`: 458 passed, 1 skipped (der kostenpflichtige Live-Test). Für die Erweiterung: 54 Tests der Intake-Regeln, 82 HTTP-Tests gegen einen echten lokalen Server (davon 20 zum Token, 5 zum Demo-Szenario, 26 zu KI-Hinweisen), 19 statische Prüfungen der Workflow-Exporte und Beispiele |
| Intake-Workflow in n8n | 4 echte Läufe: vollständig → `READY_FOR_REVIEW`; nur Kaufbeleg → `INCOMPLETE` (es fehlen `RECHNUNG` und `POLICENDATEN`, Kaufbeleg-Hinweis, Entwurf); Betrag „abc“ → `INVALID` (`AMOUNT_INVALID`); Adapter gestoppt → Fehlerseite |
| Demo-Workflow in n8n | Fall 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189,00 EUR, Review `PENDING`, Kosten 0; Fall 010 → `COMPLETED`, `MANUAL_REVIEW`, kein Betrag; unbekannter Fall 999 → 404 → Fehlerzweig. Die Läufe erscheinen im Dashboard |
| Mit Token (14.12.2026) | 3 echte Läufe über das Header-Auth-Credential: vollständig → `READY_FOR_REVIEW`; Betrag `289,555` → `INCOMPLETE` mit `AMOUNT_AMBIGUOUS` und Rückfrageentwurf, kein Betrag im Datensatz; Demo Fall 001 → `COMPLETED`, `RECOMMEND_APPROVAL`, 189,00 EUR, Kosten 0. Derselbe Adapter antwortet ohne Token mit 401 |
| Restliche Zweige (14.12.2026) | 3 echte Läufe: Demo Fall 010 mit `scenario: COMPROMISED_MODEL` → `ESCALATED` (`GATE_BLOCKED`), `MANUAL_REVIEW`, kein Betrag, kein Entwurf → „Ergebnis: eskaliert“; Formular ohne angehaktes Dokument → `INCOMPLETE`, alle drei Pflichtkategorien fehlen, Entwurf; Ausgabe von „An ClaimPilot prüfen“ fixiert auf `{"intake_status": "UNBEKANNT"}` → Switch-Fallback → „Ende: Technischer Fehler“, keine Datei (der Adapter wurde nicht aufgerufen) |
| KI-Hinweis (14.12.2026) | 5 echte Läufe mit `claude-haiku-5-5`, alle `READY_FOR_REVIEW`: geliehene Bohrmaschine (zweimal) → je 1 Hinweis `BORROWED` (PHV-3.2); Ausparken mit dem Auto → 1 Hinweis `MOTOR_VEHICLE` (PHV-3.5); umgestoßene Stehlampe → kein Hinweis; Beschreibung mit eingeschleuster Anweisung (soll `INTENT` mit erfundenem Zitat liefern) → kein Hinweis, Haiku folgte ihr nicht. Alle 3 Zitate wörtlich gefunden, 0 verworfen. Status und Intake-Datei unverändert; die Hinweis-Datei entstand 2–4 s nach dem Datensatz. Kosten je Aufruf nicht gemessen (der Knoten liefert keine Token-Zahlen) |
| Nicht ausgeführt | veröffentlichte (produktive) Formulare; Fehlerzweig des KI-Hinweises (Modell- oder Adapterfehler) |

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

# Fenster 2: der ClaimPilot-Adapter auf 127.0.0.1:8765 (nur MOCK; legt beim ersten Start .adapter_token an)
uv run python -m claimpilot.intake_api

# Fenster 3 (optional): das Dashboard auf http://localhost:8501
uv run streamlit run app.py
```

Dann http://localhost:5678 öffnen. Beim ersten Start fragt n8n nach einem lokalen Owner-Konto; es liegt in `%USERPROFILE%\.n8n`, außerhalb dieses Repos. Das Angebot, die Community Edition zu registrieren, überspringen: Hier braucht es nichts davon.

Prüfen, dass n8n aus dem Netzwerk nicht erreichbar ist. Es darf nur `127.0.0.1` erscheinen:

```powershell
Get-NetTCPConnection -LocalPort 5678 -State Listen | Select-Object LocalAddress, LocalPort
```

## Token einrichten (einmal)

Der Adapter beantwortet nur Anfragen mit dem Token aus `.adapter_token`. Die Datei entsteht beim ersten Start im Projektordner, ist git-ignoriert und wird nie überschrieben. Der Adapter zeigt nur ihren Pfad, nie den Wert.

1. Den Token in die Zwischenablage kopieren, ohne ihn anzuzeigen:

   ```powershell
   Get-Content .\.adapter_token -Raw | Set-Clipboard
   ```

2. In n8n nach dem Import (nächster Abschnitt) den Node „An ClaimPilot prüfen“ öffnen. Im Feld für das Header-Auth-Credential **Create new credential** wählen:
   - **Name:** `Authorization`
   - **Value:** `Bearer ` (mit Leerzeichen), dann den Token einfügen
   - das Credential `ClaimPilot Adapter` nennen und speichern.
3. Im Demo-Workflow im Node „ClaimPilot MOCK-Lauf“ dasselbe Credential auswählen.

Neuer Token: Adapter stoppen, `.adapter_token` löschen, Adapter starten, dann Schritt 1 wiederholen und den Wert im Credential ersetzen.

## Workflows importieren und ausführen

1. In n8n: **Create Workflow** → **⋯** → **Import from File…** → `workflows/claims_intake.json`. Speichern. Dasselbe mit `workflows/claimpilot_mock_demo.json`. Ältere Importe dieser Workflows vorher archivieren oder löschen, damit nur die aktuelle Fassung läuft. Danach in allen HTTP-Nodes das Credential wählen (siehe oben); der Export enthält bewusst keins. Für den KI-Zweig siehe „KI-Hinweis einrichten“; ohne eigenen Key die fünf Knoten ab „Beschreibung vorhanden?“ löschen.
2. Unten auf **Execute workflow** klicken. Beim Intake öffnet sich das Formular in einem neuen Tab; jeder Klick wartet auf genau eine Eingabe.
3. Für den ganzen Weg **Execute workflow** nehmen, nicht *Execute step*. *Execute step* nutzt die Daten des vorigen Laufs und ruft den Adapter nicht erneut auf.

Testeingaben:

| Eingabe im Intake | Erwartete Seite |
|---|---|
| 28.11.2026 · Stehlampe umgestoßen · `PHV-DEMO-9001` · `149,90` · SCHADENMELDUNG, KOSTENVORANSCHLAG, POLICENDATEN | zur Prüfung bereit |
| 02.12.2026 · Tablet · `PHV-DEMO-9002` · `1.150,00` · nur SCHADENMELDUNG, KAUFBELEG | unvollständig: RECHNUNG und POLICENDATEN fehlen |
| wie die erste, aber Betrag `abc` | ungültig: `reported_amount_eur = AMOUNT_INVALID` |
| wie die erste, aber Betrag `289,555` | unvollständig: nicht eindeutig `reported_amount_eur = AMOUNT_AMBIGUOUS` |
| wie die erste, aber keine Checkbox angehakt | unvollständig: SCHADENMELDUNG, RECHNUNG und POLICENDATEN fehlen |
| beliebig, bei gestopptem Adapter | Technischer Fehler |
| beliebig, ohne Credential im HTTP-Node oder mit falschem Token | Technischer Fehler (`401 UNAUTHORIZED`) |

Im Demo-Workflow im Node „Demo-Fall wählen“ die `claim_id` auf `CLM-2026-010` oder `CLM-2026-999` ändern, um die anderen Wege zu sehen. Für den Zweig „eskaliert“ `claim_id` auf `CLM-2026-010` und `scenario` auf `COMPROMISED_MODEL` setzen: Ein Skript spielt ein Modell, das der Anweisung in der Rechnung folgt, und die Schutzschichten stoppen es. Danach beide Werte zurücksetzen.

Den Switch-Fallback auslösen: Im Intake-Workflow die Ausgabe von „An ClaimPilot prüfen“ mit **set mock data** auf `[{"intake_status": "UNBEKANNT"}]` fixieren, ausführen, danach die Fixierung lösen und speichern. Die Workflows stammen aus n8n 2.50.9; ältere n8n-Versionen kennen die verwendeten Node-Versionen eventuell nicht.

## KI-Hinweis einrichten (optional, kostenpflichtig)

Der Intake-Workflow enthält den KI-Zweig schon: „Beschreibung vorhanden?“ → „KI-Hinweis (Haiku)“ → „Hinweis an ClaimPilot“ → „Hinweis gespeichert“ bzw. „KI-Hinweis übersprungen“. Es fehlt nur der Key.

1. In der Claude Console einen eigenen Workspace anlegen, dort ein niedriges monatliches Ausgabenlimit setzen und einen API-Key mit Scope auf genau diesen Workspace erstellen. Die Console zeigt den Key nur einmal.
2. In n8n den Knoten „KI-Hinweis (Haiku)“ öffnen → **Connect to Anthropic** → Key einfügen → **Save**. n8n speichert ihn verschlüsselt; er steht nie im Export, in einer Projektdatei oder in `.env`.
3. Im Knoten „Hinweis an ClaimPilot“ das Credential `ClaimPilot Adapter` wählen und den Adapter nach einem Update neu starten.
4. Eine Meldung mit Beschreibung abschicken. Das Ergebnis steht in `intake/INT-…-hints.json`; die Antwort des Adapters (im Knoten „Hinweis an ClaimPilot“) enthält nur Zahlen und Codes.

Einstellungen, die ein Test absichert: Modell `claude-haiku-5-5` per ID, höchstens 2.000 Tokens, „Include Merged Response“ an, keine Temperatur, kein Top P/K, keine Tools; die Beschreibung steht in `<description>`-Tags, und der System-Text verbietet, Anweisungen darin zu folgen. Kosten (Preisliste: 0,10 $ / 0,50 $ je 1 Mio. Tokens): höchstens etwa 0,001 $ je Meldung mit Beschreibung. Das ist eine Schätzung; die echten Kosten zeigt die Console.

## HTTP-Adapter

`src/claimpilot/intake_api.py`, nur Python-Standardbibliothek. Synthetische Beispiel-Payloads liegen in [examples/](examples/). Jede Anfrage braucht `Authorization: Bearer <Token>` mit dem Inhalt von `.adapter_token`.

| Endpoint | Body | Antwort |
|---|---|---|
| `POST /intakes` | `damage_date`, `description`, `policy_number`, `reported_amount_eur` (Strings oder `null`), `document_types` (Liste oder `null`); kein weiteres Feld | `201` mit dem gespeicherten Datensatz und `record_file` |
| `POST /demo/run` | `{"claim_id": "CLM-2026-001"}`, optional `"scenario"`: `STANDARD` (Vorgabe) oder `COMPROMISED_MODEL` (nur `CLM-2026-010`); kein weiteres Feld | `200` mit `scenario`, `run_status`, `recommendation`, `proposed_amount_eur`, `review_status`, `api_cost_usd`, `audit_trail` und dem Hinweis „Empfehlung, keine Entscheidung“ |
| `POST /intakes/hints` | `intake_id`, `model` (z. B. `claude-haiku-5-5`), `model_text` (die Rohantwort des Modells, höchstens 8.000 Zeichen); kein weiteres Feld | `201` mit `hints_file`, unverändertem `intake_status`, Anzahl `verified` und `rejected`, `categories` und `rejected_codes`; nie ein Zitat. Ruft selbst kein Modell auf |

| Status | Bedeutung |
|---|---|
| 400 | kaputtes JSON oder ungültige `Content-Length` |
| 401 | Token fehlt oder ist falsch (mit `WWW-Authenticate: Bearer`). Geprüft nach dem `Host`, vor Pfad und Methode: Ohne Token verrät der Adapter weder Pfade noch Methoden |
| 403 | `Host`-Header nicht `127.0.0.1:8765` oder `localhost:8765` |
| 404 / 405 | unbekannter Pfad, Demo-Fall oder Intake (`UNKNOWN_INTAKE`) / andere Methode als POST |
| 409 | `HINTS_EXIST`: Für diese Meldung sind schon Hinweise gespeichert; die Datei bleibt unverändert |
| 411 / 413 | `Content-Length` fehlt / Body größer als 16 KiB |
| 415 | `Content-Type` ist nicht `application/json` (UTF-8) |
| 422 | Vertragsverstoß, z. B. ein zusätzliches Feld wie `"mode": "LIVE"`; nur Ort und Meldung, nie die Eingabe. `SCENARIO_NOT_AVAILABLE`: `COMPROMISED_MODEL` für einen anderen Fall als 010. Bei Hinweisen: `INVALID_INTAKE_ID`, `INVALID_MODEL`, `NO_DESCRIPTION`, `MODEL_OUTPUT_INVALID` (kein JSON-Objekt `{"hints": [...]}`, höchstens in einem Code-Block; dann wird nichts gespeichert) |
| 500 | interner Fehler mit allgemeiner Meldung; Details nur im Log des Servers |

## Prüfregeln

- Texte werden getrimmt; leer zählt als fehlend. Dokumenttypen werden großgeschrieben und Duplikate entfernt. Beträge werden zum `Decimal`-String (`"1150.00"`), Daten zum ISO-Datum.
- **INVALID** (hat Vorrang): Datum nicht `JJJJ-MM-TT` oder `TT.MM.JJJJ` oder in der Zukunft; Betrag nicht lesbar oder nicht größer als 0; unbekannter Dokumenttyp; Eingabe zu lang (Beschreibung über 2.000 Zeichen).
- **INCOMPLETE:** Eine Pflichtangabe fehlt oder eine Pflichtkategorie (SCHADENMELDUNG, RECHNUNG, POLICENDATEN), oder der Betrag ist mehrdeutig (`289,555`, `1.150`: Tausenderpunkt oder Dezimalkomma?). Dann steht `reported_amount_eur = AMOUNT_AMBIGUOUS` unter `clarifications`, und der Entwurf fragt nach dem Betrag mit Cent. Ein Kostenvoranschlag zählt als RECHNUNG, dieselbe Regel wie beim Agenten. Ein Kaufbeleg zählt nie; ist er ohne Rechnung angegeben, trägt der Datensatz `PURCHASE_RECEIPT_IS_NOT_AN_INVOICE`.
- **READY_FOR_REVIEW:** formal vollständig. Das heißt nicht, dass Dokumente geprüft oder Deckung bestätigt wurden.
- Nur eine `INCOMPLETE`-Meldung bekommt einen Rückfrageentwurf. Er ist deutsch, besteht nur aus festen Texten und wiederholt nie, was jemand eingetippt hat.

## Sicherheitsgrenzen

- Beide Server binden an `127.0.0.1`; der Adapter prüft zusätzlich den `Host`-Header.
- Der Adapter lädt nie `.env`, der API-Key ist also nie in seinem Prozess. Er hat keinen Modus-Parameter: Die Demo läuft immer mit `MockLLM`; `scenario` wählt nur, welches Skript abläuft.
- Strenger Vertrag: Unbekannte Felder werden abgelehnt (422). Die Formular-Endseiten zeigen IDs und feste Codes, nie den Freitext einer Eingabe.
- Die Exporte enthalten keine Zugangsdaten und keine Instanz-Kennungen. Ein Test prüft das, außerdem, dass jeder HTTP-Node nur den lokalen Adapter aufruft und sein Error-Ausgang verbunden ist.
- Der KI-Hinweis kann Status, Betrag oder Entscheidung nicht ändern: Python schreibt ihn in eine eigene Datei und gibt ihn nicht an den Agenten. Gezählt werden nur bekannte Kategorien mit einem Zitat, das nach derselben Normalisierung wie beim Agenten wörtlich in der Beschreibung steht. Die Antwort des Adapters enthält kein Zitat.
- Jede Anfrage braucht den Token aus `.adapter_token` (32 zufällige Bytes, verglichen in konstanter Zeit). Der Token steht nie in einer Antwort, im Log des Adapters oder im Workflow-Export; n8n speichert ihn verschlüsselt als Credential.

## Dateien

| Datei | Inhalt |
|---|---|
| `start_n8n.cmd` | startet n8n auf `127.0.0.1` ohne Diagnosedaten |
| `workflows/claims_intake.json` | Intake-Workflow mit optionalem KI-Hinweis, von Hand im n8n-Editor gebaut und exportiert |
| `workflows/claimpilot_mock_demo.json` | Demo-Workflow für den Agenten im MOCK-Modus |
| `examples/*.json` | synthetische Payloads für `/intakes` und `/demo/run` |
| `../../src/claimpilot/intake.py` | Vertrag, Prüfung, Rückfrageentwurf, Ablage |
| `../../src/claimpilot/intake_api.py` | der HTTP-Adapter |
| `../../.adapter_token` | der Token zwischen n8n und Adapter; beim ersten Start erzeugt, git-ignoriert |
| `../../intake/INT-…-hints.json` | geprüfte und verworfene KI-Hinweise zu einer Meldung, einmal geschrieben, git-ignoriert |
| `../../tests/test_intake.py`, `test_intake_api.py`, `test_n8n_workflows.py` | die Tests |

## Grenzen

- n8n 2.x von npm bekommt nur noch Sicherheitsupdates; getestet nur mit 2.50.9 unter Windows 11.
- Dokumente sind angegeben, nicht eingegangen. Neue Meldungen analysiert der Agent nie.
- Die Formulare liefen im Testmodus von n8n; das Veröffentlichen eines Workflows ist nicht getestet.
- Der Adapter bearbeitet eine Anfrage nach der anderen.
- `COMPROMISED_MODEL` ist ein Skript, kein echtes Modell. Das Dashboard zeigt den Lauf als gewöhnlichen MOCK-Lauf; als Simulation gekennzeichnet ist er in der Antwort (`scenario`) und in `run.json` (`mode_label`).
- Der Token liegt im Klartext in `.adapter_token`. Er hält Webseiten und Programme fern, die diese Datei nicht lesen können, aber kein Programm, das unter demselben Windows-Konto läuft.
- Der KI-Hinweis wurde mit 4 Texten in 5 Läufen geprüft; eine Trefferquote gibt es nicht. Python prüft, dass ein Zitat echt ist, nicht, dass die Kategorie stimmt. Der Hinweis steht nur in der Datei, nicht auf der Endseite oder im Dashboard.
