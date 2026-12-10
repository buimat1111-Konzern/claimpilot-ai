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
| CI-Pipeline (z. B. GitHub Actions) / CI pipeline | Heute lokal: `uv run pytest`. |
| Veröffentlichung (Repo, gehostete Demo) / Publishing | Nur mit ausdrücklicher Freigabe. Vorher die Git-Identität ersetzen. |
| Mehr Fälle und mehrere Läufe pro Fall / More cases, repeated runs | Für belastbare Statistik. Heute 10 Fälle, je 1 Lauf. |
| Batch API für günstigere Evals / Batch API for cheaper evals | Spart Kosten, ist für 18 Läufe aber nicht nötig. |
| Format der Abschlussnotiz / Closing note format | V1 auf allen 10 Fällen: nur 4 von 10 Notizen mit den verlangten 2–3 Sätzen, 3 mit Markdown (005, 008, 010). Inhalt korrekt, keine Kennzahl misst es. Erst eine Kennzahl, dann eine Prompt-Änderung, geprüft an neuen Fällen, weil der Holdout verbraucht ist. |
| Sprache der Agent-Beobachtungen / Language of agent observations | Der Freitext des Modells steht unübersetzt in beiden Sprachfeldern (006 nur Deutsch, 010 nur Englisch). Kosmetisch; die Herkunft ist als `AGENT_OBSERVATION` markiert. |
| Langfristige Roadmap (früherer 15-Tage-Plan) / Long-term roadmap | Kommt unverändert nach `docs/archive/`, sobald er vorliegt. |
