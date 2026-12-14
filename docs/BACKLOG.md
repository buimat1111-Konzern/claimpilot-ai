# BACKLOG – bewusst verschoben / deliberately postponed

Nicht Teil des heutigen MVP. Priorität hatten Funktion, Evaluation, Sicherheit und Fehlerverbesserung.
Not part of today's MVP. Priority was function, evaluation, safety and error improvement.

| Thema / Topic | Warum später / Why later |
|---|---|
| OCR für gescannte Dokumente / OCR for scanned documents | Heute nur Text-PDFs. Unlesbare Dokumente werden erkannt und angefordert. |
| Dokument-Upload im Dashboard / Document upload | Die 10 synthetischen Fälle reichen für Demo und Eval. |
| Datenbank / Database | JSON und JSONL reichen für Audit und Runs. |
| Multi-Agent-Architektur / Multi-agent architecture | Heute ein Single-Agent. Erst messen, dann aufteilen. |
| Zeitwertberechnung / Actual cash value (depreciation) | Demo-Vereinfachung PHV-4.3: Rechnungsbetrag ohne Abzug. |
| LLM-generierte Kundenschreiben / LLM-written letters | Heute geprüfte Vorlagen, Beträge nur aus dem State. |
| Hintergrund-Worker / Job queue | Heute läuft der Agent synchron mit Live-Anzeige. |
| CI unter Linux und macOS / CI on Linux and macOS | Seit 14.12.2026 laufen die Tests bei jedem Push unter Windows, wie die Entwicklung. Weitere Systeme erst bei Bedarf. |
| Veröffentlichung (Repo, gehostete Demo) / Publishing | Nur mit ausdrücklicher Freigabe. Vorher die Git-Identität ersetzen. |
| Mehr Fälle und mehrere Läufe pro Fall / More cases, repeated runs | Für belastbare Statistik. Heute 10 Fälle, je 1 Lauf. |
| Batch API für günstigere Evals / Batch API for cheaper evals | Spart Kosten, ist für 18 Läufe aber nicht nötig. |
| Länge der Abschlussnotiz / Closing note length | V2 (14.12.2026): 9 von 10 Notizen mit 2–3 Sätzen, keine mit Markdown (V1: 4 von 10). Offen: 001 mit 4 Sätzen; einzelne Sätze sehr lang (008: 805 Zeichen). Eine Längengrenze in Zeichen wäre die nächste Kennzahl, geprüft an neuen Fällen, weil der Holdout verbraucht ist. |
| Sprache der Agent-Beobachtungen / Language of agent observations | Der Freitext des Modells steht unübersetzt in beiden Sprachfeldern (006 nur Deutsch, 010 nur Englisch). Kosmetisch; die Herkunft ist als `AGENT_OBSERVATION` markiert. |
| Langfristige Roadmap (früherer 15-Tage-Plan) / Long-term roadmap | Kommt unverändert nach `docs/archive/`, sobald er vorliegt. |
| KI-Hinweis im Intake ausbauen / Extend the AI hint in the intake | Seit 14.12.2026 gebaut (Claude Haiku 5.5, nur geprüfte wörtliche Zitate, eigene Datei). Offen: Trefferquote an einem synthetischen Set mit bekannten Ausschlüssen messen; Hinweis im Dashboard zeigen; Kosten je Aufruf aus der Console erfassen; Ollama lokal (0 $, aber 3–5 GB und schwächer) als Alternative. |
| LIVE-Lauf über n8n / LIVE run through n8n | Heute nur MOCK. Ein LIVE-Lauf kostete gemessen 0,08–0,13 $; über n8n bräuchte er eine eigene Kostenbestätigung. |
| Neue Meldungen an den Agenten übergeben / Hand new reports to the agent | Heute sind Dokumente nur angegeben (`DECLARED_ONLY`), und der Agent arbeitet nur auf den 10 PDF-Fällen. Bräuchte Upload und Fallanlage. |
| Ticket-System oder E-Mail-Eingang / Ticket system or mail intake | Die Demo versendet nichts und hat keine echten Kanäle. |
| n8n 3.x | npm liefert nur die 2.x-Linie (nur Sicherheitsupdates); 3.x bräuchte Docker, das hier bewusst nicht genutzt wird. |
