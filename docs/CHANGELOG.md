# Changelog — Agentic OS

Neueste Eintraege oben. Format: `## [YYYY-MM-DD] Kurztitel`

---

## [2026-12-30] Release v6.3.0 — Übergaben behalten ihren Inhalt, Hinweis bei langem Kontext, alte Aufgaben im Pflegelauf

- **Der mechanische Lauf ersetzt keine geschriebene Zusammenfassung mehr.** Nachtlauf und PreCompact überschrieben bisher `session-summary.md`, die zentrale Übergabe und den Board-Abschnitt, auch wenn sie nur „Uncommitted changes (n files)“ wussten. Jetzt gilt: nur uncommittete Dateien → alle drei bleiben, wie sie sind (eine fehlende Zusammenfassung wird angelegt). Neue Commits → der vorhandene Text bleibt, die Commits stehen in einem eigenen Abschnitt am Ende (`Since Then (automatic)`, in der Übergabe `Seitdem (automatisch)`, höchstens 10 Punkte). Im Board bleiben alle Zeilen, nur `Updated` und `Repo` werden erneuert, `State` bekommt einen Zusatz. Eine rein automatische Zusammenfassung wird wie bisher ersetzt. Regeln in `scripts/wrapup_parts/supplement.py`.
- **`reentry_check.py --json` nennt mit `summary_source`, wer die Zusammenfassung geschrieben hat:** `judged`, `supplemented`, `headless` oder `none`. Der Schlüsselsatz wächst damit auf fünf.
- **Einmaliger Hinweis bei langem Kontext:** Der vorhandene PostToolUse-Hook meldet dem Modell nach einer Dateiänderung, wenn die Sitzung über 200.000 Token Kontext liegt, und schlägt wrap-up und eine frische Sitzung am Aufgabenende vor. Einmal je Überschreitung, wieder scharf erst unter 80 % der Schwelle, still in Subagenten. `AGENTIC_OS_CONTEXT_HINT` setzt eine andere Schwelle, `off` schaltet ab.
- **Pflegelauf prüft lange unberührte Aufgaben** (`commands/maintain.md`, Step 3b): `scripts/stale_tasks.py` nennt offene Aufgaben ohne Änderung seit mehr als 30 Tagen, der Agent urteilt mit Beleg. `open_tasks.close` nimmt dafür auch `{id, reason}`, neu ist `open_tasks.keep` mit Begründung. Das Alter allein schließt nichts.
- Tests: neu `tests/test-stale-tasks.py`; neue Fälle in `test-wrapup-core.py`, `test-reentry-check.py` und `test-posttooluse-dirty-tracker.py`.
- `test-review-sweep.py` verglich ein Dateialter ab heute mit einem festen Stichtag und wäre seit dem 27.12.2026 immer rot; das Alter hängt jetzt am Stichtag.
- Skill-Version wrap-up 5.7. Versionierung: MINOR, neue Fähigkeiten und abwärtskompatible Felder (`kept`, `summary_source`).

## [2026-12-22] Release v6.2.4 — Befunde aus dem Review von 6.2.3

- **`codex-hook-trust.py` erkennt einen Austausch während der Freigabe:** Fehlt nach dem Schreiben ein Hook oder hat er einen anderen Prüfwert, endet das Skript mit Fehler. Bisher prüfte es nur die Hooks, die Codex dann noch nannte. Ein leeres `--events` ist ein Bedienungsfehler (Exit 2) und gibt nicht mehr alle Hooks frei.
- **`tests/run-all.sh` startet nur noch mit umgeleitetem Home** (`AGENTIC_OS_TEST_HOME`, gesetzt von `run-isolated.py`). Bisher ließ die Sperre ein Home ohne `.claude/projects` durch, obwohl dort echte Stores liegen können, etwa bei reiner Codex-Nutzung. Ein anderer Wert als `1` zählt nicht, und geerbte Sitzungsvariablen (`CLAUDE_*`, `AGENTIC_OS_*`) erreichen die Gruppen auch beim direkten Start nicht. Ohne Python bricht der Lauf ab, statt Gruppen zu überspringen.
- **Start-Hook:** Beide git-Abfragen von `reentry_check.py` teilen sich 5 Sekunden und entfallen, wenn der Hook schon 8 seiner 15 Sekunden verbraucht hat. Ein unmögliches Datum in `Last updated` fällt auf das Änderungsdatum zurück.
- Tests: Gruppen laufen nachweislich nebeneinander und nie mehr als erlaubt; die Hook-Auswahl folgt nachweislich `hooks.json`; `test-run-isolated.sh` braucht kein `timeout` mehr.
- Bekannte Grenze: Ein von außen angehaltener (nicht beendeter) Testprozess zählt nicht als belegter Platz und kann den Lauf aufhalten, aber nicht grün machen.
- Versionierung: PATCH, nur Fixes.

## [2026-12-22] Release v6.2.3 — Briefing warnt vor veraltetem Projektkontext, Testsuite parallel

- **Start-Briefing meldet einen veralteten `project-context.md`** (`reentry_check.py`, Zeile `KONTEXT VERALTET: …`), wenn die Datei mehr als 90 Tage älter ist als der letzte Commit. Es zählt die Zeile `Last updated`, sonst das Änderungsdatum. Bisher gab das Briefing den Stack daraus ungeprüft weiter und nannte dabei Skripte, die es nicht mehr gab. Der Schlüsselsatz von `reentry_check.py --json` bleibt gleich.
- **`tests/run-all.sh` lässt die Testgruppen parallel laufen**, jede in einem eigenen Home unter dem umgeleiteten. Standard ist die halbe Kernzahl, höchstens 6; `run-isolated.py --jobs N` ändert das, `--jobs 1` läuft nacheinander. Die Ausgabe bleibt in Listenreihenfolge, jede Gruppe nennt ihre Dauer. Eine abgebrochene Gruppe ohne Ergebnis zählt als Fehler.
- **`codex-hook-trust.py` liest die Events aus `hooks/hooks.json`** statt aus einer festen Liste, in der `preCompact` seit 6.1.0 fehlte. Kennt Codex einen dieser Hooks nicht, endet das Skript mit Fehler statt mit „Nichts zu tun“.
- Tests: neu `tests/test-codex-hook-trust.py`; `tests/test-run-isolated.sh` prüft, dass `run-all.sh` jedes Testskript genau einmal startet, und den Gruppenlauf selbst; neue Fälle in `test-reentry-check.py` und `test-session-start-briefing.sh`.
- Versionierung: PATCH, Fixes ohne neue Fähigkeit.

## [2026-12-21] Release v6.2.2 — Übergaben nennen den richtigen Agenten

- **Sitzungszusammenfassung, zentrale Übergabe und Status-Board nennen den Agenten aus dem Arbeitsmarker** (`agent_label` in `apply_wrapup.py`): Claude Code, Codex, beide oder „Unbekannt“. Bisher stand dort immer Claude Code, auch wenn Codex gearbeitet hatte.
- **PreCompact bleibt ausdrücklich mechanisch.** `precompact-last.json` trägt dafür `mode: headless` und `evaluation: disabled`; der Skill wrap-up sagt jetzt, dass eine solche Sicherung keine inhaltliche Auswertung ersetzt.
- Verworfen und nicht ausgeliefert: eine Auswertung im Hook mit einem kleinen lokalen Modell. In Proben sah sie nur einen kleinen Teil des Gesprächs, speicherte Aufträge als Entscheidungen und meldete trotzdem Erfolg.
- Tests: `test_agent_label` und eine Prüfung, dass der Hook Learnings, Entscheidungen und Aufgaben unverändert lässt, beide in `tests/test-wrapup-core.py`.
- Skill-Version wrap-up 5.6. Versionierung: PATCH, die Angabe des Agenten stimmt jetzt, neue Fähigkeiten kommen nicht dazu.

## [2026-12-14] Release v6.2.1 — MEMORY.md ohne Zeilen ohne id, Freigabegate gehärtet

- **`memory_index_projection.py` liest nur noch Zeilen mit echter id** (nicht leerer String oder Zahl). Bisher machte `str(e.get("id"))` aus jeder Zeile ohne id den Schlüssel „None“: zwei solche Zeilen fielen in einen Platz der id-Zuordnung, der Block druckte `[None]`, und eine zentrale Vorliebe ohne id erschien als `home:None` im Global-Abschnitt. Solche Zeilen bleiben unberührt in `learnings.json`, nur der Block zeigt sie nicht.
- Dokumentierter Randfall, nicht geändert: Steht der Nachfolger einer abgelösten Zeile hinter der Grenze `CAP = 20`, fehlt im Block sowohl die abgelöste Zeile als auch ihr Nachfolger; der Rückweg bleibt der Atlas und `learnings.json` (Zeile „n weitere approved“).
- **Freigabegate beider Projektionen gehärtet** (`projection_text.py`). Eine Lesart für Zeiger-Mitglieder (`pointer_members`): fehlendes oder `null` `derived_from` heißt keine Mitglieder, eine Liste aus Strings sind die Mitglieder, jede andere Form (String, Zahl, `false`, Objekt, Liste mit Nicht-String) sperrt den Zeiger. Bisher konnte ein numerisches Mitglied das Gate umgehen, und Gate und Ausgabe lasen einen String verschieden. Eine Gate-Tabelle (`gate_lookup`) für MEMORY.md und AGENTS.md: Kollidieren ids nach `str()` (`None`/`"None"`, `1`/`"1"`), hält jede unfreigegebene Regel ihren Schlüssel; in AGENTS.md fehlte dieser Schutz bisher. Ein `release`-Feld, das kein Objekt ist, gilt als nicht freigegeben, statt die Projektion abzubrechen. Die Zeigerauswahl bleibt für gültige Eingaben wie in 6.2.0.
- **Kein Abbruch mehr bei nicht kodierbarem Text** (einzelnes Surrogat aus einem von Hand bearbeiteten Store): `clean_text` ersetzt solche Zeichen im erzeugten Block durch `?`, beide Projektionen schreiben weiter.
- Bekannte Grenzen, unverändert gegenüber 6.2.0 (Folgerelease): Das Gate prüft nur direkte Mitglieder (keine Zeigerketten), nicht die Regel-Markierung des Zeigers selbst und keine abgelösten Regeln; der Global-Abschnitt gibt einen als Vorliebe markierten Zeiger ohne Gate aus; AGENTS.md listet Zeilen ohne id noch. Alle Fälle setzen einen von Hand geänderten Store voraus, `apply_wrapup.py` lehnt diese Formen ab.
- Tests: neue Prüfungen `test_id_less_rows` in `tests/test-memory-index-projection.py` (zwei Zeilen ohne id, leere id, id `null`, id-lose zentrale Vorliebe; eine Zahl-id wie `1.5` bleibt sichtbar); mit dem alten Skript rot, mit dem neuen grün.
- Prüfung: neun Codex-Runden ohne PASS; jede gefundene Lücke ist behoben oder oben als bekannte Grenze genannt, ein Vergleichslauf gegen 6.2.0 zeigt für die offenen Grenzen identisches Verhalten. Volle Suite grün.
- Versionierung: PATCH, weil der Fix kein neues Verhalten bringt, sondern das Verhalten korrigiert. Abweichung von der Regel „Bump im selben Commit wie die erste Änderung“: Der Fix stand ab dem 07.12. ohne Release auf `main`; die Version steht deshalb in einem eigenen Release-Commit nach den Fix-Commits.

## [2026-11-28] Release v6.2.0 — Gedächtnis zentral

Anlass: Analyse vom 28.11. (Plan `docs/plans/2026-11-28-gedaechtnis-zentral-6.2.0.md`). Das Codex-Gedächtnis gibt es einmal je Rechner, wrap-up kopierte es aber in den Store jedes Projekts: 2.216 lebende Codex-Zeilen in 42 Stores, davon 1.507 abgelehnt, die Atlas und Prelude trotzdem ausspielten. Vorlieben des Nutzers lagen je Projekt.

- **Codex-Ingest nur noch in den zentralen Store** (`~/.agent-memory`, aufgelöst wie das Zentralprofil). Pass 3 des Ingests zieht keine geschützte Zeile mehr zurück (Zeiger-Mitglied, Quelle eines lebenden Regel-Learnings, Ziel einer Nachfolgerkette; Ausgabe `n guarded`).
- **`ingest_codex_memory.py <store> --release-copies --central <zentral> [--dry-run]`** blendet alte Codex-Kopien eines Projekt-Stores aus (`superseded_by = moved:central`, nichts gelöscht, Text unverändert). Abgelehnte Kopien werden ausgeblendet und behalten `rejected` (eine ausgeblendete Zeile wird nie gebrückt, das Veto wirkt weiter). Sichtbar bleiben freigegebene Kopien und geschützte Zeilen. Schreibt nur den Projekt-Store unter seiner Sperre, rendert `learnings.md` bei jedem Lauf mit ausgeblendeten Zeilen (Reparatur nach einem Abbruch), verweigert den zentralen Store selbst und einen fehlenden zentralen Store.
- **Vorlieben zentral:** Learnings mit Tag `vorliebe` schreibt wrap-up in den zentralen Store, vor dem Projekt-Applier. Im Projekt bleiben Vorlieben mit `duplicate_of`, mit projektlokaler Quelle (`derived_from` wie `L12`) und Regel-Learnings (Flag oder ein Regel-Tag des Schreibers, Plural eingeschlossen). Lehnt der zentrale Store vor dem ersten Byte ab oder überspringt er eine Vorliebe als Dublette einer Zeile, die keine lebende Vorliebe ist, geht sie an ihrer Stelle im Plan ins Projekt; ein unklarer Stand bricht ab (Exit 2, kein Marker, nichts im Projekt). Die Meldung zählt, was wirklich lebend gespeichert ist. `RULE_TAGS` des wrap-up ist jetzt die Menge des Schreibers (auch für den Cap).
- **MEMORY.md: Abschnitt „Global (zentraler Store)“** mit bis zu 5 zentralen Vorlieben, ohne Codex-Zeilen, ohne zentral abgelehnte und ohne Zeilen, die das Projekt per Veto abgelehnt hat (Text oder Kurzfassung gleich, gleiche Ingest-Herkunft, Umformulierung ab Jaccard 0,45). Ein unlesbarer zentraler Store baut den Block ohne den Abschnitt. wrap-up reicht seinen zentralen Store an die Projektion durch.
- **MEMORY.md je git-Repo (F11):** Der Pfad folgt dem Hauptcheckout (`git rev-parse --git-common-dir`, geerbte `GIT_*`-Variablen entfernt), wie die Claude-Code-Doku es beschreibt; Worktree- und Unterordner-Stores schreiben den Block des Repos nicht.
- Bekannte Grenze: Eine zentrale Vorliebe, die später abgelehnt oder abgelöst wird, steht in anderen Projekten bis zu deren nächster Projektion (`docs/follow-ups.md`).
- Prüfung: acht Codex-Runden; Runde 1–7 FAIL (u. a. Verschmelzen von Vetos über Stores, verworfen zugunsten des Ausblendens nur im Projekt), Runde 8 PASS auf `8b68668`. Neue Tests in `test-wrapup-judge.py` (157), `test-ingest-codex-memory.py`, `test-memory-index-projection.py`; volle Suite grün. Skill-Version wrap-up 5.5.
- Begleitend in `~/AI/tools` (`memory_hygiene.py`): Gutachter-Rate als Wirkungsmaß für Ziel A (Basis 52,2 %, Schwelle 60 %, Trend über 4 Wochen).

## [2026-11-28] Release v6.1.0 — PreCompact-Sicherheitsnetz

- **Neuer Command-Hook PreCompact:** Vor jedem Compacten läuft der mechanische Teil des Wrap-ups für das Projekt der Sitzung (`scripts/precompact-consolidate.py` → `wrapup_core.py apply --headless --live-session <sid>`): Iterationen aus git und Dirty-Dateien, Session-Summary, zentraler Handoff, Board, Wiki-Notiz, Marker. Anlass: Eine Sitzung, die tagelang läuft, ist nie „ruhig“, also verschob der Nachtlauf ihren ganzen Store jede Nacht (`deferred(store not quiet)`), und es sammelten sich vier unkonsolidierte Sitzungen.
- **`--live-session <sid>`** (nur headless): Die aufrufende Sitzung ist von den Sperren „aktiv“ und „nicht ruhig“ ausgenommen, weil sie pausiert, solange ihr PreCompact-Hook läuft (kein Werkzeugaufruf kann schreiben). Jede andere Dirty-Sitzung des Stores muss beide Sperren weiter bestehen: Die Konsolidierung setzt alle Dirty-Dateien zurück, und eine parallel laufende Sitzung darf ihr Flag nie verlieren. Danach geschriebene Dateien zählen als echte Arbeit (nach einem headless-Stempel gibt es keinen Schwanz).
- Nie headless, wie im Nachtlauf: Learnings, Decisions, Identität. Der Hook gibt nichts aus, ist fail-soft (Exit 0) und legt nie einen Store an. Aus: `AGENTIC_OS_PRECOMPACT=off` oder `.agent-memory/working/precompact.off`. Letztes Ergebnis: `.agent-memory/working/precompact-last.json`.
- Tests: 12 neue Prüfungen in `tests/test-wrapup-core.py` (Ausnahme nur für die benannte Sitzung, parallele aktive oder nicht beendete Sitzung sperrt weiter, beendete wird mitkonsolidiert, Hook samt Aus-Schaltern und Fail-soft); Gegenprobe ohne Ausnahme: 7 rot.

## [2026-11-26] Release v6.0.3 — Vorlieben mit Bedingung oder Begründung

- **wrap-up schreibt eine Vorliebe des Nutzers mit ihrer Bedingung oder Begründung.** Wie jemand arbeiten, informiert oder gefragt werden will, ist ein Learning, sobald es über die Sitzung hinaus gilt. Der Text nennt dann die Bedingung oder den Grund in den Worten des Nutzers („X, weil Y“, „X, aber nur wenn Y“) und trägt den Tag `vorliebe`. Anlass: Eine Prüfung früherer Sitzungen fand Vorlieben, die im Gedächtnis standen, deren Bedingung aber fehlte (etwa „Dienst abschalten ja, aber das System muss merken, wenn er fehlt“). Die Bedingung ist der Teil, den eine spätere Sitzung nicht rekonstruieren kann. Die Obergrenze von 3 Learnings je Sitzung und die Mindestwichtigkeit 3 bleiben.
- Skill-Version wrap-up 5.4. Keine Änderung an Skripten, Store-Format oder Plan-Schema.

## [2026-11-26] Release v6.0.2 — Restbefunde aus der Abnahme von 6.0.0

- **Der Pflegelauf-Stempel zählt Learnings nicht mit, die ab dem Startdatum des Laufs datiert sind.** Bisher zählte `id_keys` die ganze Datei am Ende des Laufs, also auch ein Learning, das eine andere Sitzung während eines mehrtägigen Laufs schrieb; der nächste Auslöser hielt es für alt. Jetzt zählt es als neu. Ein Learning ohne lesbares Datum bleibt in der Basis (als neu gezählt käme es nach jedem Lauf wieder).
- **Gezählt werden Learnings, nicht Texttreffer `"id"`.** Neu: `scripts/learning_count.py` liest `learnings.json` ein und zählt die Learning-Zeilen; `memory-thresholds.sh` (Auslöser und Obergrenze 1000) und der Stempel nutzen dieselbe Zählung. Ein Tag `"id"`, ein `\"id\":` im Text oder eine ungewöhnliche Formatierung ändern die Zahl nicht mehr. Ohne Python oder bei unlesbarer Datei zählt das Skript wie bisher im Text (`"id"`-Schlüssel); das Skript läuft dadurch rund 50 ms länger (im Start-Hook im Hintergrund). Neue Stempel tragen `"zaehlung": 2`; ein älterer Stempel ohne dieses Feld wird bis zum nächsten Pflegelauf mit der alten Zählung verglichen. In allen 118 Stores dieses Rechners sind beide Zählungen gleich (kein Tag `"id"`).
- **Die Lückenliste meldet `teilweise`, wenn die Sitzung älter ist als ihr Lesefenster.** `prelude_gaps` liest heute und die drei UTC-Tage davor; hat die Sitzung davor Einträge oder ist ein älterer Tagesordner nicht lesbar, heißt der Status `teilweise: Einträge vor <Datum> nicht gelesen` statt `ok`, und die schon gefundenen Lücken bleiben erhalten. Die Prüfung sieht nur Dateinamen (die ersten acht Zeichen der Sitzungs-ID); eine andere Sitzung mit demselben Anfang kann die Liste ebenfalls als `teilweise` markieren. wrap-up nennt jeden Status außer `ok` im Bericht.
- **Der Pflegelauf verweigert `gegenstandslos` auf der Quelle eines Regel-Learnings.** Steht ein Learning in `derived_from` eines Regelvorschlags im selben Plan oder eines lebenden Regel-Learnings (Flag oder Regel-Tag), lehnt `apply_wrapup.py` `obsolete` darauf ab; die Regel behielte sonst keinen sichtbaren Beleg. `doppelt`/`überholt` mit lebendem Nachfolger bleibt erlaubt.
- **Ein `user_md_retire` mit zentralem Profil scheitert nicht mehr an einer kaputten zentralen Kandidaten-Queue.** Er liest sie nicht; vorab geprüft wird sie jetzt nur noch für Pläne, die sie lesen (`identity_expire`, `corrections.profile_candidates`, `user_md_supersede`). Die Angabe zu 6.0.0 unten nannte `user_md_supersede` nicht.
- **wrap-up zählt das alte Feld `summary.handoff.active_patterns` unter `ignored_sections`.** Es wurde schon bisher nicht geschrieben, aber still übergangen.
- session-bootstrap zeigt unter HEALTH nur noch die PFLEGELAUF-Zeile; die THRESHOLD-Zeilen stehen schon im Start-Briefing.
- Jede Änderung hat einen Test, der mit dem alten Verhalten rot ist (Gegenprobe je Punkt).

## [2026-11-25] Release v6.0.1 — Testlauf ohne geerbte UTF-8-Einstellung

- **`tests/run-isolated.py` setzt keine Python-Kodierung mehr und entfernt geerbte `PYTHONIOENCODING`/`PYTHONUTF8`.** Bisher gab der Runner den Tests `PYTHONIOENCODING=utf-8` mit, der Testlauf des Exports dagegen nicht. Ein Test, der ein Zeichen außerhalb von cp1252 ausgibt (etwa „→“), ohne selbst UTF-8 zu wählen, war deshalb in der Suite grün und scheiterte erst beim Release mit `UnicodeEncodeError` (cp1252 unter Windows). Jetzt entfernen Runner und Export-Testlauf dieselben zwei Variablen; bei umgeleiteter Ausgabe (Agenten-Läufe, Export) zeigt die Suite den Fehler. In einer interaktiven Windows-Konsole schreibt Python UTF-8, dort bleibt er unsichtbar. Gegenprobe: Der Kern-Test ohne seine `reconfigure`-Zeile ist im Runner rot (`UnicodeEncodeError` bei „→“), mit ihr grün; die volle Suite ist grün, kein weiterer Test war betroffen.
- **Public-Commits tragen die GitHub-noreply-Adresse.** Der Export schrieb eine feste private Adresse als Autor; GitHub lehnte den Push ab (GH007). Die Adresse kommt jetzt über `GIT_AUTHOR_*`/`GIT_COMMITTER_*` des Commit-Prozesses, so dass auch geerbte Variablen oder `author.email` sie nicht ersetzen. Tests prüfen Autor und Committer einzeln gegen die noreply-Adresse, auch mit fremder geerbter Git-Identität.

## [2026-11-25] Release v6.0.0 — Schlank: Learnings erreichbar, Wiedereinstieg im Projekt

MAJOR: Skills und Commands entfallen, wrap-up-Plansektionen ändern sich. Jeder verbleibende Baustein dient einem von zwei
Zielen (Learnings global erreichbar halten, im Projekt wissen, wo man steht) oder schützt den Store. Gestrichen wird Code,
nie Daten.

### Entfernt

- **Pattern-Mechanik:** Skill `pattern-extractor`, `scripts/extract_patterns.py`, Pattern-Zähler und -Hinweis im
  Start-Hook, die Pattern-Felder in session-bootstrap, maintain und status, der Pattern-Schritt von obsidian-sync und das
  Feld `patterns_found` der Session-Note. Neue Stores bekommen weder `patterns/` noch `generated-skills/`.
- **Fehlerprotokoll:** wrap-up und `/agentic-os:log` schreiben `iterations/errors.json` nicht mehr; die Datei wird auf
  jedem Schreibweg abgelehnt wie `patterns.*`. Start-Briefing, session-bootstrap und status zählen keine Fehler mehr, die
  Statistik in `session-summary.md` nennt nur noch die Iterationen.
- **Identity-Ernte:** Kandidaten wachsen nicht mehr, nichts wird in `user.md` übernommen, die Gates in session-bootstrap
  entfallen; session-bootstrap ist ohne Ausnahme read-only. Profil, Changelog und die sechs Briefing-Zeilen bleiben
  lesend; eine Profiländerung geht weiter nur über `user_md_supersede` und `user_md_retire` mit geprüftem Zitat.
- **Restore aus Archiven:** `scripts/restore_plan.py` und maintain Step 5b. Ein Plan mit `restore` wird vor allen anderen
  Prüfungen abgelehnt (Exit 2, „removed in 6.0.0“).
- **Einmalläufe und Meldungen ohne Leser:** `scripts/harvest_backfill.py`, `scripts/migrate_identity.py`,
  `scripts/cost-trace.sh` und die Eskalationsmarker `working/escalations-<sid>.json`. wrap-up misst Kosten nur noch über
  `measure_session_cost.py`, ohne Schätzwert.
- **`/agentic-os:memory-audit`:** Staleness geht in die Kandidaten des Pflegelaufs auf (fällige und nicht
  verankerte Learnings).
- **Eigener Bericht von `review_sweep.py` in wrap-up:** wrap-up schreibt `working/review-sweep.md` nicht mehr, und
  `reports.review_sweep` entfällt. `review_sweep.py` bleibt Kandidatenquelle des Pflegelaufs (`--candidates-json`);
  der Schlusssatz von `--report` verweist auf `/agentic-os:maintain`.

### Geändert

- **`/agentic-os:maintain` ist der Pflegelauf.** Kandidaten: ähnliche Paare über den Atlas (nur im eigenen Projekt; ohne
  Atlas entfällt die Paarsuche), fällige Learnings aus `review_sweep.py --candidates-json` und nicht verankerte aus
  `learnings_lifecycle.py propose --skip-reviewed`. Der Agent urteilt je Kandidat (doppelt, überholt, gegenstandslos,
  verwandt, global, bleibt) und meldet je Urteil eine Zeile; es gibt keine Prüfkarten und keine `[j/n]`-Fragen. Die
  Paarmenge lässt abgelehnte und zurückgezogene Learnings (`bridge_status` rejected/retired) aus, Atlas-Treffer mit
  `outside_filter: true` (andere Stores) werden vor der Paarbildung verworfen. Geschrieben wird in Paketen zu 30 über
  `apply_wrapup.py`, der Stempel erst im letzten Plan eines vollständigen Laufs. Das erste Paket eines Laufs läuft mit
  `--snapshot` (unter dem Lock, nach der Planprüfung; scheitert die Kopie, schreibt der Lauf nichts), alle weiteren
  ohne, damit die Aufbewahrung den Schnappschuss nicht verdrängt. Er ist der Rückholpunkt des ganzen Laufs und steht im
  Bericht; ist er inzwischen aufgeräumt, sagt der Bericht das und nennt `update_log` (`old`/`new`) als Rückweg. Ein abgebrochener Lauf wird fortgesetzt, ohne
  fällige Learnings zu verlieren: Die Wiederaufnahme-Regel gilt nur für die Atlas-Paarmenge, und
  `propose --skip-reviewed` lässt ein `bleibt`-Learning nur aus, solange sein `review_after` in der Zukunft liegt.
  Kritische globale Regeln laufen weiter über das rule_class-Gate. Die JSON-Reparatur bleibt der einzige Schritt des Owners.
  Der Applier verweigert `superseded_by`/`obsolete` auf Regel-Learnings (Flag oder Regel-Tag, auch ältere Zeilen ohne
  Flag), Zeigern und deren Mitgliedern, auf einem Learning, das Nachfolger eines anderen ist (auch paketübergreifend),
  und bei freigegebenem Feedback jeden Nachfolger, der nicht selbst freigegebenes Feedback ist.
- **Schwellen erscheinen nur noch im Start-Briefing.** `memory-thresholds.sh` meldet zusätzlich
  `PFLEGELAUF: n neue Learnings seit <Datum>`, sobald seit dem letzten Stempel 30 Learnings dazugekommen sind (ohne
  Stempel zählt der ganze Store). wrap-up meldet keine Schwellen mehr und empfiehlt den Pflegelauf nur, wenn er fällig ist
  (`pflegelauf_due` im `pre`); session-bootstrap und status zeigen die Zeile ebenfalls. Nur die `PFLEGELAUF`-Zeile
  verweist auf `/agentic-os:maintain`; die übrigen `THRESHOLD`-Zeilen nennen keinen Befehl mehr, weil der Pflegelauf
  an diesen Zählungen nichts ändert.
- **MEMORY.md zeigt nur Regelzeiger und freigegebene Feedback-Learnings** (`kind: feedback`, Deckel unverändert). Die
  übrigen Learnings holt Claude Code über den Atlas auf Abruf; die AGENTS.md-Projektion bleibt unverändert. Die
  Statuszeile der Projektion zählt `pointers` und `feedback`.
- **wrap-up verlangt nur noch `summary`.** Alte Sektionen werden ignoriert und gezählt (siehe Migration);
  `identity_status_line` entfällt, neu ist `ignored_status_line`. Handoff Mode rendert kein `Active patterns` mehr.
- **session-bootstrap ist kürzer** (rund 240 statt 375 Zeilen): Er läuft auf Abruf und liefert, was der Hook nicht
  liefert (Status-Board, Key Learnings, Wiki-Kontext, Sharepoint-Pull), ohne Soul- und Identity-Schritte.
- `apply_wrapup.py` prüft die eingefrorene Kandidaten-Queue vorab nur noch für einen Plan, der sie liest
  (`identity_expire`, `corrections.profile_candidates`); eine kaputte Queue blockiert keinen anderen Plan mehr.

### Neu

- **Plansektion `learning_updates`:** setzt `superseded_by` (oder hebt es mit `null` auf) oder `review_after`, nie den
  Text; jede Änderung steht mit Grund, Feld, altem und neuem Wert in `update_log` (`field`, `old`, `new`), so lässt
  sich jedes Urteil einzeln zurücknehmen. Vor dem ersten Byte abgelehnt: `superseded_by` auf rule_class-Learnings,
  Regelzeigern und deren Mitgliedern; Ziele, die selbst Zeiger, abgelehnt, zurückgezogen oder nicht freigegebene Regeln
  sind; Ketten, Paare, fehlende oder zu lange Gründe. Ein wrap-up-Plan mit `learning_updates` oder `pflegelauf_stamp`
  wird abgelehnt (Exit 2); beide gehören zu `/agentic-os:maintain`.
- **Urteil „gegenstandslos“:** Ein Learning über Mechanik, die abgebaut ist (etwa Pattern-Sync), geht ohne
  Nachfolger aus der aktiven Sicht: `learning_updates` `{"id", "obsolete": true, "reason"}` setzt
  `superseded_by = "obsolete:pflegelauf-<Datum>"` mit Eintrag in `update_log`; gelöscht wird nichts (D-021),
  zurück geht es mit `superseded_by: null`. Dieselben Sperren wie bei `superseded_by` (rule_class, Regelzeiger und deren
  Mitglieder) plus: nicht auf ein schon abgelöstes Learning. Zählung `tally.learning_updates.obsolete`.
- **Plansektion `pflegelauf_stamp`:** schreibt `working/pflegelauf.json` (`date`, `id_keys`), die Basis der
  PFLEGELAUF-Zeile.
- `review_sweep.py --candidates-json` (lesend, `[{id, reason}]`) und `learnings_lifecycle.py propose --skip-reviewed`
  als Kandidatenquellen des Pflegelaufs.
- **Lückenliste im Brief (`prelude_gaps`, 2026-11-20):** `wrapup_core.py pre` liest das Protokoll des Mods
  prelude-gate (nur lesend) und listet bis zu 15 Prompts dieser Sitzung, zu denen das Gate kein Learning behielt.
  Der Judge macht aus übertragbaren Lösungen dazu Learnings mit Tag `luecke` (innerhalb der Obergrenze 3).
  Einstellung: `config.json` → `prelude_log_dir`, sonst `AGENTIC_OS_PRELUDE_LOG_DIR`; ohne sie steht
  `nicht eingerichtet` im Brief. Modul `scripts/wrapup_parts/prelude_gaps.py`, Entwurf
  `docs/superpowers/specs/2026-11-20-prelude-luecken-design.md`.

### Migration

- **Alte wrap-up-Sektionen werden ignoriert, nicht abgelehnt.** Ein Plan mit `identity`, `user_candidates` oder `errors`
  in einer Iteration läuft durch; für diese Teile wird nichts geschrieben, `tally.ignored_sections` nennt sie, dazu die
  Zeile `Ignoriert (6.0.0): …`. Leere Listen zählen nicht. So scheitern ältere Skill-Fassungen in anderen Projekten nicht;
  nach 6.x wird daraus eine Ablehnung.
- **Vorhandene Store-Dateien bleiben unangetastet:** `patterns.json`/`patterns.md`, `errors.json`,
  `working/user-candidates.json` und die zentrale Kandidaten-Queue, `soul-candidates.md`, alle `*-archive-*`-Dateien und
  `generated-skills/`. Keine von ihnen wächst mehr; einzige Ausnahme ist `soul-candidates.md`, wenn ein alter Aufrufer
  die Sektion `soul_candidates` noch sendet (seit 5.11.0 plant sie kein Skill, niemand liest die Datei). Die Kandidaten-Queue ist nicht ganz still: `identity_expire` und
  `corrections.profile_candidates` lesen und ändern sie weiter, `preprocess_state.py` liest sie für die Schlüsselliste
  und die Identity-Zusammenfassung.
- Ein Plan mit `restore` wird abgelehnt; Archivzeilen holt nur eine Version vor 6.0.0 zurück.

## [2026-11-15] Release v5.14.1 — Regel-Freigabe per Go in eigenen Worten

- **Ein Regel-Learning gibt der Owner mit einem Go in eigenen Worten frei, nicht mehr mit zwei Sätzen.** Das Feld in `rule_releases` heißt jetzt `owner_go` und wird mit unverändertem Wortlaut gespeichert (`release.owner_go`; Leerraum und Zeilenumbrüche werden wie bei allen Feldern zu einfachen Leerzeichen). Geprüft werden mindestens drei Wörter mit Buchstaben oder Ziffern (ein nacktes „Go“ reicht nicht, „Go . .“ auch nicht), höchstens 400 Zeichen und dass es keine Kopie des Erklärbogens oder der Regel ist; die Satzzählung entfällt. Ein Plan mit dem alten Feld `two_sentences` wird abgelehnt, bevor etwas geschrieben wird, auch bei einer Ablehnung (`status: rejected`); ein Test prüft das an einem gemischten Plan Byte für Byte über alle Store-Dateien. Ein Go darf Wörter der Regel aufgreifen; abgelehnt wird nur eine fast vollständige Kopie von Erklärbogen oder Regel. Freigaben, die schon im Store stehen, behalten ihr `two_sentences`. Erklärbogen-Vorlage, `judge-rules.md` und `wrapup-schemas.md` sind nachgezogen. Der Weg über das Zweitmodell bleibt unverändert.
- **Der Stand-Abgleich zählt Tasks in Arbeit als offen.** Offen ist jetzt jeder Task, dessen Status ihn nicht beendet (`done`, `closed`, `cancelled`, `deferred`), also auch `in_progress` und unbekannte Status; vorher galten nur `open` und `blocked`. Die Liste ist dieselbe wie im Briefing, ein Test hält beide gleich.
- **Eine Konsolidierung bricht nicht mehr an einem kaputten Merker ab.** Ist `touched_files` in einem dirty-Merker keine Liste, zählt `apply_wrapup.py` dafür 0 Dateien, statt mit `TypeError` zu enden.
- Tests: Der Tagesgrenzen-Test des Stand-Abgleichs prüft das `--since`-Argument an git direkt und hängt nicht mehr von der Uhrzeit des Laufs ab; `test-reentry-check.py` räumt seine Temp-Projekte weg, auch die schreibgeschützten Git-Objekte unter Windows.
- Doku: `skills/DEPENDENCIES.md` und session-bootstrap nennen die zwei schmalen Schreibwege (User-Kandidaten-Gate auf `j` über `apply_wrapup.py`, Eskalationsnotiz) statt „ohne Ausnahme read-only“.

## [2026-11-12] Release v5.14.0 — Stand-Abgleich beim Start

- **Das Briefing sagt, ob es hinter dem Repo zurückliegt.** Neu: `scripts/reentry_check.py`. Es liest die Datumszeile von `session-summary.md` (`*Date: …*`, `*Datum: …*`, auch `**Date:**`, ohne Uhrzeit oder mit Zusatz), zählt die Commits danach und nennt offene oder blockierte Tasks, deren ID in einem Commit-Betreff steht. Der SessionStart-Hook hängt das als eigene Zeile an den kompakten Block: `Stand-Abgleich: 2 Commits seit der letzten Zusammenfassung (2026-11-12 14:32); offen, aber in Commits genannt: T-087`. Commits, die nur `.agent-memory/` ändern (der Memory-Commit nach wrap-up), zählen nicht; ein Datum ohne Uhrzeit zählt ab Tagesende. Rein lesend, Exit immer 0; ohne `.git` im Projektordner, ohne Commits oder ohne Datumszeile erscheint keine Zeile. Der Hook braucht dafür rund 0,2 s mehr. `--json` liefert `summary_date`, `commits_since`, `open_tasks_in_commits` und `line` für andere Werkzeuge.
- **wrap-up nennt den Store, der den Großteil der Arbeit bekam.** `wrapup_core.py pre` liefert `suggested_store`, wenn die Dateien dieser Sitzung klar mehrheitlich in einem anderen Store lagen (eigene Dateien gegen `foreign_touched`, auch aus einem nicht dirty Merker). Der Skill sagt das in einer Zeile und fragt, ob dort konsolidiert werden soll; er wechselt nie selbst. Liegen zwei fremde Stores gleichauf vorn, gibt es keinen Hinweis. Ein Merker mit falschem Feldtyp (`touched_files` keine Liste) bricht `pre` nicht mehr ab.
- **Der Kosten-Trace verlangt ein boolesches `ok`.** Eine Antwort von `measure_session_cost.py` ohne `ok` als Bool (`{}` oder `"true"`) galt bisher als ok oder fiel in den Schätz-Pfad. Jetzt meldet `reports.cost_trace` `failed(trace: no ok)`, für die wrap-up- und die Sitzungszeile, ohne zusätzliche Schätzzeile.
- **Entfernt: `scripts/pretooluse-shell-circuit-breaker.sh` mit seinem Test.** Das Skript war seit 4.19.0 nicht mehr in `hooks/hooks.json` verdrahtet; die Sperre destruktiver Befehle liegt auf Nutzerebene. Die Suite läuft dadurch kürzer.
- Doku: `skills/DEPENDENCIES.md` führt das Soul-Gate als retired (5.11.0); session-bootstrap schreibt nur noch über das User-Kandidaten-Gate (Step 6.5b) auf ein ausdrückliches `j`. session-bootstrap läuft auf Anfrage, der Hook liefert die Kurzfassung.

## [2026-11-11] Release v5.13.2 — Codex-Briefing nachgezogen

- **Das Codex-Briefing folgt denselben Regeln wie der SessionStart-Hook.** Es ruft unter Windows zuerst `python` auf (nicht den Launcher `python3`) und zeigt die Zeile `Memory search:`, wenn `.agent-memory/` git-ignoriert ist; für einen getrackten Store oder außerhalb von Git erscheint sie nicht.
- **Task-Titel im Codex-Briefing behalten ihre Zeichen.** Die Task-Liste wurde unter Windows als cp1252 ausgegeben: Umlaute wurden zu `U+FFFD`, ein Zeichen außerhalb von cp1252 (etwa ein Emoji) ließ die ganze Liste wegfallen. Die Ausgabe ist jetzt UTF-8. Der Test ruft den Hook ohne das `PYTHONIOENCODING` des isolierten Runners auf, das den Fehler sonst verdeckt.
- `release/`: `abschluss` wertet die Sitzungsmarken `.in_use/<pid>` im Claude-Cache nicht mehr als fremde Dateien; der Isolationsvergleich des Exports lässt einen Wiki-Unterordner aus, den nur andere Sitzungen beschreiben, und ein Test sichert, dass der Plugin-Code dort nie schreibt.

## [2026-11-07] Release v5.13.1 — Suchhinweis im Briefing

- **Das Briefing sagt, wo das Gedächtnis liegt.** Ist `.agent-memory/` git-ignoriert, findet Grep den Store nur mit ausdrücklichem Pfad. Eine Zeile hinter dem Statusblock nennt das und die Dateien, in denen frühere Versuche und Entscheidungen stehen. Für einen getrackten Store oder außerhalb von Git erscheint sie nicht, dort wäre sie falsch.

- **Der SessionStart-Hook ruft unter Windows zuerst `python` auf.** `python3` ist dort oft nur ein Launcher des Python-Managers. Zeigt `LOCALAPPDATA` woanders hin, wie in `claude plugin eval`, lädt er eine Laufzeit herunter und trägt sie in die Registry ein. Außerhalb von Windows bleibt `python3` vorn, weil `python` dort fehlen oder Python 2 sein kann.

## [2026-11-06] Release v5.13.0 — Robustheit

- **Testläufe im echten Home sind gesperrt.** `tests/run-all.sh` bricht mit Exit 2 ab, wenn `AGENTIC_OS_TEST_HOME` leer ist und das Home Claude-Code-Sitzungsdaten (`.claude/projects`) enthält; `--check-home` prüft nur diese Sperre. Anlass: ein versehentlicher Lauf gegen das echte Home.
- **Neu: `tests/run-isolated.py`.** Startet die Suite (oder einzelne `.py`/`.sh`-Testskripte) mit frischem Temp-Home auf der Laufwerkswurzel, entfernt alle `CLAUDE_*`- und `AGENTIC_OS_*`-Variablen, setzt `AGENTIC_OS_TEST_HOME=1` und vergleicht vorher/nachher die echten Stores (`~/.agent-memory`, `~/AI/.agent-memory`, `.agent-memory` des Repos, dazu `--guard PFAD`). Die Ausgabe endet mit `EXIT <n>` und `ABWEICHUNGEN <n>`; Abweichungen werden gelistet, ändern den Exit aber nicht, weil parallele Sitzungen dort ebenfalls schreiben.
- **Projektionen verwerfen keine fremden Zeilen mehr.** Fehlt dem verwalteten Block in `AGENTS.md` oder `MEMORY.md` der End-Marker, brechen `bridge_projection.py` und `memory_index_projection.py` mit Exit 3 ab und lassen die Datei unverändert (`unterminated managed block`); vorher wurde alles ab der Begin-Zeile bis zum Dateiende entfernt. `wrapup_core` meldet das als `failed(exit 3)`.
- `release/release.py pruefen` startet die Suite über den Runner (vorher erbte sie die Umgebung unverändert); `release/export_public.py` setzt die Variable im Export-Test.
- **Zentraler Handoff und Status-Board haben eine Sperre.** `session-summary.md` und `cross-project-status.md` werden unter `working/handoff.lock` des zentralen Stores geschrieben, sodass zwei parallele wrap-ups keinen Block mehr verlieren; ein belegtes Schloss meldet `failed(LockTimeout)` statt still zu überschreiben.
- **wrap-up meldet stille Fehlerpfade.** `pre` trägt einen fehlgeschlagenen Stage-0-Lauf als `stage0 failed(exit <rc>)` in `validation_errors` ein, `reports.cost_trace` zeigt `failed(trace: <grund>)`, wenn die Trace-Zeile nicht geschrieben wurde, und `reports.summary_warnings_dropped` nennt die Warnungen, die über die höchstens drei der `session-summary.md` hinausgehen.
- **Kostenmessung trennt wrap-up und Sitzung und nennt ihre Preisbasis.** `measure_session_cost.py --since-wrapup` misst ab dem LETZTEN echten wrap-up-Beginn im Transkript (Slash-Aufruf als Nutzer-Nachricht oder Skill-Aufruf `agentic-os:wrap-up`; zitierter Text in Antworten oder Tool-Ergebnissen zählt nicht). Ohne erkannten Beginn wird die ganze Sitzung gemessen und als `session` beschriftet, nie als `wrap-up`; `--task wrap-up` ohne `--since-wrapup` schreibt deshalb jetzt `task: session`. Neue Trace-Felder: `window` (`wrap-up` oder `session`), `models` (die Modelle aus den Antworten des Fensters) und `price_basis` (`opus-5-list`, mit `--rates` `custom`); die Token sind gemessen, die Dollar ergeben sich aus einer einzigen Preistabelle, gleich welches Modell antwortete. `wrapup_core.py` schreibt jetzt zwei Zeilen: `wrap-up` und `session` (ohne erkannten Beginn nur die `session`-Zeile); `reports.cost_trace` ist nur `ok`, wenn beide geschrieben wurden.
- **Verhaltensänderung: Auto-Init nur noch in Git-Repos.** Der SessionStart-Hook legt `.agent-memory/` nur noch im obersten Ordner eines Git-Repos an. In einem Ordner ohne Git entsteht kein Store, der Hook meldet `no git repo here - skipping auto-init (run /agentic-os:init to create a store)` und endet mit Exit 0. Wer dort einen Store will, führt `/agentic-os:init` aus oder schaltet die neue Plugin-Option `auto_init_non_git` ein (`userConfig`, Standard aus; der Hook nimmt `true`, `1` oder `yes`). Vorhandene Stores sind nicht betroffen: Die Prüfung greift nur, wenn `.agent-memory` fehlt. Der Unterordner-Schutz bleibt wie er war.
- **Neuer Store in einem Git-Repo wird lokal ausgeschlossen.** Legen der Hook oder `/agentic-os:init` den Store frisch an, trägt `exclude_store_from_git` (`scripts/mem-schema.sh`) `.agent-memory/` in `.git/info/exclude` ein (auch im Worktree, dort im gemeinsamen Verzeichnis; ohne doppelte Zeile, fail-soft). Eine `.gitignore` wird nicht angefasst. Beim Auffüllen eines vorhandenen Stores läuft die Regel nie, ein bewusst getrackter Store bleibt unberührt.
- **`AGENTIC_OS_MEMORY_DIR` wird quotiert.** Der Hook schreibt den Pfad mit `printf %q` in `CLAUDE_ENV_FILE`; Leerzeichen und Zeichen wie `$(...)` im Projektpfad werden beim Sourcen nicht mehr als Shell-Code gelesen.
- **Bedeutungsänderung:** Einträge mit `task: wrap-up` in `metrics/cost-trace.jsonl` vor 5.13.0 messen die ganze Sitzung, nicht den wrap-up. Sie bleiben unverändert und tragen weder `window` noch `models` noch `price_basis`.

## [2026-11-05] Release v5.12.0 — wrap-up als Judge (T-028b)

- `/agentic-os:wrap-up` läuft in drei Runden: `wrapup_core.py pre`, ein Plan durch `apply`, Bericht. Eine vierte Runde (`followup`) gibt es nur für Urteile, die eine neue id brauchen.
- Der Skill-Body schrumpft von 60 auf rund 13 KB, die langen Regeln liegen in `references/judge-rules.md`. wrap-up ruft keinen Skill mehr auf.
- Handoff, Status-Board, Session-Note, Patterns, Projektionen, Berichte und Marker kommen aus dem Core. Der Marker bleibt der letzte Schreibvorgang.
- Folge für den Owner: Entity-Seiten, Synthese und Decision-Promotion im Wiki laufen nur noch über den manuellen Skill `obsidian-sync` (Scope-Entscheid 2026-09-08). Das NotebookLM-Angebot, das Sharepoint-Delta und der RAG-Check je Learning sind aus dem Ablauf heraus.
- Messlauf der Runden und API-Calls steht aus, er braucht einen echten Lauf nach dem Release.

## [2026-11-05] Release v5.11.2 — Nachlauf zu 5.11
PATCH. Owner-Go 05.11.2026. Reparaturen nach dem Codex-Verifier und eine schmale Plan-Sektion für Kodierungsfehler.

- `apply_wrapup.py`: neue Sektion `corrections.profile_candidates` repariert nur die Kodierung von `observation` und `evidence` in der Kandidaten-Queue; `--propose-encoding-corrections` deckt sie mit ab.
- `apply_wrapup.py`: `identity_expire` lehnt ein Plan-Datum nahe Jahr 1 vor dem ersten Byte ab; `user_md_retire` dedupliziert nur die Retire-Einträge am Log-Ende.
- `extract_patterns.py`: Über Typgrenzen zählt nur vollständig vorhandene Evidence als derselbe Eintrag; Vorschläge werden nach dem letzten Cluster einmal neu geprüft (bekannte Grenze: keine Fixpunkt-Schleife, der nächste `--update` räumt nach).
- `obsidian-sync`, `context-keeper`: setzen `updated`, wenn sie in bestehende Wiki-Seiten schreiben; die Wiki-Frische las erweiterte Seiten sonst als veraltet.

## [2026-11-03] Release v5.11.1 — Text-Fix vor dem öffentlichen Export
PATCH, nur Text. Der Leck-Sweep vor dem Public-Export fand im 5.11.0-Eintrag einen privaten Ablagepfad und Zahlen zum
eigenen Profil sowie in session-bootstrap 6.5(a) und memory-audit einen Verweis auf eine interne Regeldatei. Beides ist
allgemein formuliert; Code und Verhalten unverändert.

## [2026-11-03] Release v5.11.0 — weniger schreiben, Identität verschlankt, stillgelegte Teile archiviert
MINOR. Owner-Go 03.11.2026 nach der Plugin-Durchsicht (Punkte 1-3). Push und Publish bleiben beim Owner.

- **Weniger schreiben:** `apply_wrapup.py` legt Learnings unter importance 3 nicht mehr an
  (`tally.learnings_skipped_low_importance`); rule_class-Learnings sind ausgenommen. Anlass: Im Oktober kamen 859
  Learnings dazu, eine Sitzung sieht davon 7 bis 21.
- **Identität verschlankt:**
  - Plan-Sektion `identity_expire` (`older_than_days` >= 14, `reason`): Einmal-Beobachtungen (observed/inferred,
    `occurrences` <= 1), die so lange nicht mehr gesehen wurden, bekommen `status: expired`. Nichts wird gelöscht oder
    verschoben (D-021). Eine erneute Nennung desselben Keys holt sie zurück (`revived_at`).
  - Plan-Sektion `user_md_retire`: streicht eine Profilzeile verlustfrei. Der alte Text geht zuerst ins Changelog
    (`user.md/retire`), es braucht ein verifiziertes Zitat, und eine gestrichene Aussage kehrt nicht per Wiederholung
    zurück.
  - soul.md-Wachstum stillgelegt (wrap-up 6.4, bootstrap 6.5(a)): Der Agent-Charakter lebt in `~/.claude/CLAUDE.md`,
    soul.md bleibt lesbare Historie, session-bootstrap ist wieder ausnahmslos lesend.
  - Bestand: Ein Lauf über das zentrale Profil hat Zeilen gestrichen, die schon in den globalen Regeln stehen, und
    alte Einmal-Beobachtungen verfallen lassen; vorher wurde eine Bytekopie gesichert.
- **Archiviert** (`_archived/`, zurückholbar per `git mv`): die seit 05.10. stillgelegte globale Schicht samt
  `/agentic-os:sync-context`, `global_decay.py`, `global-schema.sh`, `migrate-global-schema-4A.sh` und ihren Tests;
  maintain Step 4b und der Global-Audit in memory-audit entfallen. Init legt `quality/` und den NotebookLM-Registry-Stub
  nicht mehr an (91 von 98 Stores hatten sie leer); bestehende Stores bleiben unberührt.
- **Tests:** `tests/test-release-511.py` (24 Fälle), Eval-Gates und Golden-Fall R21 angepasst, Alt-Tests auf
  importance 3. Volle Suite isoliert grün (Isolation 0 verdächtig).

## [2026-10-30] Kandidat (unveröffentlicht) — Soul-Kandidaten-Gate zählt Einträge, nicht den Stub
Nur Text im Skill, kein Skript geändert. Release und Publish bleiben beim Owner (DCO #10171).

- **session-bootstrap Schritt 6.5(a):** Das Gate übersprang `identity/soul-candidates.md` still, sobald die Zeile
  `*Keine offenen Kandidaten.*` darin stand. Dateien aus der Zeit vor DCO #10148 enthalten den Stub UND echte Einträge
  darunter; deren Kandidaten wurden nie gefragt. Jetzt zählt das Gate die Zeilen mit `## ` und überspringt nur, wenn die
  Datei fehlt oder keine solche Zeile hat. `commands/memory-audit.md` Punkt 4 zählt genauso.
- **Bestand:** In den lokalen Stores mit Stub plus Eintrag wurde der Stub entfernt (Plugin-Repo, cysecwiki, OpenClaw,
  dynamicwayofai), der Inhalt blieb unverändert.

## [2026-10-29] Release v5.10.0 — Zeiger-Anzeige repariert, Sicherungen im Zeiger-Schreiber (P3 Stufe A), P2-Kleinbefunde
MINOR. Stufe A des P3-Fahrplans (`docs/superpowers/plans/2026-10-29-p3-schlank-fahrplan.md`): erst Fehler und
Sicherungen, kein Datenlauf. Push und Publish bleiben beim Owner.

- **Zeiger-Anzeige (Fehler, der schon wirkte):** `bridge_projection.py` blendete die Mitglieder ALLER Regel-Zeiger aus,
  zeigte aber nur 6 Zeilen; Zeiger und Learnings teilten sich diesen Cap. In der AGENTS.md dieses Repos fehlten so 4 der
  8 Zeiger samt ihren Mitgliedern. Jetzt haben Zeiger einen eigenen Abschnitt und Cap (10), stehen mit Anker und
  „+n Belege“ vor den Learnings, und nur die Mitglieder ANGEZEIGTER Zeiger werden ausgeblendet. Beide Projektionen
  vergeben den Zeiger-Cap nach Relevanz (lebende Mitglieder, dann jüngstes Mitglied) statt nach (importance, date), bei
  dem alle Zeiger gleichauf lagen; ein Zeiger in eine immer geladene Regeldatei (`~/.claude/CLAUDE.md`, weitere über
  `always_loaded` in `~/.claude/agentic-os.local.json`) kommt zuletzt, und schneidet ihn der Cap ab, bleiben seine
  Mitglieder still gefaltet. Zeiger über dem Cap meldet eine Zeile „(n weitere Regel-Zeiger …)“. Neue Funktion
  `shown(mem)` in beiden Projektionen: genau die gerenderte Auswahl, für Messungen (erreichbarkeit_eval K3/K4).
- **Sicherungen im Zeiger-Schreiber `apply_wrapup.py`**, jede vor dem ersten Byte und mit Test „bei Ablehnung nichts
  geschrieben“: Plan-Sektion `principle_retire` (Rückweg per `ids` oder Lauf-Tag `condense:<datum>`; per Tag wird ein
  unter dem Tag angelegter Zeiger stillgelegt, eine Mischung in einen älteren Zeiger aus `merges[]` zurückgenommen, eine
  neuere fremde Mischung darüber sperrt); Idempotenz (unverändert erneut gesendet: kein `last_relevant`, kein Zähler,
  kein Schreiben); Mischen nur innerhalb einer Regel (`rid:`-Tag, Tags werden gemischt); Hold-Liste `held_rules` in
  `~/.claude/agentic-os.local.json`; `member_sha` je Mitglied, unter dem Lock geprüft; `--snapshot` unter dem Lock;
  `--lint` meldet Zeiger-Mängel (Anker ohne Fragment, Mitglied nicht lokal, fehlend, nicht lebend oder selbst Zeiger,
  geteilter Anker). `principles` und `principle_retire` in einem Plan werden abgelehnt, ebenso jedes davon zusammen
  mit `restore` und ein Zeiger über ein Mitglied, das derselbe Plan korrigiert.
- **maintain Step 5c** ruft nach dem Schreiben beide Projektionen auf (die AGENTS.md-Projektion fehlte).
- **Täglicher Anker-Check (Rest von T-035):** `learnings_lifecycle.py report` nennt `lost_anchors`; der Tageslauf liest das.
- **Stabile Regel-Ankerseite:** obsidian-sync schreibt nie `wiki/concepts/agent-regeln.md` (Guard), denn Zeiger zeigen
  auf deren `^r-`Block-Ids.
- **P2-Kleinbefunde (T-050):** Die Supersede-Warnung nennt bei einer migrierten `UCn`-Zeile die neue `PCn`-Id;
  `migrate_identity.py verify` prüft die Briefing-Projektion; neuer rein lesender `identity_store.py check`, den
  `/agentic-os:maintain` Step 2 und `memory-audit` für die Zentraldateien aufrufen.
- **Testisolation:** `tests/eval/eval_signals.py` startete `preprocess_state.py` mit dem echten Home und las damit das
  seit 29.10. aktive Zentralprofil (nur lesend); dessen `profile.md` ging in den Zustands-Hash ein, die Fast-Path-Fixture
  war in jedem nicht isolierten Lauf rot (`release.py pruefen`). Jetzt Temp-Home über `_isolated_home.process_env`, und
  die Datei steht in der AST-Pflichtprüfung von `test-isolated-home.py`.
- **Enthalten seit 5.9.1 (lokal committet):** Bridge-Ablehnung lässt eine Owner-Freigabe unberührt (DCO #10166).
- **Prüfungen:** jede neue Sicherung zuerst rot gegen den alten Code; Codex-Verifier Runde 1 über den Diff (FAIL,
  4 major + 2 minor, alle an der Quelle bestätigt und mit vorher rotem Test behoben: Mischung im selben Plan ohne
  Audit, `restore` im selben Plan an der Vorabprüfung vorbei, gehaltene Regel über eine Karte ohne `rid:`, Korrektur
  setzt die Freigabe eines Mitglieds nach der Prüfung zurück, mehrdeutige Herkunft bei der PC-Id, `shown()` ohne
  Abgleichtest); Runde 2 (FAIL, 2 major, beide Varianten der Korrektur-Lücke: Id mit Leerzeichen, Mitglied, das der
  Ziel-Zeiger schon hält; behoben, die Prüfung läuft jetzt über die gemischte Mitgliederliste), damit sind die zwei
  Runden ausgeschöpft, die Behebung ist über Tests und Mutanten belegt; Gegenprobe mit 22 Mutanten am Schreiber und
  2 an `shown()`, alle rot; volle Suite über den Isolations-Runner.

## [2026-10-28] Release v5.9.1 — Öffentliche Fassung bereinigt
PATCH, keine Funktionsänderung. Der Leck-Sweep vor der Veröffentlichung von 5.9.0 (R20, vier Leser und vier
Gegenprüfer über alle 37 geänderten Dateien) fand keinen Blocker, aber Stellen, die nicht in die öffentliche Fassung
gehören. Bereinigt:
- **Zitate:** wörtliche Owner-Zitate in Changelog, wrap-up Step 3d, `commands/maintain.md` und `apply_wrapup.py`
  durch neutrale Beschreibungen ersetzt.
- **Beispiele und Testdaten:** Fixtures, die echten Profil- und soul-Einträgen nachgebildet waren, durch erfundene
  ersetzt (`tests/test-identity-central.py`, `tests/test-migrate-identity.py`, `tests/test-session-start-identity.sh`,
  `tests/test-identity-b2.py`, `tests/test-extract-patterns.py`); konkrete Bestandszahlen in den Docstrings von
  `identity_store.py` und `migrate_identity.py` verallgemeinert. Die Tests prüfen dasselbe wie vorher.
- **Pfade und interne Angaben:** Verweise auf private Werkzeuge und Ablagen, ein Branch-Name, private Commit-Hashes
  und ein Beispielordner (`wrapup-schemas.md`) entfernt oder neutralisiert.

## [2026-10-28] Release v5.9.0 — Zentrales Profil (P2), Profil-Qualität (P1/B2), Testisolation
MINOR. Push und Publish bleiben beim Owner (Owner-Entscheid 28.10.: P2 erscheint allein als 5.9.0). Die echte
Migration der Profile ist **kein Teil des Release**: Sie läuft erst nach der Installation von 5.9.0 und nach eigener
Owner-Freigabe.

- **Zentrales Profil (P2, B1 Release A):** ein Profil für alle Projekte in `~/.agent-memory/identity/` (`profile.md`,
  `profile-candidates.json`, `profile-changelog.json`, eigenes Lock `profile.lock`, Projektion
  `profile-briefing.txt`). Es ist genau dann aktiv, wenn `profile.md` existiert; die Migration schreibt diese Datei
  zuletzt, Umbenennen ist der Rückweg. `scripts/identity_store.py` löst den Ort erst beim Aufruf auf
  (`--identity-store`, `AGENTIC_OS_IDENTITY_STORE`, Home-Store) und sperrt einen Temp-Store, der nur über das Home
  ins Zentral schreiben würde (nur für Pläne mit Identitätsdaten). Im Zentralmodus schreiben die Identitäts-Applier
  von `apply_wrapup.py` dorthin: Ids `PCn`, `origin` an jeder Zeile und jedem Audit-Eintrag, Reihenfolge
  Changelog → `profile.md` → Queue, Lock Projekt vor Zentral, Id-Reservierung aus dem Changelog nach einem Abbruch.
- **Was 5.9.0 ohne Migration ändert:** Alle Identitäts-Schreibvorgänge bleiben in den Projektdateien. Das Briefing
  ändert sich aber: Die Zeile `User:` kommt aus der Projektion `identity/briefing-lines.txt` (zitat-bestätigte und
  oft bestätigte Aussagen zuerst, ohne Platzhalter, gekürzt) statt `head -4` der ältesten Zeilen, und die Zeile
  `Identity:` zeigt keine soul.md-Vorlagenzeilen mehr. session-bootstrap nimmt seine Identitäts-Gates aus Stufe 0
  (`identity.*`).
- **Sofort-Fixes DCO #10148:** Der Stub `*Keine offenen Kandidaten.*` verschwindet, sobald ein soul-Vorschlag kommt;
  soul-Vorschläge außerhalb `trust_source: conversation` werden übersprungen; die soul.md-Vorlage hat eine Quelle
  (`scripts/soul-template.txt`) und steht auf `Language: de (switch to en if user writes in English)`.
- **Migrationswerkzeug `scripts/migrate_identity.py`** (`plan`, `backup`, `apply`, `verify`, `soul`): verlustfrei 1:1,
  nichts zusammengeführt (Owner 28.10.), Zitierungen `(UCn, …)` auf die neue `PCn` abgebildet (auch in
  Fortsetzungszeilen), Key-Kollisionen umbenannt, Altbestand ohne Zitat als `confirmed_by: legacy` markiert;
  `apply` idempotent und nach Abbruch an jeder Stelle konvergent, `verify` zählt unabhängig aus den Backup-Bytes nach.
  Probe auf einer Kopie aller 91 Stores: 239 Zeilen, 50 Fortsetzungen, 477 Kandidaten, 231 Changelog-Einträge,
  verify OK, Verlustprüfung gegen eine eingefrorene Kopie: 0 Verstöße.
- **Profil-Qualität (P1/B2, seit 5.8.0 auf `main`):** `confirmed` nur mit wörtlichem, im Transkript verifiziertem
  Zitat; Zweitnennung nur aus einer anderen Sitzung; Plan-Sektion `user_md_supersede`; verlustfreie Promotion;
  Wiederkehr-Sperre für widerrufene Aussagen (Beweisstufe Zitat); Klartext-Pflicht `plain` an Owner-Vorlagen.
- **Testisolation (P0):** gemeinsamer Helfer `tests/_isolated_home.py` (Temp-Home, env-Pflicht per AST geprüft);
  **DCO #10149:** `extract_patterns.py` prüft und rendert vollständig, bevor es schreibt.
- **Prüfungen:** Codex-Verifier Teil A (2 Runden, 6 + 2 Befunde) und Teil B (2 Runden, 17 + 4 Befunde), alle mit
  einem vorher roten Test behoben; unabhängige Gesamtprüfung (5 Befunde behoben); Gegenproben mit Mutanten für
  jede Schutzstelle; volle Suite über den Isolations-Runner grün.
- **Korrektur:** Eine Commit-Nachricht der B2-Prüfrunde 3 nennt 20 statt 18 rote Tests in einem Abschnitt;
  Commit-Nachrichten werden nicht umgeschrieben.
- **Bekannt, nicht in diesem Release:** Supersede-Warnung nennt bei migrierten `UCn` nicht die neue `PCn`; `verify`
  prüft die Briefing-Projektion nicht; `maintain` und `memory-audit` prüfen die Zentraldateien nicht.

## [2026-10-25] Release v5.8.0 — Korrekturweg, Regel-Klasse-Tor (auch für Principles), Windows-Robustheit
MINOR, **lokal vorbereitet** im Bündel AOS3-1 (Version-Bump in `.claude-plugin/plugin.json`, `CLAUDE.md`, `docs/PROJECT.md`).
**Kein Tag, kein Push, kein Marketplace-Publish:** `python release/release.py pruefen 5.8.0` (setzt den Tag), Push und
Publish bleiben beim Owner. Dieser Eintrag fasst die drei Kandidaten darunter zusammen (5.7.2-Robustheit, 5.8.0
Korrekturweg/Regel-Klasse-Tor, AOS2-2-Nachtrag) und ergänzt AOS3-1 (DCO #10062, #10050).

- **Principle-Tor lehnt qualifizierte IDs ab (#10062 (1), Selbstentscheid mit Test):** `validate_principles` prüfte
  `rule_class` nur für lokale Mitglieder und nahm qualifizierte IDs (`dome-dynamics/L31`, `native:<slug>/<file>:<sha8>`)
  ungeprüft an. Ein Zeiger darüber hätte eine Regel am Tor vorbei in AGENTS.md/MEMORY.md getragen. Ohne repo-übergreifenden
  Lookup ist der Zustand nicht prüfbar, also lehnt der Plan jetzt jede nicht-lokale ID (alles außer `Lnn` dieses Stores)
  vor dem ersten Byte ab, mit Fehlermeldung (qualifizierte ID, Grund, Hinweis: Fremd-Evidenz in den Kartentext).
  `commands/maintain.md` Step 5c nennt das. Rot gegen den alten Code bewiesen (4 Fehlschläge in `test-principles.py`),
  danach grün; der bisherige Test, der qualifizierte IDs als gültig erwartete, ist zum Ablehnungstest umgebaut.
  Zeiger, die früher mit qualifizierten Mitgliedern geschrieben wurden, bleiben lesbar und werden projiziert wie bisher.
- **`projection_text.gated_pointer` (#10062 (2)):** Die Bedingung stand nach einem Merge-Unfall mit einer Lücke von 17
  Leerzeichen in einer Zeile. Jetzt zwei saubere Zeilen, gleiche Logik. Ein Test in `test-rule-release.py` schlägt an,
  wenn in dieser Datei wieder eine Codezeile eine Leerzeichenfolge ab 10 enthält.
- **CLAUDE.md und wrap-up Step 3f (#10062 (3)):** „nie auf Zuruf des Agenten“ und „`by: owner` ist Ehrensache“ standen
  nebeneinander und widersprachen sich dem Wortlaut nach. Jetzt steht beides stimmig: Das Tor bindet den Agenten durch
  Selbstverpflichtung (Freigabe nur auf Sätze, die Dominic in dieser Sitzung wörtlich geschrieben hat), das Skript
  erzwingt Verfahren und Spur (`release.two_sentences`, `released_at`), keine Authentifizierung. Technisch wird nichts
  vorgetäuscht; ein Test pinnt die Formulierung.
- **Testlauf 5.8.0 (#10050):** `bash tests/run-all.sh` komplett und seriell (ohne `-n`, ein Lauf, kein Teillauf nötig,
  keine Speicherknappheit): „ALL TEST SUITES PASSED“, Exit 0, 35 von 35 Suiten grün, 1911 PASS-Zeilen, 0 FAIL,
  4 informative SKIP-Zeilen aus validate-plugin (optionale Dateien bzw. Skill-Zahl in der Beschreibung). Darunter validate-plugin 165/165, validate-skills 108/108, apply-wrapup 192, principles 44, corrections 70,
  rule-release 57, restore 79, wrapup-core 118, bridge-projection 88. Ein erster Lauf auf demselben Baum war
  rot (1 Fehlschlag): der Test „maintain Step 5c“ pinnt den Satz „>= 3 members from >= 2 stores“, den meine erste
  `maintain.md`-Fassung entfernt hatte; der Schwellenwert bleibt jetzt stehen (Fremd-Evidenz zählt auf der Karte, nur
  lokale IDs gehen in `members`), danach grün. **Isolation:** das Plugin nutzt kein SQLite (`sqlite-schema-guard`:
  nichts zu schützen); stattdessen lief die Suite mit `HOME`/`USERPROFILE` und `AGENTIC_OS_SNAPSHOT_DIR` auf ein
  Temp-Verzeichnis umgeleitet, und ein Datei-Hash-Snapshot (1532 Dateien: `~/.agentic-os`, `~/.agent-memory`,
  `~/.claude/agentic-os.local.json` sowie die `.agent-memory/` von Plugin, DCO, AI und wiki) vor und nach dem Lauf
  unterschied sich in genau einer Datei: dem dirty-Marker einer fremden, parallel laufenden Sitzung (Hook, 02:34,
  `cwd` wiki/todos), nicht von der Suite. Vorher nur gezielte Läufe (Stand der Kandidaten: corrections 41, rule-release 43,
  apply-wrapup 192, principles 41, restore 79, wrapup-core 118).

## [2026-10-25] Bestandteil von 5.8.0 — Nachtrag AOS2-2 (DCO #10057)

Teil des Kandidaten 5.8.0, lokal committet im Bündel AOS2-2. Je Teil TDD (`tests/test-rule-release.py`,
`tests/test-corrections.py`), gelaufen sind die betroffenen Testdateien plus `validate-plugin.sh`/`validate-skills.sh`.

- **Regel-Klasse-Tor war über `principles` umgehbar:** `validate_principles` prüfte `rule_class` nicht, und ein
  Principle-Zeiger wird beim Schreiben `approved`. Ein Regel-Learning kam damit ohne Zweitmodell und Owner-Freigabe nach
  AGENTS.md/MEMORY.md. Jetzt lehnt der Plan einen Zeiger ab, dessen lokales Mitglied `rule_class` ist und nicht `released`
  (Fehlertext nennt `rule_explanations` und `rule_releases`). Zusätzlich projizieren beide Projektionen (`bridge_projection`,
  `memory_index_projection`) keinen Zeiger über einem nicht freigegebenen Regel-Learning, auch nicht einen von Hand
  geschriebenen, und falten dessen Mitglieder nicht weg. Rot gegen HEAD bewiesen (7 Fehlschläge), danach grün.
- **Korrekturweg für Entscheidungen und user.md:** `corrections` kennt jetzt `decisions` (title, context, decision,
  consequences, `options_considered` mit unveränderter Form, gleiche Stempelung wie bei Tasks/Learnings) und `user_md`
  (eine ganze Zeile von `identity/user.md`, **nur Encoding-Reparatur**: `new` muss die deterministische Reparatur von `old`
  sein, sonst Ablehnung, Umformulierungen laufen weiter nur über die Kandidaten-Queue). Jede Zeilenreparatur schreibt zuerst
  einen Audit-Eintrag `user.md/encoding-correction` ins `user-changelog.json`. `--propose-encoding-corrections` liefert
  jetzt vier Listen (`tasks`, `learnings`, `decisions`, `user_md`). Angewandt auf dome-dynamics: D42 (fünf Felder, neun
  Zeilen) und eine user.md-Zeile (UC31) repariert; Sicherung unter `AI/artifacts/buendelplan-2026-10-24/backups/aos2-2/`.
  Bewusst nicht angefasst: die zwei Zeilen im `user-changelog.json`, die den beschädigten Wortlaut als Verlauf festhalten.
- **`by: owner` ehrlich beschrieben:** Die Owner-Freigabe (`rule_releases`, ebenso `by: owner` bei `bridge_decisions` und
  `corrections`) ist eine Selbstverpflichtung des Agenten und keine Authentifizierung: das Skript prüft die Form (Feldwert,
  Zustand, zwei bis drei Sätze, keine Kopie), nicht wer den Plan geschrieben hat. Dokumentiert in wrap-up Step 3f/3g,
  `wrapup-schemas.md` und CLAUDE.md; die Fehlermeldung sagt es ebenfalls. Technisch wird nichts vorgetäuscht, nachträglich
  prüfbar bleibt `release.two_sentences`/`released_at` im Store.

## [2026-10-24] Bestandteil von 5.8.0 (DCO #9393 Korrekturweg, #9869 Learnings-Mischform)

MINOR, lokal committet im Bündel AOS2-1. Version-Bump, Release und Marketplace-Publish macht der Owner. Je Teil TDD
(`tests/test-corrections.py`, `tests/test-rule-release.py`), gelaufen sind nur die betroffenen Testdateien.

- **Korrekturweg (#9393):** Plan-Abschnitt `corrections` in `apply_wrapup.py` ändert den Text bestehender Zeilen,
  bisher gab es dafür keinen regelkonformen Schreiber (Tasks umtiteln, Learning-Texte korrigieren). Pflicht: `reason`;
  die Zeile behält `corrections[]` mit Datum, `by`, Sitzung, Feld, Grund und dem alten Text. Ein Learning-Text muss
  dieselbe Aussage bleiben (Ähnlichkeit >= 0.6), sonst neues Learning mit supersede. Mehrdeutige IDs (im Store gibt es
  doppelte `T-115`) werden abgelehnt statt geraten. `--propose-encoding-corrections` erzeugt rein lesend den Plan für
  Mojibake (UTF-8 als cp1252 gelesen); neue Zeilen mit Mojibake werden geschrieben, aber gewarnt.
- **Learnings-Mischform (#9869, Owner-Entscheid F4):** Normale Learnings kuratiert der Agent weiter selbst (Schritt 3d,
  je eine Zeile). Regel-Learnings (`rule_class`, Flag oder Tag `regel`/`verfassung`) gehen nie auf Agenten-Zuruf in
  AGENTS.md/MEMORY.md: Ein Zweitmodell erklärt sie im Erklärbogen (`rule_explanations`), der Owner gibt erst frei
  (`rule_releases`), wenn er sie in zwei eigenen Sätzen sagen kann. Mechanik nach Plugin-Konvention: Markierung und
  Queue im Store (`tally.rule_class_open`), Bogen aus `scripts/learning_release.py sheet`, kein Live-Modellaufruf.
  Fail-closed: ohne Zweitmodell bleibt das Learning in der Queue. Wird ein Regeltext korrigiert, beginnt das Tor neu.

## [2026-10-22] Bestandteil von 5.8.0, ursprünglich Kandidat 5.7.2 (DCO #9695 Rest, #9424, #9891, #9890; #9393 belegt)

PATCH, lokal committet im Bündel AOS-2 (unbeaufsichtigter Loop). Version-Bump, Release und Marketplace-Publish macht
der Owner. Je Fix TDD (rot vor grün), gelaufen sind nur die betroffenen Testdateien. **Die volle Suite ist erst im Lauf zu 5.8.0 (AOS3-1, 25.10.) gelaufen**. Zuvor galt: Der isolierte Lauf gegen eine HEAD-Kopie wurde am 22.10. um 23:0x von Claude Code wegen Speicherknappheit
des Rechners beendet. Vor dem Release ist er nachzuholen (`release/isolation.py`-Guard, HOME/USERPROFILE umgeleitet).

- **BOM in fünf weiteren Lesern (#9695):** `ingest_codex_memory` liest `memory_summary.md` als `utf-8-sig`. Ein BOM vor
  der ersten `## `-Überschrift verbarg vorher die ganze erste Sektion, ihre Bullets wurden still ignoriert.
  `handoff_write_guard` liest seinen State als `utf-8-sig`. Ein BOM galt vorher als korrupt (check exit 21).
  Nach einem Prüferbefund kamen drei dazu: `session-start.sh` und `codex-session-briefing.sh` lasen
  `open-tasks.json` nicht BOM-fest, das Briefing zeigte dann still keine Next-Steps. `global_decay` meldete einen
  globalen Store mit BOM als unreadable. Diese fünf lesen Dateien, die Menschen oder fremde Werkzeuge anfassen
  (PowerShell 5.1 `Set-Content`). Weitere Leser lesen weiter strikt `utf-8`, das ist **bewusst nicht vollständig**:
  Dirty-Marker, Konsolidierungsmarker und Plan-Dateien schreibt nur das Plugin selbst, und zwar ohne BOM.
- **Cap-5-Rettung (#9424, Vorlage 7.6a Punkt 5):** Cap 5 verdrängt Blöcke aus dem zentralen Handoff. Nach der
  Ownership-Dedup ist ein solcher Block der einzige seines Projekts. Sein Einzeiler („Aktueller Stand“, sonst „Was
  wurde gemacht“) kommt als Mini-Sektion ins Status-Board, aber nur, wenn das Board für dieses Projekt noch keine
  Sektion hat. Bestehende Sektionen bleiben unberührt (7.6b). Ohne Rettungsbedarf wird das Board nicht geschrieben.
  Zwei Durchgänge:
  - `rescue_dropped` vor dem Schreiben.
  - `rescue_blocks` danach, für die Blöcke, die `write_central` wirklich verdrängt hat. Das fängt einen Drift durch
    eine parallele Session ab (Prüferbefund).

  Das Ergebnis `{rescued, lost, status}` steht in `handoff.rescued`. Ein Block ohne Zustandszeile oder ein
  gescheiterter Board-Write erscheint dort als `lost`, also nie still. Eine Grenze bleibt: Aliase fremder Projekte
  kennt der Schreiber nicht. Steht eine Sektion nur unter einem Alias, entsteht eine sichtbare zweite Sektion, aber
  kein Verlust. Verdrahtet ist das nur im headless Pfad (`wrapup_core`), der interaktive Wrap-up folgt dem
  Vorlagentext. Daneben wurde die doppelte DCO-Sektion im Board von Hand bereinigt: Der Stand vom 21.10. bleibt, der
  vom 20.10. ist entfernt.
- **Session-Notizen `status: final` (#9891):** obsidian-sync Step 4 und die headless Notiz (`wrapup_parts/wikinote.py`)
  schrieben `active`. Wiki-Template und DR-2026-07-17-002 verlangen `final` (Snapshot-Artefakt), daraus entstanden 194
  Freshness-Fehlalarme. Decision- und Entity-Seiten bleiben `active`.
- **Windows: blockiertes `os.replace` (#9890):** Liest ein anderer Prozess gerade den Dirty-Marker, scheitert
  `os.replace` mit WinError 5. Betroffen waren der Dirty-Tracker (die Zählung ging verloren) und `harvest_state` (der
  Fehler lief bis in den Nachtlauf durch). Jetzt gibt es 3 Versuche im Abstand von 50 ms, danach wird direkt
  geschrieben. Das direkte Schreiben ist nicht atomar. Das ist ein bewusster Kompromiss: Die Datei ist unter 1 KB
  groß, und vorher ging die Zählung ganz verloren. Die Tests simulieren den Fehler über `os.replace`. Einmal von Hand
  wurde zusätzlich ein Ende-zu-Ende-Lauf mit echtem offenem Leser in einem zweiten Prozess gemacht (22.10.,
  write_count zählte weiter, kein tmp). Dieser Lauf ist nicht als Test hinterlegt.
- **Mojibake (#9393), belegt, kein Code nötig:** Die Einträge in dome-dynamics (T-116 bis T-118, L154, L155) stammen
  vom 08.09. Den Schreibweg (stdin von `apply_wrapup` über die Konsolen-Codepage) hat 5.0.2 am 09.09. repariert
  (7d2b1bf). Test 33 in `test-apply-wrapup.py` wird rot, wenn man die Umstellung herausnimmt (Mutationsprobe
  22.10.). Die Reparatur der Alt-Einträge steht noch aus.

## [2026-10-21] Release v5.7.1 — Robustheits-Bündel (DCO #9695, #9790, #9680, #9705, #9787)

PATCH (nur Fehlerbehebungen, keine neue Schnittstelle). Je Todo ein Worktree mit TDD (rot vor grün),
sonnet-Task-Review mit eigenen Mutanten, opus-Final-Review, eine gebündelte Fixwelle, danach Codex-Verifier in zwei
Runden. Alle Testläufe mit umgeleitetem HOME/USERPROFILE und Vorher/Nachher-Vergleich der echten Stores (0 Änderungen).

- **Codex-Verifier (Runde 1: 3 Befunde, an der Quelle geprüft; Runde 2: PASS ohne Befund):** (V-002, bestätigt) Die
  Init-Schreibprüfung übersah die Dateien, die `create_memory_structure` außerhalb von `MEM_JSON_ARRAY` anlegt
  (`quality-score.json`, `current-session.json`, Markdown-Stubs, `session-summary.md`, `soul.md`, `user.md`). Neu ist
  die SSoT-Liste `MEM_INIT_FILES` in `mem-schema.sh`, geprüft mit `-s` (eine 0-Byte-Datei bei voller Platte ist ein
  Fehler). Ein Drift-Test vergleicht die angelegten Dateien in beide Richtungen mit den Listen (Gegenproben auch für
  ein leeres Schema). (V-003, bestätigt) Der Tracker verglich bei relativem `CLAUDE_PROJECT_DIR` einen relativen mit
  einem absoluten Pfad; jetzt `abspath` (Test Z9). (V-001, widerlegt) Klartext-stdout des neuen Windows-Guards ist
  gültig: Claude Code gibt Klartext eines SessionStart-Hooks als `hook_success`-Kontext ans Modell (im Transkript
  gemessen), wie bei den beiden bestehenden Skip-Guards.

- **BOM-Toleranz in den Lesern (#9695):** `preprocess_state.read_text`, `learnings_top`, die drei JSON-Leser in
  `bridge_projection` (learnings, open-tasks, config) und der MEMORY.md-Leser in `review_sweep` lesen `utf-8-sig`.
  Vorher meldeten sie eine Store-Datei mit UTF-8-BOM als kaputt (leere open_tasks, „unreadable“, Exit 1 der
  Projektion). `memory_index_projection` und `native_memory_audit` waren schon BOM-fest und sind jetzt per Test
  festgenagelt. Rohbyte-Hash und `projection_text` (BOM bleibt beim Zurückschreiben erhalten) unverändert.
  Tests: je ein BOM-Zwilling in sechs Testdateien.
- **release.py abschluss stürzt nicht mehr bei der Ausgabe ab (#9790):** `release.py main()` und
  `scripts/codex-hook-trust.py main()` stellen stdout/stderr auf utf-8 um (in `main()`, nicht beim Import). Ursache war
  der Gedankenstrich, den `codex-hook-trust.py` gepipet in cp1252 schrieb und der beim Eltern-Dekodieren zu U+FFFD
  wurde, an dem `print()` in der cp1252-Konsole starb. Workaround `PYTHONIOENCODING=utf-8` entfällt. Tests:
  `release/tests/test_release.py` (+2, cp1252-stdout/-stderr), neu `release/tests/test_codex_hook_trust.py`
  (Fake-codex-Shim, nie das echte CLI).
- **SessionStart: Init-Erfolg nur nach Schreibprüfung, kein Auto-Init im Windows-Verzeichnis (#9680):** Liegt das
  Projekt im Windows-Verzeichnis (WINDIR / SystemRoot / SYSTEMROOT, Fallback `c:/windows`, Pfadgrenze beachtet), legt
  der Hook nichts an und gibt nur einen Hinweis. Nach dem Auto-Init prüft er Verzeichnisse und Kerndateien gegen die
  SSoT aus `mem-schema.sh`; fehlt etwas, kommt statt „initialized“ eine WARNING mit der fehlenden Datei, und der
  Briefing-Kopf sagt „Agentic OS NOT active (auto-init failed)“. Exit 0 und gültiges JSON bleiben. Pfade in der
  Warnung mit `/`, damit ein Ordner mit `n…` die Zeile nicht bricht. Tests: `tests/test-session-start-nested-guard.sh`
  (Fake-WINDIR, je Umgebungsvariable einzeln, Fallback auf Funktionsebene, Teil-Schreibfehler über eine Temp-Kopie von
  `scripts/`; nie ein Hook-Lauf gegen das echte C:\Windows).
- **Dirty-Tracker zählt Link-Pfade im Projekt als eigene Arbeit (#9705):** Löst ein Pfad, der lexikalisch
  (normpath + normcase) im Projekt liegt, über Symlink/Junction außerhalb jedes Stores auf, zählt er jetzt als eigene
  Arbeit statt verworfen zu werden. Liegt der echte Pfad in einem fremden Store, bleibt er fremd; `..` aus dem Projekt
  heraus bleibt verworfen; SKIP_MARKERS und Temp-Regel unverändert. Tests Z1-Z8 (Junction-Fallback ohne
  Symlink-Recht; das store-freie Zielverzeichnis liegt notgedrungen im Laufwerks-Root und wird in `finally` entfernt).
- **Codex-Ingest: eigene Veto-Schwelle für abgelehnte Tipps (#9787):** `REJECTED_MIN = 0.45` statt
  `REPHRASE_MIN = 0.8` im Veto-Zweig. Gemessen 2026-10-21 (Home/AI/DCO, zeitrichtig): Umformulierungen abgelehnter
  Tipps 0.50-0.77, nicht abgelehnte Codex-Einträge <= 0.214 (eine unentschiedene Ausnahme 0.625). 3 der 7
  Owner-Paare (0.15-0.39) erreicht Token-Jaccard grundsätzlich nicht. Ein Fehl-Veto ist billig (Tipp bleibt im
  Codex-Memory, wird nur nicht gebrückt). In-place-Rephrase aktiver Einträge bleibt bei 0.8.

## [2026-10-16] Release v5.7.0 — Bridge-Gate delegiert (bridge_decisions); release.py; Backfill (Phase 2, Scheibe 8)

MINOR (neuer Plan-Abschnitt `bridge_decisions`, neues Store-Feld-Verhalten `bridge_note` durch den Applier, neue
Tally-Felder und `bridge_status_line`). Skill-Metadaten: wrap-up 4.12.

- **Bridge-Gate delegiert (Owner-Entscheid 2026-10-16, globale Regel „Delegierte Entscheidungen", Wiki-Todo
  `2026-10-16-gate-delegation-global`):** wrap-up Step 3d fragt nicht mehr `[j/n]`. Der Agent bewertet jeden offenen
  Kandidaten vor (Bridge-Test: in jeder Session nuetzlich, dauerhafte Regel, nicht schon abgedeckt, heute wahr),
  entscheidet und meldet je Fall eine Zeile mit Begruendung; im Zweifel Codex-Zweitmeinung, sonst `rejected` mit
  `unsicher:`. `apply_wrapup.py` nimmt dafuer den Abschnitt `bridge_decisions: [{id, status, note, by?}]` an (eigener
  Aufruf nach Step 7.4, weil die ids erst dann existieren) und setzt `bridge_status` + `bridge_note` =
  `<datum> <by>: <note>`. Abgelehnt wird der ganze Plan vor dem ersten Byte bei fehlender Begruendung, unbekanntem,
  abgeloestem, `retired`- oder Prinzip-Eintrag, doppelter id oder fremdem `by`. Gleiches Urteil mit gleicher Notiz
  aendert nichts; `bridge_status_changed > 0` loest beide Projektionen aus. Owner-Einspruch = derselbe Abschnitt mit
  `by: owner`. Ein plan-geliefertes `bridge_status` an einem Learning bleibt verworfen; der Nachtlauf entscheidet nie.
  `tally.bridge_candidates` zaehlt abgeloeste Kandidaten nicht mehr mit (sie waeren nie entscheidbar).
  Tests: `tests/test-apply-wrapup.py` (+26 Checks, 12/12 Mutanten rot), `gate_linkage.py` bridge-gate auf die neuen
  Klauseln umgestellt. Step 0.6: ein vierter Batch-Aufruf nur bei offenen Kandidaten.
- **Codex-Verifier (3 Befunde, alle an der Quelle bestaetigt und gefixt):** (F1) gleiches Urteil mit gleicher
  Begruendung an einem spaeteren Tag schrieb die Notiz neu und verlor das Entscheidungsdatum - verglichen wird jetzt
  ohne Datum. (F2) `review_sweep.py` behandelte jedes `rejected` als Owner-Veto und nahm die Zeile aus der
  inhaltlichen Pruefung; eine Agenten-Ablehnung (`bridge_note` `<datum> agent: ...`) haelt die Zeile jetzt nur aus den
  Projektionen, das Learning bleibt pruefbar, ein Owner-Nein bleibt Veto (`tests/test-review-sweep.py` +1).
  (F3) Step 0.6 nannte genau drei Batch-Aufrufe, die Schema-Einleitung ein einziges Objekt - beide nennen jetzt den
  eigenen `bridge_decisions`-Aufruf.

- **`scripts/harvest_backfill.py` (neu, einmalig, Scheibe 8, D-024):** schliesst saubere Alt-Marker mit dem Stempel
  `wrap-up` aus der Zeit vor 5.6.0. Opfer des stillen Nachtlauf-Fehlers erkennt es zweifach: die sid steht im
  iteration-log („Harvested headless from working/dirty-<sid>.json“) oder `consolidated_at` liegt in einem echten
  Nachtlauf dieses Projekts (`nightly-consolidation.jsonl`, 30 min ab Start). Ein Opfer schliesst nur ueber einen
  echten wrap-up im Transkript (aufgezeichneter Pfad, sonst `~/.claude/projects/*/<sid>.jsonl`) oder eine native
  Notiz, nie ueber `trivial` oder `transcript_fehlt` (alte Tracker-Daten); sonst bleibt es offen fuer Nachtlauf und
  stale-Stempel. Alle anderen werden `closed_by: legacy` (Lauf `backfill`). Dirty, geschlossene, headless-gestempelte
  und ungestempelte Marker bleiben unberuehrt. Standard ist ein Probelauf; `--apply` schreibt unter dem Store-Lock mit
  Snapshot-Pruefung und ist idempotent. Tests: `tests/test-harvest-backfill.py` (25 Checks, 14/14 Mutanten rot).
  Angewendet am 2026-10-11 nach Owner-j: 297 Marker in 33 Stores geschlossen (252 legacy, 43 native_note,
  2 wrapup_im_transkript), 15 Opfer offen, zweiter Lauf 0.
- **`scripts/session-start.sh`:** RECOVERY zaehlt einen Marker unter 30 min mit, sobald die Session nachweislich
  beendet ist (`session_end.ended_at` nach der letzten Aktivitaet, Transkript nicht fortgesetzt) oder 12 h ruht -
  dieselbe Regel `harvest_state.is_quiet` wie im Nachtlauf (DCO #8966). Nur Dateinamen gehen per stdin an Python
  (Git-Bash wandelt Pfade nur in Argumenten). Next steps: blocked zuerst, dann neuestes `updated`/`created` statt
  aelteste zuerst (DCO #9711); dieselbe Reihenfolge liefert `preprocess_state.open_tasks`, also auch der
  Nachtlauf (Board-„Next“, Summary). session-bootstrap 3.6: recovery-detect Regel 2 kennt die Ausnahme.

- **`release/release.py` (neu):** `pruefen <version>` prüft plugin.json, CHANGELOG-Kopf und CLAUDE.md, verlangt einen
  sauberen Baum außer dem Store, lässt die Suite ohne Pipe laufen (Exit 0 und Fazitzeile) und setzt den annotierten
  Tag; ein Tag auf einem anderen Commit wird nie verschoben. `abschluss <version>` prüft origin (main und Tag = HEAD),
  aktualisiert Claude- und Codex-Plugin per CLI, vergleicht beide Caches dateiweise mit dem Tag (Codex' eigene
  `migrated-command-skills` ausgenommen), prüft den Hook-Trust und exportiert die öffentliche Fassung. Gepusht wird
  nie vom Skript. Nicht übernommen aus dem Plan: Pinning des Marketplace auf den Tag und der tägliche Drift-Check.
- Tests: `release/tests/test_release.py` (Temp-Repos, Bare-Repo als origin, Stub-Suite), per Mutation geprüft.

---

## [2026-10-11] Release v5.6.0 — Lebenszyklus Phase 2, Teil 2: Ernte-Zustand im dirty-Marker (A+, D-024)

MINOR (neue Store-Felder `harvest`, `stale_reported`, `foreign_write_count`; neue Datei
`metrics/harvest-closures.jsonl`; neue Schalter `--quiet-hours`, `--native-root`, `--lock-timeout`; geaendertes
Verhalten von Nachtlauf und GC). Scheiben 5-7 plus zwei Codex-Verifier-Runden (Punkte 6-7). Skill-Metadaten:
wrap-up 4.11. Scheibe 8 (Backfill, Tageslauf-Allowlist, `session-start.sh`) folgt.

Owner-Entscheid 2026-10-11 (D-024): statt eines eigenen `harvest-ledger.jsonl` liegt der Ernte-Zustand mit
Snapshot im dirty-Marker; Design und Gegenlesung: `~/AI/analysis-artifacts/agentic-os-lebenszyklus-2026-10-07/
06-design-scheibe5.md`, Plan-Nachtrag in `03-plan-endfassung.md` Phase 2.
(1) **Scheibe 5: `scripts/harvest_state.py`.** `marker_state` (dirty / pending / closed), `last_activity`
(neuester von `updated` und `foreign_updated`, mtime nur als Rueckfall), `is_quiet` (`session_end` beweist das
Ende nur bei `ended_at >= letzte Aktivitaet` und ohne spaeter geschriebenes Transkript, sonst 12 h Ruhe),
`close_reason` (die vier E7-Regeln `wrapup_im_transkript`, `native_note`, `trivial`, `transcript_fehlt` mit ihren
Sicherungen aus D-023), `gather_facts` (nur ein echter Aufruf zaehlt: Slash-Command in einer User-Nachricht oder
das Skill-Tool, nie Text in einem Tool-Ergebnis) und `close_marker` (unter dem Store-Lock, verweigert einen
seit dem Lesen geaenderten Snapshot, idempotent). Eine Schliessung gilt nur, solange `harvest.snap`
(`write_count`, `updated`, `foreign_updated`) zum Marker passt - jede neue Arbeit oeffnet die Session von
selbst, auch unter aelteren Tracker-Kopien. `TAIL_WRITES_MAX` hat nur noch diese eine Definition.
(2) **Eigene Session statt aller.** `apply_consolidation(by="wrap-up")` schliesst nur den Marker der eigenen
`--session-id` (`closed_by: "wrap-up"`); mitkonsolidierte fremde Sessions bleiben `pending`, headless schliesst nie.
(3) **Tracker zaehlt Fremd-Edits** (`foreign_write_count`, je Datei, auch bei `apply_patch` ueber mehrere
Dateien). Ein Marker aelterer Tracker mit Fremd-Pfaden, aber ohne Zaehler, bekommt nie einen - er wuerde
zu niedrig zaehlen und `trivial` faelschlich schliessen.
(4) **Scheibe 6: Nachtlauf.** Aktivitaet kommt aus `updated`/`foreign_updated` statt aus der Datei-mtime
(`nightly_consolidate.newest_real_dirty`, `wrapup_core` Aktiv-Pruefung) - ein Ernte- oder Stale-Stempel macht
einen alten Marker nicht mehr "jung". `wrapup_core` verschiebt auf Store-Ebene (`deferred(store not quiet)`),
solange eine dirty Session nicht nachweislich beendet ist (`session_end` nach der letzten Aktivitaet oder 12 h
Ruhe, `--quiet-hours`); `--min-age-minutes` bleibt als Untergrenze. Die Ausgabe nennt die geernteten sids
(`sessions`). Nach dem Konsolidieren laeuft `harvest_pass` ueber jeden gefundenen Store: `close_pass` schliesst
ruhige Marker nach den E7-Regeln (`closed_by`, `run: nightly`) und stempelt Marker aelter als `--max-age-days`
einmal als stale (`stale_reported` mit Snapshot - neue Arbeit loescht den Stempel). Bericht: `harvest`
(je Store closed/stale/unreadable) und `harvest_totals`. Neu: `--native-root` (Standard `~/.claude/projects`,
der originSessionId-Index wird einmal je Lauf gebaut). Wirksam erst mit dem naechsten Release (der Nachtlauf
startet die installierte Cache-Version).
(5) **Scheibe 7: GC loescht nur Geschlossenes.** `gc_dirty_markers.py` hat eine Regel: entfernt wird nur ein
Marker mit gueltiger Schliessung (`harvest_state.marker_state == "closed"`), mtime-Schutz 30 min bleibt. Die
alten Regeln "konsolidiert" und "spaeterer wrap-up" sind weg - sie loeschten die letzte Spur ungeernteter
Sessions. Vor jedem Loeschen eine Beleg-Zeile in `metrics/harvest-closures.jsonl` (sid, closed_by, closed_at,
run, edits, transcript_path, transcript_sha256, removed_at; nur Auswertung, nie Entscheidungsgrundlage); ohne
Beleg kein Loeschen. Der Store-Lock gilt je Marker und nur fuer Neu-Lesen, Snapshot-Vergleich, Beleg und
Loeschen - der Hash wird vorher gerechnet, weil der Tracker nur 2 s auf den Lock wartet. Neu: `--lock-timeout`;
die Zusammenfassung nennt `kept:` nach Zustand. Kollisionstest (zwei Sessions, eine jung: Nachtlauf, dann GC)
in `test-wrapup-core.py`. Altbestand mit `consolidated_by: wrap-up` ohne Schliessung bleibt bis zum Backfill.
(6) **Codex-Verifier 2026-10-11** (`07-codex-verifier-bericht.json`, FAIL, 4 major + 2 minor, alle an der
Quelle bestaetigt und behoben): (H1) eine noch dirty Session in einem verschobenen Store wurde geschlossen und
damit nach dem GC samt nie konsolidierter Edits geloescht - jetzt schliesst nur `closable` (nicht dirty oder
Tail eines beurteilten wrap-up; `is_tail` hat eine Definition in `harvest_state.py`), alles andere wird erst
konsolidiert; (H2) der GC benennt den Marker unter dem Lock erst um und prueft die umbenannten Bytes, bevor er
Beleg und Loeschung schreibt - ein ungelockter Tracker-Write (nach 2 s Lock-Timeout) zwischen Neu-Lesen und
Loeschen landet so in der umbenannten Datei, faellt durch die Pruefung und wird zurueckgelegt; (H3)
`foreign_write_count` gehoert zum Snapshot (Zeitstempel haben Sekundenaufloesung); (H4) ein Slash-Aufruf zaehlt
nur, wenn die Nachricht mit den Command-Tags beginnt, ein in Prosa zitiertes Tag nicht; (H5) der Kollisionstest
prueft jetzt den Ablauf ueber zwei Naechte; (H6) Doku zur mtime praezisiert.
(7) **Codex-Verifier Runde 2** (`08-codex-verifier-runde2-bericht.json`, FAIL, 5 major + 1 minor; Schluss nach
Runde 2 laut Review-Policy): behoben - `is_tail` verlangt einen erfassten `writes_since_consolidation` (kein
Standardwert 0, gleiche Regel wie `session-start.sh`), `closable` schliesst einen dirty Tail nur mit explizitem
`last_consolidated_by: "wrap-up"`; scheitert das Loeschen der geprueften Tomb-Datei (Windows: offenes Handle),
legt der GC sie zurueck statt sie als `.gc-*` liegen zu lassen; ein Slash-Aufruf zaehlt nur nach exaktem Muster
(Command-Tags am Nachrichtenanfang, beide Reihenfolgen). Als Restrisiko dokumentiert (DCO-Todo): ein ungelockter
Tracker-Write (nach 2 s Lock-Timeout) im Millisekundenfenster von `close_marker`/`_restore` und Alt-Marker ohne
Fremd-Zaehler - beide setzen eine seit mind. 12 h ruhige Session voraus, die genau in diesem Moment weiterschreibt;
Schaden hoechstens ein einzelner Write-Eintrag.
Noch offen: Backfill, Tageslauf-Allowlist und `session-start.sh` (Scheibe 8), `session_end.py` atomar (extern).

## [2026-10-11] Release v5.5.0 — Lebenszyklus Phase 2, Teil 1: Ernte-Signal ohne Ledger

MINOR (neue Store-Felder `mode`, `foreign_touched`, `transcript_path`, `cwd`, `foreign_updated`; neuer Schalter
`--central-dir`). Enthaelt auch `59c4ff2` (review_sweep: Escape-Warnung). Release-Pruefung 2026-10-11: 6 Agenten,
0 Blocker, 12 bestaetigte Befunde eingearbeitet (Punkte 8-9), DCO #9705 zurueckgestellt.
Plan `03-plan-endfassung.md` Phase 2 (T-038), Einstiegspruefung 2026-10-10 (`05-einstieg-phase2.md`): erst die
Schritte, die keinen Owner-Entscheid brauchten (E7/E20 waren offen, seit D-023 entschieden); das Ledger folgt.
(1) **Ehrlicher Stempel.** Der Nachtlauf stempelte konsolidierte Sessions mit `consolidated_by: "wrap-up"`,
obwohl kein wrap-up lief (07.-10.10. belegt); GC und Leser konnten eine beurteilte Session nicht von einer
mechanisch geernteten unterscheiden. `apply_consolidation(by=...)` schreibt jetzt `"wrap-up"` oder `"headless"`
in die dirty-Datei (`consolidated_by`, `last_consolidated_by`) und als `mode` in den Marker; jeder andere Wert
ist ein PlanError vor dem ersten Byte. `wrapup_core.py` ruft beide Stellen (Normal- und Leer-Ernte) mit
`by="headless"`.
(2) **DCO #9696.** Scheitert `extract_patterns --update` im Nachtlauf, lautet der Status
`consolidated(patterns failed)` statt `consolidated` (bleibt fail-soft, Marker wird geschrieben).
(3) **DCO #9433.** Im AI-Workspace ist die lokale `session-summary.md` zugleich die zentrale Uebergabe; das
Ueberschreiben durch `apply_session_summary` hat am 24.09. die Bloecke anderer Projekte geloescht. Jetzt erkennt
`is_central_store` (realpath + normcase gegen `<central-dir>/.agent-memory/session-summary.md`, Standard `~/AI`)
den Fall, laesst die Datei unberuehrt und meldet eine Warnung; der eigene Block kommt nur per Prepend (Step 7.6a,
`write_central`). Neu: `apply_wrapup.py --central-dir`. Der alte Guard in `wrapup_core.py` (`_inside(central,
mem)`) prueft die andere Richtung und griff hier nie.
(4) **GC schont headless geerntete Marker.** `gc_dirty_markers.py` Regel 1b behaelt Marker mit
`consolidated_by: "headless"` (sie sind bis zum Ernte-Ledger die einzige Spur einer Session ohne Judge), und ein
Konsolidierungsmarker mit `mode: "headless"` loest Regel 3 ("spaeterer wrap-up") nicht mehr aus. Der Tageslauf
ruft den GC weiter mit `--apply` (DCO #9697); ab diesem Release loescht er dabei keine headless-Spuren mehr.
Altmarker, die vor dem Fix als "wrap-up" gestempelt wurden, sind nicht unterscheidbar. Ihre SID steht nur dann
im iteration-log ("Harvested headless from working/dirty-<sid>.json"), wenn die Ernte ungecommittete Arbeit
fand; war alles committet, steht dort nur "Harvested headless from git log" ohne SID.
(5) **Dirty-Tracker: nur eigene Arbeit macht den Store dirty (DCO #9693) und Datenbasis fuer das Ledger.** Innerhalb
des Projekts ist alles eigene Arbeit, ausser ein tieferer Store ist ein eigenes Repository (`.git`; ein Stray-
oder Auto-Init-Store wie `AI/dual-bridge/scripts` zaehlt nicht als fremd); ausserhalb entscheidet der tiefste
Vorfahr mit `.agent-memory` (realpath + normcase). Ein Pfad in einem ANDEREN Store landet in
`foreign_touched[<store-root>]` (je Store hoechstens 200 Pfade, hoechstens 20 Stores; bei mehr faellt der am
laengsten nicht beschriebene weg), ohne einen der beiden Stores dirty zu machen; Hilfsskripte unter `%TEMP%`
und Pfade ausserhalb jedes Stores zaehlen nicht (Beleg 10.10.: in HOME lagen ca. 40 von 52 geernteten Pfaden
unter Temp). Liegt das Projekt selbst unter Temp (Test-
Fixtures), gilt die Temp-Regel nicht. Ein anderes Laufwerk verwirft nur diesen Pfad. Neu im Marker:
`transcript_path` und `cwd` aus dem Hook-Payload (bleiben bei spaeteren Payloads ohne Feld erhalten) und
`foreign_updated`. Eine Session, die nur in fremden Stores schrieb, hinterlaesst `dirty: false` mit
`foreign_touched`; der GC behaelt diese Spur bis zum Ledger (Regel 1c). Nach Review (Scheibe 4b): der Hook
liest stdin als UTF-8 (Claude Code escapet Umlaute im Pfad nicht), haelt fuer sein Read-Modify-Write den
Store-Lock hoechstens 2 s und schreibt danach ohne Lock (Erfassen geht vor), Tmp-Datei je Prozess.
(6) **AI-Workspace in wrap-up 7.4/7.5 und obsidian-sync.** Folge aus (3): Dort beginnt `session-summary.md` bis
Step 7.6a noch mit dem Block der vorigen Session. obsidian-sync nimmt die Zusammenfassung deshalb aus dem Plan
(`session_summary`), nicht aus der Datei; die Warnung "central handoff" in 7.4 ist erwartet. Neues Gate
`central-summary` in `tests/eval/gate_linkage.py`.
(7) **RECOVERY-Zaehlung in `session-start.sh` mit einem `grep -l`** statt einem grep je dirty-Datei: im DCO
(138 Marker) 3,5 s -> 0,13 s vom 15-s-Budget des Hooks, gleiche Zaehlung in DCO, HOME und Plugin. Der
Briefing-Test prueft jetzt die genaue Zahl (sauber, zu jung und Nachschreibungen zaehlen nicht); ohne den
`dirty`-Filter wird er rot.
(8) **Kein Nachschreib-Rabatt nach einem headless-Stempel** (Release-Pruefung 2026-10-11). Die Tail-Regel
(hoechstens 5 Writes nach dem Marker = Nachschreibungen des wrap-up, keine verlorene Arbeit) galt auch nach
dem Nachtlauf. Der ist aber ein Subprozess, den kein Hook sieht; jede spaetere Schreibung ist echte Arbeit.
Bis zu 5 Writes einer am Morgen fortgesetzten Session blieben so fuer RECOVERY und Nachtlauf unsichtbar. Jetzt
greift die Regel nur, wenn `last_consolidated_by` nicht `"headless"` ist: `wrapup_core._is_tail` (auch vom
Nachtlauf genutzt), `session-start.sh` und session-bootstrap Regel 4b (Gate-Klausel). Je ein Test, alle drei
Stellen per Mutation geprueft.
(9) Kleinere Nachzuege: Test fuer den Lock-Timeout-Fallback des Trackers (ohne Fallback rot); Schwellen-
Meldung `session-summary.md` nennt die Ausnahme AI-Workspace (zentrale Uebergabe, 5 Bloecke per 7.6a),
ebenso maintain und `references/memory-structure.md`; Gate-Zahl wrap-up 27 -> 28; Tracker-Docstring.

## [2026-10-08] Release v5.4.0 — Verdichtung: Zuordnung zu Regeln, Zeiger oben in MEMORY.md

MINOR. Plan Phase 5 gekuerzt vorgezogen (Owner-Entscheid 2026-10-07; D-021 (3)+(4), E5, E14).
(1) **Prinzip-Zeiger.** Plan-Sektion `principles` in `apply_wrapup.py`: eine Zeile `kind: "principle"` mit
summary (die Regel), `anchor` (`<datei>#<ueberschrift>` oder `#^r-<slug>`, muss beim Schreiben aufloesen),
Mitgliedern in `derived_from` (lokale IDs muessen live sein, `store/Lnn` und `native:` gelten als Beleg),
importance = Maximum der Mitglieder, kein review_after. Derselbe Anker erneut fuehrt Mitglieder zusammen statt
eine zweite Zeile anzulegen. Die Mitglieder bleiben byte-gleich.
(2) **MEMORY.md-Block am Dateianfang** (E14): Claude Code laedt die ersten 200 Zeilen / 25 000 Bytes - am Ende
wurde der Block zuerst abgeschnitten. Reihenfolge: Zeiger zuerst (mit "+n Belege", Mitglieder werden gefaltet),
dann approved nach importance vor Datum, hoechstens 3 Codex-Tipps (vorher 10 von 20). Ein Altblock am Ende
wandert nach oben, Handzeilen bleiben byte-gleich. Jeder Lauf prueft die Anker; ein verlorener erscheint als
"(Anker fehlt — prüfen)". Probe vorab: in 14 echten MEMORY.md waren die Marker nie beschaedigt; Sessions
schreiben ihre Index-Zeilen unter den Block.
(3) **`scripts/learnings_lifecycle.py`** (rein lesend): `propose` (TF-IDF der Learnings gegen den Regelkatalog,
Katalog aus `--catalog` oder `rule_catalog` in `~/.claude/agentic-os.local.json`) und `report`
(eligible/anchored/pointers). Die Scores sind Hinweise; klassifiziert wird im Gate.
(4) `/agentic-os:maintain` Step 5c "verdichten": Karten (hoechstens 10 je Runde), `[j/n]` je Karte, neue Regel
nur bei >= 3 Mitgliedern aus >= 2 Stores.
Codex-Verifier Runde 2 eingearbeitet: abgeloestes Mitglied abgelehnt, Mitglieder-Obergrenze beim Zusammenfuehren vor dem
ersten Byte geprueft, Faltung nur fuer angezeigte Zeiger, Zeilenlimit auch bei langem Anker, '#' im Dateinamen,
Altblock in der Dateimitte (Handzeilen danach byte-gleich), AGENTS.md faltet Mitglieder; restore verwirft einen
Vorgaenger, dessen kollidierender Nachfolger verworfen wurde.
Nicht in diesem Release: taeglicher Anker-Check im Tageslauf (die Projektion prueft bei jedem Lauf), Zeiger in
AGENTS.md vorn, obsidian-sync Step 5 nur noch mit qualifizierten IDs, native Notizen als Belege.

## [2026-10-08] Release v5.3.0 — Schreibbasis und Rueckholung der Archive

MINOR. Phase 1 des Gedaechtnis-Lebenszyklus (D-021): Was frueher nach Anzahl oder Alter archiviert wurde,
kommt ueber den einzigen Schreiber zurueck - erst nachdem drei Voraussetzungen stehen.
(1) **Store-Lock.** `scripts/store_lock.py`: Betriebssystem-Lock auf `working/store.lock` (`msvcrt.locking` bzw.
`fcntl.flock`; das OS gibt ihn bei Absturz frei, die Datei wird nie geloescht; Timeout 10 s = Exit 2). Die erste
Fassung (O_EXCL-Datei, Stale-Bruch nach 30 s) hatte laut Codex-Verifier Runde 2 ein Rename/Delete-Race, in dem zwei
Schreiber gleichzeitig eintreten konnten. Gehalten von `apply_wrapup.py`, `extract_patterns.py`, `ingest_codex_memory.py` und den
Schreibbloecken von `wrapup_core.py` - nie ueber einen Subprozess. Gegenprobe: ohne Lock verlieren 8 parallele
apply-Laeufe Zeilen (6 statt 11), mit Lock keine. Die Projektionen schreiben per `mkstemp` statt fester `.tmp`.
(2) **Zeilenvalidierung beim Schreiben.** `learnings/learnings.json` ist jetzt applier-eigen; die Eigentums-
pruefung ist unabhaengig von Gross-/Kleinschreibung (`Learnings/Learnings.json` kam vorher durch). Jede
geschriebene Zeile: importance JSON-int 1..5 (vorher wurde `"5"` umgewandelt und `None` stuerzte nach dem
Iterations-Log ab), tags/derived_from Listen, derived_from hoechstens 30, superseded_by mit echtem Nachfolger
oder Beleg-Praefix (`fixed:`/`obsolete:`/`moved:`/`codex:`), keine Zyklen. Altbestand blockiert nie, `--lint`
meldet ihn. `learnings.md` rendert None- und 0..1-Float-importance, statt abzustuerzen bzw. die Zeile zu verstecken.
(3) **Rueckholung.** `scripts/restore_plan.py` (rein lesend) klassifiziert Archivzeilen (Kandidat, Dublette,
Beinahe-Dublette >= 0,8, ID-Kollision, Float-importance, haengendes superseded_by, Codex-Veto, ungueltig) und
die Pattern-Schutzklasse (ready/candidate, confidence >= 0,7, skill_candidate, von einem Learning zitiert).
`apply_wrapup.py` Sektion `restore` entscheidet gegen den frischen Store: freie Archiv-ID bleibt (Zitate
gueltig), belegte ID -> naechste ID + `legacy:<id>`, Fehlzeile wird verworfen und berichtet, zweiter Lauf
aendert nichts; vorher Snapshot (`scripts/store_snapshot.py`, ausserhalb des Stores, ohne identity,
Retention 10 + Tagesstaende 30 Tage). `extract_patterns.py --restore-archive --ids` holt Patterns mit
unveraenderten Zahlen zurueck (D-013). Archivdateien werden nie geschrieben. Ablauf mit Owner-[j/n] je Store:
`/agentic-os:maintain` Step 5b.
(4) **Sichtbarkeit.** `review_sweep.py --charges` legt jede pruefbare Zeile in genau eine Charge
(`due:YYYY-MM`, `ohne-termin`, `restored:<store>`) - Zeilen ohne review_after fielen bisher durch jede
Pruefung. Kein kuenstliches review_after bei der Rueckholung.
(5) **wrap-up Step 3a im Code** (Skill 4.9): Jaccard >= 0,6 ist Dublette und frischt last_relevant des
Treffers auf; der Dry-Run liefert `near_duplicates` (0,2-0,6) fuer das Urteil `duplicate_of`. Das Modell liest
learnings.json nicht mehr ganz (DCO: ca. 30-35k Tokens je wrap-up).
Bewusst nicht in diesem Release: `release/release.py` (eigenes Todo) und der Snapshot vor JEDEM wrap-up -
gesnapshottet wird vor Massenaenderungen (restore), normale wrap-ups haengen nur an.

## [2026-10-07] Release v5.2.1 — Verluste stoppen: nur melden, kein stilles Leeren, IDs ueber Archiven

PATCH. Ergebnis einer Analyse des Gedaechtnis-Lebenszyklus am 2026-10-07 (Owner-Entscheid D-021).
(1) **Nichts wird mehr nach Anzahl oder Alter verschoben.** `/agentic-os:maintain` Step 3 hielt "die
neuesten N" und verschob den Rest in `*-archive-*`-Dateien; Step 4 archivierte Patterns (auch `ready`) und
superseded Decisions. Archivdateien liest der Atlas nicht - so fielen Langzeit- und importance>=4-Learnings
aus dem Abruf. maintain meldet jetzt nur noch (Marker `(no-archive)`), `memory-thresholds.sh` formuliert jede
Zeile als "report only", der Dirty-Marker-GC laeuft in maintain nur als Vorschau. Die Learnings-Decke
1000/2000 aus ed6a957 (Owner-Entscheid 2026-10-06) ist Teil dieses Release - sie stand bis dahin nur lokal
und in einem von Hand gepatchten Cache.
(2) **Der einzige Schreiber leerte eine unlesbare Datei still.** `apply_wrapup.load_json` benannte eine
nicht parsebare Store-Datei in `.corrupt.bak` um - auch bei `--dry-run` - und der Lauf schrieb danach eine
`learnings.json` nur mit den neuen Zeilen, IDs ab L1, Exit 0, ohne Warnung. Ein UTF-8-BOM genuegte
(an einer Temp-Kopie reproduziert). Jetzt: `utf-8-sig` (BOM ist keine Korruption); eine wirklich kaputte
Datei bricht den Lauf mit Exit 2 VOR dem ersten Schreibzugriff ab (alle Store-Dateien werden vorab
gelesen), die Datei bleibt unangetastet. Gleiches fuer `extract_patterns.py`; `ingest_codex_memory.py`
liest BOM-tolerant. session-bootstrap und wrap-up beschreiben keine Umbenennung mehr - Reparatur nur ueber
maintain Step 2.
(3) **IDs in Archiven sind vergeben.** `next_id` (Learnings, Decisions, Errors, Tasks), der Codex-Ingest und
`next_pattern_id` zaehlten nur die Live-Datei; im AI-Store waere als naechstes P008 vergeben worden, das
archiviert schon existiert. Archive (`{stem}-archive-*.json`, `{stem}-archive.json`, falsch benannte
`{name}-archive-*.json`) heben jetzt die Nummer innerhalb der Live-Familie an, stimmen aber nicht ueber die
Familie ab. Voraussetzung fuer eine spaetere Rueckholung ohne doppelte IDs.
(4) `review_sweep.py` pruefte `status` statt `bridge_status`: zurueckgezogene (retired) und vom Owner
abgelehnte (rejected, Veto-Gedaechtnis) Eintraege standen in der Pruefliste; die Fusszeile empfahl ein Feld,
das kein Leser kennt.
(5) Die stillgelegte globale Schicht (`~/.claude-memory/global/STILLGELEGT.md`, G-05) wird nicht mehr
beschrieben: `global_decay.py` endet dort mit "skipped (stillgelegt)", `sync-context` und `memory-audit`
pruefen die Datei zuerst.
Adversariales Review vor dem Push (9 Agenten, jeder Befund gegengeprueft), eingearbeitet: Die Vorab-Pruefung
las nur das Parsen der Live-Stores - jetzt auch Top-Level-Typ, die Archive genau der Familien, fuer die der
Plan IDs vergibt, die UTF-8-Lesbarkeit der Textdateien, die der Plan anhaengt, und bei `consolidate` die
Dirty-Dateien (vorher konnte ein Lauf Iterationen schreiben und dann abbrechen). Ein kaputtes Archiv blockiert
nur noch Laeufe, die eine ID vergeben (`extract_patterns --refresh` liest Archive gar nicht mehr). `main()` und
der Nachtlauf (`wrapup_core`) fangen Dekodier-/Formfehler und liefern JSON statt Traceback.
`preprocess_state.open_tasks` zaehlte `closed`, `cancelled` und `deferred` als offen - der Nachtlauf schrieb sie
als offene Punkte in Summary, Handoff und Board (aelter als 5.2.1). session-bootstrap (Error Handling),
wrap-up (open-tasks) und DEPENDENCIES beschrieben noch Neuanlage bzw. Archivierung; ein validate-skills-Test
bindet jetzt die gesamte aktive Doku. maintain Step 2 repariert in place statt leer neu anzulegen.
Codex-Verifier (4 Befunde, Filter + Quellenpruefung): bestaetigt und behoben - eine Store-Datei mit dem
JSON-Wert `null` galt in der Vorab-Pruefung als fehlend (Folge: TypeError nach dem Iterations-Log);
`extract_patterns` behandelte jeden Lesefehler des Iterations-Logs als leer und liess einen Dekodierfehler als
Traceback durch (jetzt nur fehlende Datei = leer, sonst Exit 2 mit JSON). Widerlegt: "Nachtlauf liest
Dirty-Dateien erst nach dem Schreiben" (`cmd_apply_headless` liest sie strikt vorab, Test vorhanden). Belassen:
`review_after` wird am Tag NACH dem Datum faellig (Feldname "after", Verhalten aelter als 5.2.1).
Tests: neu `test-memory-thresholds.sh`; apply_wrapup 150, extract_patterns 88, wrapup_core 83, preprocess_state,
ingest, review_sweep, global_decay und validate-skills (108) erweitert.

---

## [2026-10-01] Release v5.2.0 — AGENTS.md-Kurzfassungen, summary-Feld, Zeilenenden erhalten

MINOR (neues optionales Store-Feld `summary`). Drei Folgepunkte aus 5.1.5.
(1) `bridge_projection.py` (AGENTS.md fuer Codex) kappte Learnings hart bei 220 Zeichen mitten im Wort, ohne
Whitespace-Normalisierung (ein Zeilenumbruch im Text sprengte die Liste), Zeilen bis ~250 Zeichen. Jetzt
dieselbe Regel wie der MEMORY.md-Block: neues Modul `scripts/projection_text.py` (Kurzfassung <= 150 Zeichen
an der Wortgrenze, jede Zeile <= 200, Verweiszeile auf den Volltext) als einzige Quelle fuer beide
Projektionen; auch Task-Titel halten die 200 ein. `TEXT_CAP` entfaellt.
(2) Optionales Feld `summary` in `learnings.json`: die Kernaussage in einem Satz (<= 150 Zeichen), von
wrap-up Step 3b geschrieben (fuer `importance >= 4` dringend empfohlen). Beide Projektionen zeigen es statt des
Textanfangs, der meist Kontext statt Schlussfolgerung ist. Additiv, nie backfilled; laenger als 150 -> bleibt,
Tally-Warnung, die Projektion kuerzt. Schema in wrap-up SKILL.md 3b + `references/wrapup-schemas.md`.
(3) Beide Projektionen lasen im Textmodus und schrieben mit `newline=""` - eine CRLF-Datei wurde LF (beim
Neuerzeugen nach 5.1.5 am DCO-Index beobachtet), entgegen der Zusage "ausserhalb der Marker byte-identisch".
Jetzt behalten sie das Zeilenende der vorhandenen Datei (Regel wie `handoff.py` seit 5.1.2); die Ladequote
zaehlt die tatsaechlich geschriebenen Bytes inklusive CR.
Codex-Verifier, fuenf Befunde: gemischte Zeilenenden und ein BOM vor dem Startmarker (Block wurde nicht
erkannt und verdoppelt) - die Projektionen lassen jetzt alles ausserhalb des Blocks roh und schreiben nur den
Block im Stil der Datei; `strip_block` liegt einmal in `projection_text.py` und trimmt den eigenen Trenner auch
bei CRLF (sonst waere pro Lauf eine Leerzeile gewachsen); lange `project_id` haelt die Task-Ueberschrift <= 200;
ein Test pruefte die falsche Ausgabe. Abgelehnt: "Leerzeile vor dem Marker geht verloren" - das ist der Trenner,
den die Projektion beim Einfuegen selbst setzt.
Tests: apply_wrapup 135/135, memory-index-projection 41, bridge-projection 63 Checks; ALL TEST SUITES PASSED.

---

## [2026-10-01] Release v5.1.5 — learnings.md mit Kopf, Decay einmal pro Stufe, MEMORY.md-Kurzfassungen

PATCH. Drei Befunde aus einem `/agentic-os:maintain`-Lauf am 2026-10-01 (Plugin 5.1.4).
(1) `apply_wrapup.py` schrieb `learnings.md` ohne den Kopf `*Auto-generated from learnings.json — do not
edit directly.*`, den maintain 5.2 und memory-audit pruefen - jeder Store galt als "regenerate", und die
Doku (wrap-up 3c: nach Datum gruppiert; maintain 3: von Hand kuerzen/deduplizieren) beschrieb ein anderes
Format als das Skript. Eine Wahrheit: `learnings.md` ist reine Projektion aus `apply_wrapup.py` (Kopf, dann
`## Importance 5..1`, neueste zuerst). Neu `apply_wrapup.py <mem> --render-learnings` (ohne Plan, ohne Marker)
fuer maintain 3/5.2; der Init-Platzhalter in `mem-schema.sh` ist byte-identisch zum Render eines leeren Stores.
(2) maintain 4b zog die 90-Tage-Stufen vom gespeicherten Wert ab - jeder weitere Lauf wertete dieselbe Stufe
erneut ab. Neu `scripts/global_decay.py` (Preview, `--apply`) als einziger Ort der Regel: Buchfuehrung je
Eintrag mit `decay_steps_applied` + `decay_anchor` (das `last_relevant`, gegen das gezaehlt wurde), nur die
Differenz wird abgezogen; ein Recall verschiebt `last_relevant`, der Zaehler beginnt dann neu (ein Zaehler ohne
Anker haette die naechsten Stufen verschluckt). Eintraege mit Zaehler aber ohne Anker (manueller Workaround vom
2026-10-01) gelten als gegen das aktuelle `last_relevant` gebucht. Zwei Nebenfunde: `last_relevant` steht im
Bestand teils als ISO-Zeitstempel (jetzt gelesen), und der alte Helfer hob Werte unter 0,3 auf 0,3 an (jetzt
unberuehrt). `apply_decay` aus `global-schema.sh` entfernt, ein Test haelt die Regel an einer Stelle.
(3) `memory_index_projection.py` begrenzte nur die Anzahl (20), nicht die Laenge - der Bruecken-Block machte
in einem Projekt 12 von 13,5 KB der `MEMORY.md` aus. Jetzt Kurzfassung (Whitespace normalisiert, ab 150 Zeichen
an der Wortgrenze mit `…` gekuerzt) hinter der `[Lnn]`-ID, jede Zeile <= 200 Zeichen, Verweiszeile auf den
Volltext in `learnings.json`.
(4) `native_memory_audit.py`: Die Injektionsstufe hing an selbst gesetzten 10/16 KB, und der Docstring
behauptete, MEMORY.md werde vollstaendig geladen. Claude Code laedt aber nur die ersten 200 Zeilen ODER 25 KB
(code.claude.com/docs/en/memory; offen, ob 25 000 oder 25 600 Bytes gemeint sind - die strengere Lesart
25 000 gilt). Stufe jetzt = Anteil der staerker ausgelasteten Grenze: ok < 60 %, warn < 85 %, critical < 100 %,
truncated >= 100 %, bestimmt auf dem UNGERUNDETEN Verhaeltnis (21 249 B = 84,996 % bleibt warn). Zeilen
binaer gezaehlt (CRLF = eine Zeile, letzte Zeile ohne Umbruch zaehlt). Neue Felder `memory_md_lines`,
`load_pct`, `load_limit`; Summary-Zeile nennt "(davon N abgeschnitten)". `memory_index_projection.py`
nutzt dieselbe Regel und meldet seine Ladequote; ab 100 % warnt es, weil der Bruecken-Block am Dateiende als
Erstes abgeschnitten wird.
Codex-Verifier zu (1)-(3), vier Befunde, alle eingearbeitet: `--render-learnings` liest strikt (kaputte oder
fehlende Quelle -> Exit 2, nichts umbenannt oder geschrieben; vorher Quarantaene + leere Projektion);
die 200-Zeichen-Grenze gilt auch bei ueberlanger ID; `global_decay.py` ueberspringt ungueltige
`decay_steps_applied` und meldet sie (`skipped`) und schreibt erst, wenn alle Stores berechnet sind (vorher
Abbruch nach halbem Schreiben); DEPENDENCIES-Kopf nennt `global_decay.py`. Zweiter Verifier-Lauf
(#9543 + Fixes), drei Befunde eingearbeitet: `--render-learnings` lehnt auch Nicht-Objekt-Zeilen mit Exit 2
ab; `global_decay.py` meldet Eintraege mit unlesbarem `last_relevant` oder nicht-numerischer Confidence als
`skipped` statt sie still als `unchanged` zu zaehlen (archivierte bleiben bewusst ausser Betracht); die
Projektion meldet die Ladequote auch bei 0 freigegebenen Eintraegen.
Tests: apply_wrapup 132/132, validate-plugin 150/150, validate-skills 101/101, native-memory-audit 44 Checks,
memory-index-projection +13, neu test-global-decay (28 Checks); ALL TEST SUITES PASSED.

---

## [2026-09-26] Release v5.1.4 — Wiki-Notizen schema-konform, Rolling-Synthese ohne Nachtraege

PATCH. Befund aus dem Wiki (DCO #9450, 2026-09-25): Der WikiRAG-Rebuild stand vom 2026-07-22 bis
2026-09-25 still, zuletzt blockiert von zwei ungueltigen Session-Notizen und einer Rolling-Synthese mit fuenf
angehaengten "Nachtrag"-Abschnitten. (1) `wrapup_parts/wikinote.py` schrieb `agent: claude-code-headless`;
das Wiki-Schema kennt nur kanonische Werte -> jetzt `agent: claude-code`, "headless" bleibt Tag. Test pinnte
den falschen Wert und prueft jetzt das Gegenteil; Querprobe gegen den echten Wiki-Validator: 0 Fehler.
(2) `skills/obsidian-sync/SKILL.md`: Vorlage enthaelt `query_kind: session` (fehlte, Hermes-Notiz 2026-09-24)
und die Regel fuer kanonische `agent`-Werte. Step 5 sortiert Learnings in den passenden Abschnitt ein, kennt die
Wiki-Caps (5 Abschnitte, 15 Eintraege, 200 Zeilen) und verbietet angehaengte Nachtrag-Abschnitte; blockiertes
In-place-Edit -> ganze Seite per Write oder Learning melden. Suite: ALL TEST SUITES PASSED (wrapup-core 81/81).

---

## [2026-09-25] Release v5.1.3 — Codex-Ingest als Snapshot-Sync + origin-Feld

PATCH. Befund membrain-Eval T-46 (2026-09-25): Die Claude-Frage B1 fiel 2/2 aus, weil
`ingest_codex_memory.py` nur exakt deduppte. Jede Codex-Umformulierung legte einen neuen Kandidaten an, und die
Duplikate verdraengten den DCO-Eintrag L186 aus der Bridge. Gemessen: Jaccard 0.8 faengt nur fast woertliche
Fassungen (0.96), echte Umformulierungen liegen bei 0.40-0.56. Neu: Die aktuelle `memory_summary.md` ist Kanon.
Fast identische Fassungen (>= 0.8) werden in-place ersetzt (Status bleibt), nicht mehr gelistete Tipps werden
`retired` (`superseded_by` verweist auf den Nachfolger ab 0.5), Umformulierungen abgelehnter Tipps bleiben
abgelehnt (`dup-rejected`), zurueckkehrende Tipps werden als Kandidat reaktiviert. Ein leerer Parse retiriert
nichts. membrain T-52 (Teil Codex-Bridge): Codex-Eintraege tragen `origin: "agent"`. Ingest-Tests 25 -> 47 Checks. Codex-Verifier (fe63f2b): 4 von 5 Befunden eingearbeitet (Gleichstand geht ans Veto, Nachfolger auch unter bestaetigten Eintraegen, origin-Backfill, Projektionen nach dem Ingest neu); abgelehnt: last_relevant an Nicht-Codex-Treffern ist gewolltes Relevanzsignal.

---

## [2026-09-24] Release v5.1.2 — BOM der Zieldateien erhalten

PATCH. Befund im Wrap-up nach dem ersten Echtlauf: `wikinote.py` (und derselbe Pfad in `handoff.py`) las mit
`utf-8-sig` und schrieb ohne BOM zurueck - der Echtlauf entfernte das BOM aus `~/wiki/index.md` und `log.md`.
Beide Writer behalten jetzt BOM und Zeilenenden der vorhandenen Datei. Tests +2 (80 Checks). BOMs im Wiki von
Hand zurueckgesetzt.

---

## [2026-09-24] Release v5.1.1 — Zeilenenden des zentralen Handoffs erhalten

PATCH. Befund aus dem ersten beobachteten Echtlauf von 5.1.0 (11:05): `handoff.py` schrieb die
CRLF-Dateien `~/AI/.agent-memory/session-summary.md` und `~/AI/cross-project-status.md` als LF zurueck -
inhaltlich nur die DCO-Sektion geaendert, aber Ganzdatei-Diff. Jetzt behalten `handoff.py` und
`wikinote.py` die Zeilenenden der vorhandenen Datei (neue Dateien LF). Test „CRLF file stays CRLF“ (+1,
78 Checks). Die zwei Dateien wurden inhaltsgleich auf CRLF zurueckgestellt (Backup vorher gezogen).
Nebenbefund, nicht angefasst: das Status-Board fuehrt DCO schon vor dem Lauf doppelt
(`dynamic_central_orchestrator (DCO)` Z.97 und `dynamic-central-orchestrator` Z.197) - der Lauf
aktualisiert nur die erste; Aufraeumen ist Owner-Sache.

---

## [2026-09-24] Release v5.1.0 — headless wrap-up + naechtliche Konsolidierung (T-028 Durchstich, V4)

MINOR (neue Faehigkeit). Owner-Auftrag: wrap-up soll „ohne meine Disziplin“ laufen. Plan
`docs/superpowers/plans/2026-09-24-t028-headless-consolidation.md`; zieht den headless-Pfad der V3-Spec
vor und haengt V4 als naechtlichen Lauf an (Design-Input R2 aus membrain/memopenclawharvest.md statt
SessionEnd-Ausloesung). Der Judge-Umbau (Skill-Body ≤3 Turns, `pre`, Plan-Pfad) bleibt T-028b.

- **`scripts/wrapup_core.py apply --headless`:** Iterationen (git log seit max(dirty-Start, letzter
  wrap-up) + uncommitted dirty-Dateien; ab 9 Commits nach Typ gruppiert) → `apply_wrapup`
  (`apply_iterations`, `apply_session_summary`, zuletzt `apply_consolidation`) → Pattern-Update →
  zentraler Handoff + Board → Wiki-Note → Projektionen. **Nie** `apply_user_candidates`, Learnings,
  Decisions, soul. Skips: keine echte dirty-Arbeit (Nachlaeufer-Regel wie RECOVERY), aktive Session
  (juengste dirty-Datei < 120 min). Leere Ernte → nur Marker (RECOVERY zu), reiche Summary/Handoff bleiben.
  Store-Fehler/unlesbare Evidenz → Exit 2 ohne Marker; Handoff/Wiki/Projektion fail-soft.
- **`scripts/wrapup_parts/`** (statt `wrapup_core/` der Spec, das Paket haette das Modul verdeckt):
  `harvest.py`, `handoff.py` (Demote, Ownership-Dedup ueber normalisierte Namen + `project_aliases`,
  Cap 5, Board-Sektion, Drift-Merge via `handoff_write_guard.file_state`), `wikinote.py` (Note +
  index/log, idempotent je Projekt und Tag, Gate `sync_enabled`/`session_note_threshold`).
- **`scripts/nightly_consolidate.py`:** Discovery (scandir, Tiefe 4, Sperrzone `~/ich`, ohne
  node_modules/worktrees), nur Arbeit juenger als 14 Tage, aelteste zuerst (juengstes Projekt oben im
  Handoff), Kill-Switch, JSONL-Bericht. Launcher + Windows-Task in `~/AI/Hooks-bau/nightly-consolidation/`.
- **Tests:** `tests/test-wrapup-core.py` (77 Checks, nur tmp-Projekte/-Zentrale/-Wiki/-Home),
  in `run-all.sh`. `apply_wrapup.py` + seine Tests unveraendert.
- **Befunde aus Echtdaten-Trockenlauf + Kopie-Lauf (DCO-Klon), alle per Test gefixt:** 145 alte
  Commits (since), leerer Block haette reiche 08:20-Uebergabe ueberschrieben, 145 Einzel-Iterationen,
  `dynamic-central-orchestrator` vs `dynamic_central_orchestrator (DCO)` → Board-Duplikat, ueberlange
  Commit-Betreffe.
- **Regelabweichung:** Versions-Bump kam nicht im ersten Commit des Releases (VERSIONING Regel 1),
  sondern nachgezogen.

---

## [2026-09-10] Release v5.0.4 — Bridge-Block Diaet (Cap 10 → 6, Text-Cap 220)

PATCH. Anlass membrain T-47 (DCO-Startkontext): der generierte AGENTS.md-Bridge-Block
lag bei 5,7 KB, Learnings 450-600 B je Eintrag.

- **bridge_projection.py:** Learnings-Cap `CAP` 10 → 6 (Ueberhang bleibt sichtbar als
  `(n ältere: learnings.json)`), neu `TEXT_CAP = 220` — Learning-Text wird wie der
  Task-Titel mit `…` gekuerzt; learnings.json bleibt kanonisch und vollstaendig.
  Gemessen DCO: 5,7 → ~2,3 KB. Tests: Cap-Fall auf 6 angepasst, Text-Cap-Fall neu (+2).

## [2026-09-09] Release v5.0.3 — Codex-Verifier-Befunde zu 5.0.2 (4 MEDIUM, 1 LOW)

PATCH. Verifier-Lauf (`codex exec --sandbox read-only`, Verdikt PARTIAL) gegen 7d2b1bf.

- **Promotion-Dedup (MEDIUM):** Jaccard-Schwelle 0,6 → 0,8 und Zitat-Suffix `(UCn, Datum)`
  wird vor dem Vergleich entfernt (sonst lag ein echtes Duplikat bei genau 0,60 und eine
  verwandte, andere Praeferenz bei 0,64). Jeder Skip schreibt jetzt einen
  `user.md/skipped-duplicate`-Eintrag mit der getroffenen Zeile ins user-changelog —
  eine negierte Restatement-Praeferenz („niemals") ist per Jaccard nicht erkennbar,
  darf aber nicht stumm verschwinden. Test 34 erweitert (+ Gegenprobe).
- **Pattern-Ref-Check (2× MEDIUM):** `patterns.json = null` warf `AttributeError` und
  unterdrueckte den restlichen State — `_rows` typgeprueft, Aufruf fail-soft gekapselt.
  Regex auf `P0\d{2}` verengt (`P100`/`P250` in Prosa sind keine Pattern-ids). Tests +2.
- **Subdir-Guard (MEDIUM):** Session in einem Unterverzeichnis eines Repos, dessen Wurzel
  einen Store HAT, bekommt jetzt das Briefing/Recovery aus dem Root-Store (PROJECT_DIR
  wird auf das Toplevel umgebogen, Hinweiszeile im additionalContext) statt eines
  stillen `exit 0` vor dem JSON-Vertrag. Ohne Root-Store bleibt es beim Skip. Test +3.
- **stdin-Fail-soft (LOW):** `ValueError` (geschlossenes stdin) in beide
  `reconfigure`-Guards aufgenommen.

## [2026-09-09] Release v5.0.2 — stdin ist UTF-8 (Mojibake-Quelle), E2-Cap 40 → 20

PATCH laut VERSIONING: „verhaelt sich jetzt korrekt".

- **Mojibake-Ursache gefunden und behoben:** `apply_wrapup.py` und `extract_patterns.py`
  lesen den Plan per Heredoc von stdin; stdout war seit 4.x auf UTF-8 umgestellt, stdin
  blieb auf Windows cp1252. Jeder Gedankenstrich im Plan landete als `â€”` im Store
  (membrain L57/L59/L60 + session-summary, DCO L177–L179 + `Â§`, agentic-os L34 + user.md
  UC12). Fix: `sys.stdin.reconfigure(encoding="utf-8")` neben dem stdout-Reconfigure.
  Test 33 in `test-apply-wrapup.py` (roh-UTF-8-Plan unter `PYTHONIOENCODING=cp1252`;
  gegen die 5.0.1-Version rc 2, jetzt gruen). Bestandsdaten in allen drei Stores
  repariert (cp1252→utf-8-Redecode, 0 Restfunde).
- **E2-Cap 40 → 20 Zeilen** in `memory_index_projection.py` (Owner-Entscheid T-43,
  membrain): der MEMORY.md-Block ist der teuerste Posten des Startkontexts (~370 B/Zeile);
  Overflow-Zeile verweist auf learnings.json. Test angepasst (25 approved → 20 + 5 overflow).
- **V7-Hygiene (Gesamtanalyse):**
  - `apply_wrapup.py` promotet keinen Kandidaten mehr, dessen id schon in user.md zitiert
    ist oder dessen Text eine bestehende Zeile fast wiederholt (Jaccard ≥ 0,6) — Tally
    `promotion_skipped_duplicate`, Queue-Status `duplicate_of_existing`; Test 34 mit dem
    realen UC1–UC3-Fall vom 2026-07-27. Die 3 Duplikate im eigenen user.md entfernt.
  - `preprocess_state.py` meldet Learnings, die eine nicht existierende Pattern-id zitieren,
    als `validation_errors` (`L5 references unknown pattern P006`); L5/L10/L12 auf
    `G-pattern-005` umgehaengt, toter P004-Verweis aus patterns.json entfernt.
  - `session-start.sh` initialisiert keinen Store mehr in einem Unterverzeichnis eines
    Git-Repos (77 Stub-Stores in Scratch-/Work-/Temp-Ordnern gefunden); Nicht-Git-Ordner
    (AI-Workspace) und Repo-Wurzeln initialisieren weiter. Guard-Suite +5 Faelle.
    Stub-Loeschung bewusst NICHT durchgefuehrt: 60 liegen in `%TEMP%` (Test-Artefakte),
    der Rest sind Fixtures/Quarantaene/Loop-Work-Dirs.
  - Doku: `plugin.json`-description auf einen Satz, `CONSUMERS.md` auf die realen Konsumenten
    (research-pipeline/quality-gate raus; haengende Referenzen in dome-loop und
    devil-advocate-swarms benannt), `ANALYSE.md` (2.0.0) nach `docs/archive/`.

## [2026-09-08] Release v5.0.1 — wrap-up: Batch-Write vor Wiki-Sync/Handoff, Marker als eigener Call (T-024, L44)

PATCH laut VERSIONING: „verhaelt sich jetzt korrekt", keine neue Faehigkeit.

- **Step 8.5 → Step 7.4 (batch-apply):** der Haupt-Batch-Write (learnings, decisions,
  session-summary, open-tasks, identity) laeuft jetzt VOR obsidian-sync (7.5), dem zentralen
  Handoff (7.6) und dem Commit-Angebot (8). Vorher las obsidian-sync bei jedem regulaeren Lauf
  den Stand VOR der Session (L44: 0 statt 2 substanzielle Learnings gesehen), und der
  Memory-Commit wurde angeboten, bevor die Dateien existierten.
- **Step 9.5 ist ein eigener Marker-Call** (`{"consolidate": true}` an `apply_wrapup.py`), der
  Hauptplan traegt kein `consolidate` mehr. Sonst landen Wiki-Note und Handoff-Dateien als
  Tail-Writes hinter dem Marker und loesen im naechsten Bootstrap RECOVERY-Fehlalarme aus
  (heute live: 6 Tail-Writes, Downgrade-Schwelle 5). Drei Batch-Calls pro Lauf: 1.5
  (iterations), 7.4 (Rest), 9.5 (Marker).
- **Tests:** 2 Ordnungs-Assertions in `validate-skills.sh` (batch-apply vor Wiki-Sync +
  Handoff; consolidation-marker hat eigenen Call, batch-apply-Plan ohne consolidate),
  erst rot, dann gruen. Bekannte Einschraenkung: der Marker-Call kennt den Tally des
  Hauptlaufs nicht, `learnings_added` im Marker ist daher 0 (informativ, Bootstrap liest
  nur `last_wrapup` + `consolidated_sessions`).
- **T-026 geschlossen:** Live-Verifikation in neuer Session — maintain/log/sync-context
  fehlen in der Skill-Liste, `disable-model-invocation: true` wirkt auf Command-Dateien.

## [2026-09-08] Release v5.0.0 — Portfolio-Schnitt: 9 Skills → 5, mechanische Skills werden Commands

Owner-Entscheid aus der Gesamtanalyse (`~/AI/membrain/memgesamtanalyse-2026-09.md`, F6/V5),
Reihenfolge V5 → V3 → V4 (V5 raeumt V3 den Tisch frei). MAJOR laut VERSIONING: Skills entfallen.

- **Archiviert nach `_archived/` (reversibel, `git mv`):** `skills/self-improve` (still seit
  2026-06-21, 21 KB Policy ohne Nutzungsnachweis), `commands/rollback`, `commands/auto-commit`
  (nur von self-improve gerufen), `improvements/` (Loop-State). Der Eval-Harness (Lever 6)
  lebt in `tests/eval/` weiter. 17 validate-plugin- und 10 validate-skills-Bloecke entfernt.
- **`memory-maintenance` → `/agentic-os:maintain`:** Command mit Skript-Kern
  (`memory-thresholds.sh`, `gc_dirty_markers.py`, `native_memory_audit.py`, `review_sweep.py`,
  `extract_patterns.py --refresh`). wrap-up Step 9 ruft den Skill nicht mehr auf, sondern druckt
  die `THRESHOLD:`-Zeilen und empfiehlt den Command (L34/D-010: jede Skill-Body-Injektion
  riskiert einen vollen Prefix-Cache-Rewrite).
- **`iteration-logger` → `/agentic-os:log "<summary>"`:** baut einen `iterations`-Plan und
  schreibt ueber `apply_wrapup.py` (einziger Writer seit 4.16.0). Trigger-Phrasen entfallen —
  der Body war 70 % Mechanik.
- **`sync-context` → `/agentic-os:sync-context [pull|push|sync]`:** war schon
  `disable-model-invocation: true`; jetzt ein Command, dessen Regeln (Privacy-Filter,
  Promotion-Gate, Provenance, Recency-Supersession, Pull-Lifecycle) unveraendert getestet werden.
- **Bleiben Skills (echter Urteilsanteil):** session-bootstrap, wrap-up, pattern-extractor
  (Steps 6.5/6.6), context-keeper, obsidian-sync. `scripts/model-routing.sh` fuehrt genau
  diese fuenf.
- Commands jetzt 6: init, status, memory-audit, maintain, log, sync-context. Die drei neuen
  tragen `disable-model-invocation: true` — ein Command ist sonst ueber das Skill-Tool
  aufrufbar und seine Description laedt in jeden Prompt (Codex-Verifier-Finding; Test im
  Invocation-Contract). `apply_wrapup.py` fuehrt die Identity-Applier nur noch fuer Plaene mit
  `user_candidates`/`soul_candidates`-Sektion oder `consolidate: true` aus, damit `/agentic-os:log`
  nie nach `user.md` promotet (Prinzip 8; vorher stille Nebenwirkung des iteration-logger-Pfads).
- Doku nachgezogen: README, CLAUDE.md, CAPABILITIES, DEPENDENCIES (Lifecycle, Matrix,
  Prinzipien 4/5/6/8/9), references/skill-template + memory-structure, plugin.json-Description.

## [2026-09-08] Release v4.21.0 — Hook-Schicht ehrlich: Briefing erreicht das Modell, tote Prompt-Hooks entfernt

Befund aus der Gesamtanalyse (`~/AI/membrain/memgesamtanalyse-2026-09.md`, F1/F2/V8):

- **SessionStart-Briefing war fürs Modell unsichtbar.** `session-start.sh` gab
  `{"systemMessage": ...}` aus; das Transkript (Claude Code 2.1.263, Session 15c40732)
  führt das als `hook_system_message` — nur der User sah es, der Modellkontext nie.
  Nur `hookSpecificOutput.additionalContext` kommt an (`hook_additional_context`).
  Jetzt: additionalContext-Kontrakt, kein systemMessage mehr. Test:
  `tests/test-session-start-briefing.sh` (registriert in run-all.sh).
- **Zähler repariert:** `^## Iteration` zählte auf jedem realen Store 0 (Format auf Platte
  ist `## {date} — {type}: {title}`); `grep -c '"id"'` zählte Zeilen statt Treffer.
- **Next steps aus dem SSoT:** Top-3 offene/blockierte Tasks plus Gesamtzahl direkt aus
  `context/open-tasks.json` (blocked zuerst), nicht mehr per Regex aus session-summary.md.
  Fallback auf die Summary nur ohne Python.
- **Neu im Briefing:** Kopf des zentralen Handoffs (Projekt/Datum/Agent), Warnung bei
  Root-Drift von `open-tasks.json`, und der Hinweis auf den Slash-Pfad (unten).
  UTF-8 auf stdin UND stdout erzwungen (Windows-cp1252-Mojibake, err-008-Klasse).
- **Drei Prompt-Hooks entfernt** (UserPromptSubmit, PreCompact, SessionEnd). Laut Doku
  (hooks.md, 2026-09-08): „SessionEnd hooks cannot invoke skills or take further actions",
  „Hook output is not preserved after compaction"; ein UserPromptSubmit-Prompt-Hook ist ein
  eigener Modell-Call pro Prompt, dessen Output bei `ok` verworfen wird. Die versprochenen
  Wirkungen („invoke wrap-up", „survival summary", „Task-Guard") waren nie möglich. Ersatz:
  Task↔Summary-Abgleich lebt deterministisch in `apply_wrapup.py` (Step 5.5 rendert Open
  Items aus open-tasks.json); Recovery/Drift kommen mechanisch im SessionStart-Briefing,
  das nach `/compact` erneut feuert. Tests 2/67/67b/Drift in validate-plugin.sh ersetzt.
- **Modell-Frontmatter: Aufrufweg entscheidet (gemessen, 2.1.263, 4 Transkripte):**
  `/agentic-os:wrap-up` als Slash-Command → Calls auf `claude-sonnet-5` (2/2);
  `Skill(agentic-os:wrap-up)` über das Skill-Tool → Calls bleiben auf `claude-fable-5-1`
  (2/2); kein `/model`-Befehl in den Transkripten. Der No-Op-Befund D-009 gilt damit nur
  für den Skill-Tool-Pfad. Konsequenz: Klammer-Skills immer per Slash aufrufen; das
  Briefing sagt es, CLAUDE.md dokumentiert es.
- plugin.json-`description` auf einen Absatz gekürzt; README/CLAUDE.md/DEPENDENCIES/
  scripts-README auf zwei Hooks nachgezogen.

## [2026-09-08] Release v4.20.0 — Memory-Hub: Codex→Claude-Kante, MEMORY.md-Projektion, Review-Sweep

Spec: membrain/docs/2026-09-08-memory-hub-kreislauf-spec.md. learnings.json bleibt Hub;
neue additive Felder `source_agent` (claude|codex, Default claude) und `kind`
(learning|feedback, Default learning).

- **E1 `scripts/ingest_codex_memory.py`** — liest `~/.codex/memories/memory_summary.md`
  (User preferences → feedback, General Tips → learning), dedupe via `norm`/Provenance-Hash,
  neue Einträge als `bridge_status=candidate`, `source_agent=codex`. wrap-up Step 3e.
- **E3 `bridge_projection.py`** — Loop-Schutz: Einträge mit `source_agent=codex` werden nicht nach AGENTS.md zurückprojiziert.
- **E2 `scripts/memory_index_projection.py`** — approved Learnings + Feedback (inkl. Codex-Quelle) als managed Block in Claudes nativer MEMORY.md (Cap 40, handgeschriebene Zeilen byte-identisch).
- **Verfall `scripts/review_sweep.py`** — Bericht über fällige `review_after`, nicht indexierte alte Native-Memories und überfällige Bridge-Kandidaten; wrap-up Step 9. Nur Bericht, keine Löschung.
- **session-start.sh** — Guard: kein Auto-Init, wenn cwd innerhalb `.agent-memory` liegt (Ursache der 4 verschachtelten Stores, membrain memhygiene-2026-09). Controller-Befund: die tatsächlichen verschachtelten `.agent-memory/.agent-memory`-Stores kamen nicht von session-start.sh, sondern von `scripts/cost-trace.sh` (`mkdir -p "$MEM/metrics"`), wenn cwd bereits innerhalb `.agent-memory` lag — dieselbe Guard wurde daher zusätzlich dort eingebaut.
- **wrap-up SKILL** 4.2 → 4.3 (Steps 3e, 3d.3, 9); Projektionsaufrufe in 3d.3 jetzt mit `${CLAUDE_PLUGIN_ROOT}`.

## [2026-07-27] Release v4.18.0 — T-015: Delegations-Umbau des wrap-up

wrap-up ruft auf dem Routine-Pfad keine Skills mehr auf, deren Arbeit mechanisch
ist. Grundlage ist die Messung aus D-010/L34: ueber 7 Transkripte und ~1300
API-Calls, **normalisiert auf Gelegenheiten**, folgt auf einen Skill-Aufruf in 41%
der Faelle ein voller Prefix-Cache-Rewrite (9/22) — gegen 0,5% bei Bash (3/618)
und 0% bei Edit (0/233). Ein Rewrite bei 100k+ Kontext ist teuer, weil
`cache_creation` das 12,5-fache von `cache_read` kostet. Eine Skill-Injektion ist
damit eine Architektur-Entscheidung, kein neutraler Aufruf.

**Was verschoben wurde (nicht geloescht).** Ein Skill-Aufruf startet keinen
zweiten Prozess — er laedt Anleitungstext in denselben Kontext, der die Arbeit
ohnehin macht. Die drei Bodies zerfielen daher in zwei Haelften: die mechanische
wanderte in Code, die urteilende in ~10 Zeilen wrap-up-Body.

- `iterations` + `decisions` sind neue Plan-Sektionen von `scripts/apply_wrapup.py`
  (Step 1.5 / Step 4.5). Das Skript besitzt ID-Fortschreibung, die Recurrence-Regel
  (gleiche category UND >= 2 ueberlappende Tags), das Markdown-Format, die
  Working-Memory-Buchhaltung, den Append-only-Kontrakt und den Supersede-Flip.
- `scripts/extract_patterns.py` (neu) besitzt die Detektions-Heuristiken, die
  Confidence-Formel, den Jaccard-Dedup, die Legacy-Normalisierung und die
  `patterns.md`-Projektion. `--update` wendet alles Determinierte an und meldet
  unbenannte Cluster als `proposals`; `--apply` nimmt **nur Sprache** —
  evidence/occurrences/confidence stammen aus der Messung und sind nicht setzbar.
- `pattern-extractor` behaelt genau einen bedingten Aufruf: Steps 6.5/6.6
  (Skill-Generierung, Rueckfluss-Drafts) sind echte Urteilsarbeit.

**Ownership verschoben, nicht aufgeweicht.** `apply_wrapup.py` verweigerte diese
Dateien bisher pauschal (D-008). Jetzt sind sie ueber `APPLIER_OWNED` **nur** durch
ihren benannten Applier erreichbar — der generische Schreibpfad und die
Quarantaene-Route verweigern sie weiterhin, `patterns.*` und `soul.md` bleiben
komplett gesperrt.

**Nebenbefund: die Schemata stimmten nicht.** Die dokumentierten Templates
versprachen `E{n}`, `D{n}` und `## Iteration #{n}` — auf Platte stehen seit Monaten
`err-007`, `D-008` und `## {date} — {type}: {title}`. Jeder Lauf hatte das Format
neu interpretiert. Beide Skripte **erkennen** das dominante Format jetzt, statt es
anzunehmen (ein Ausreisser wie `G-pattern-005` unter `P0nn` kann die Sequenz nicht
kapern), und das Markdown-Format ist einmalig fixiert.

**DoD (bewusst geaendert).** T-015 forderte urspruenglich eine Halbierung der
Rewrite-Zahl gegen die Baseline (6). Der Umbau entfernt 3 Injektionen, was bei
p=0,41 ~1,2 Rewrites erwarten laesst — kleiner als das Rauschen zwischen zwei
Laeufen. Gemessen wird deshalb das **Skill-Invocation-Budget pro wrap-up-Lauf**:
deklarierte Invokes 5 -> 3 (pattern-extractor bedingt, obsidian-sync,
memory-maintenance bedingt), auf einem typischen Lauf 4 -> 1, weil nur
obsidian-sync unbedingt feuert. Erzwungen vom Test `wrap-up delegation budget`
in `validate-plugin.sh`.
Der ersetzte Vorgaenger-Test greppte `invoke ... <skill>` und lief nach dem Umbau
**false-green** auf `do NOT invoke <skill>`.

**Codex-Verifier-Runde (Verdikt: rejected, 14 Befunde) — alle behoben:**

- **Idempotenz:** der Header-Dedup lief NACH der Fehlerverarbeitung, ein
  wiederholter Plan zaehlte denselben Fehler jedes Mal erneut als Recurrence
  (reproduziert: occurrences 2 -> 3 -> 4). Dedup laeuft jetzt zuerst; eine
  uebersprungene Iteration fasst nichts mehr an.
- **Guard umgehbar:** `iterations/../iterations/errors.json` passierte den
  Ownership-Check als Rohstring und ueberschrieb die geschuetzte Datei. Beide
  Skripte kanonisieren Pfade jetzt vor der Pruefung und weisen Ausbrueche ab.
- **Marker-Reihenfolge:** der Konsolidierungs-Marker wurde VOR den Dirty-Flags
  geschrieben — ein IO-Fehler dabei hinterliess Exit 2 *mit* Marker. Jetzt
  Flags zuerst, Marker als letzter Schreibvorgang.
- **Korrupte `dirty-*.json`** wurde quarantaeniert, uebersprungen und der Marker
  trotzdem geschrieben: die einzige Spur unkonsolidierter Arbeit verschwand.
  Wird jetzt strikt behandelt und bricht den Lauf ab.
- **Plan-Validierung** deckt alle Pflichtfelder vorab ab, nicht nur `supersedes`.
- **Decisions:** Identitaet ist `(title, supersedes)` — Titel-Dedup allein
  verwarf eine legitime Ablesung, gar kein Dedup machte sie nicht-idempotent
  (zweites Problem erst vom Smoke-Lauf gegen eine Store-Kopie gefunden).
- **`match_existing()`** rankt jetzt (exakte Evidenz > Jaccard > Tags) statt
  Dateireihenfolge, meldet Mehrfachtreffer als `ambiguous_matches`; der
  Jaccard-Zweig war auf dem `--update`-Pfad toter Code und laeuft jetzt beim
  `--apply`, wo Wording existiert.
- **Merge-Rechnung:** occurrences/confidence werden ueber die vereinigte
  Evidenz neu berechnet — ein Merge konnte die Confidence vorher *senken*.
- **Legacy-Normalisierung** parkt widerspruechliche Altwerte unter
  `legacy_values` statt sie zu verwerfen; `--refresh` umgeht den Cold-Start-Guard;
  doppelte `cluster_key` in einem Plan werden abgewiesen; ID-Tie-Break bevorzugt
  die kanonische Familie.
- **Budget-Test** erkennt jetzt auch `call/delegate to/trigger/hands off to` —
  vorher haette eine so formulierte Delegation das Budget passiert
  (per Strip-Probe gegengeprueft).

**Ehrlichkeitskorrektur an der Doku:** `extract_patterns.py` implementiert die
*fehlerbasierte* Haelfte von Step 2. Datei-Hotspots, wiederholte erfolgreiche
Ansaetze und fragile Testbereiche brauchen strukturierte Iterationsdaten —
`iteration-log.md` ist Prosa. Der Skill sagt das jetzt, statt die Abdeckung zu
behaupten (T-019).

**Reihenfolge-Fix (Design):** Step 4 las `errors.json` von der Platte, waehrend
die geharvesteten Fehler noch im Schreibplan lagen — der Extractor haette nie die
Fehler der eigenen Session gesehen. Die `iterations`-Sektion wird deshalb frueh
angewendet (Step 1.5), der Rest in Step 8.5: zwei Batch-Calls statt einem.

**Tests.** `test-apply-wrapup.py` 55 -> 109, neu `test-extract-patterns.py` (64),
Eval `gate_linkage.py` nachgezogen. Volle Suite gruen. Verifikation zusaetzlich
per Smoke gegen eine Kopie des echten Stores (3 Laeufe, vollstaendig idempotent).

---

## [2026-07-21] Release v4.13.0 — T-41/T-42: Rueckfluss sichtbar, Autoritaets-Matrix messbar

Zwei Rosinen aus der membrain-Ernte `memperfectflowharvest.md`. Beide schliessen
keine Funktions-, sondern eine **Sichtbarkeitsluecke**: die Mechanik lief bereits,
nur konnte niemand pruefen, ob sie laeuft.

**T-41 — `memory-audit` Step 3.4 (rueckfluss-audit).** Die vier Rueckflussfelder
werden von wrap-up (`derived_from`, `review_after`) und pattern-extractor
(`implemented_by`, `validated_by`) geschrieben, aber von keinem Report geprueft.
Neuer Step 3.4 meldet: Learnings ohne `derived_from` (mit Datum des juengsten
Verstosses — alte Eintraege vor dem Provenienz-Kontrakt sind erwartbar, ein
frischer ist das Signal), ueberfaellige `review_after`, Patterns mit
`promotion_status: ready` ohne `implemented_by`, Patterns mit `implemented_by`
ohne `validated_by`. **Immer mit Record-IDs**, Nullwerte explizit ("0 — clean"),
weil ein leerer Block sonst wie "nicht geprueft" liest. Report bekommt einen
BACKFLOW-Block; `feedback-loop-gap` ist die passende Gap-Klasse. Live-Beleg fuer
den Wert (membrain-Store): 14/56 Learnings ohne `derived_from` waren unsichtbar.
Absicherung: `test-pattern-rueckfluss-contract.sh` Abschnitt 7 (jedes Feld muss in
Step 3.4 UND im Report stehen), mutationsgetestet. Korrektur gegenueber der
Ernte-Notiz: der reale `promotion_status`-Wertebereich ist `candidate | ready`
(obsidian-sync Step 6) — ein "promoted" gibt es nicht.

**T-42 — Retrieval-Golden-Set (`tests/eval/retrieval_golden.{json,py}`).** Die
Autoritaets-Matrix (welche Quelle FUEHRT bei welchem Fragetyp) war kanonische
Prosa ohne Pruefpfad; semantische Aehnlichkeit konnte die zustaendige Quelle
ueberstimmen, ohne dass etwas rot wird. 22 Faelle ueber 15 Fragetypen, je mit
erwarteter Leitquelle, erlaubten Ergaenzungsquellen, typischem Fehlgriff und
Begruendung — inklusive des kanonischen P1-Paars R11/R12 (Card waehlt aus, reale
Skill-Datei belegt — und die Umkehrung, sonst kollabiert die Regel zu "immer
Dateien lesen"). Schicht 1 validiert den Satz deterministisch und **verankert
jede `kind: store`-Quelle in `DEPENDENCIES.md`**, damit ein Store-Rename CI rot
faerbt statt den Satz still zu entwerten (Anker per Basename — ein reiner
Verzeichnis-Move greift bewusst nicht, das Layout gehoert `mem-schema.sh`).
`--selftest` beweist mit 11 Mutationen, dass jede Regel traegt. Schicht 2
(`--score answers.json`) bewertet einen aufgezeichneten Lauf und meldet Treffer
auf `typical_wrong_pick` getrennt als TRAP. Eingehaengt in `run-eval.sh`, damit in
`run-all.sh`.

Anmerkung: v4.11.x und v4.12.0 haben keine CHANGELOG-Eintraege (Bumps liefen in
fix-Commits mit) — hier bewusst nicht rueckwirkend rekonstruiert.

## [2026-07-17] Release v4.10.0 — T-25 Pivot: offene Tasks in AGENTS.md projizieren

Kern-Erkenntnis aus T-25 (Codex-eigene Session-Transcripts): interaktives Codex
(TUI/Desktop) injiziert SessionStart-Hook-`additionalContext` NICHT — der Marker
fehlt in jedem interaktiven Transcript, waehrend AGENTS.md nachweislich als
user-Message + world_state injiziert und genutzt wird (Codex zitierte L2/L19/L28).
Der Hook-Kanal bedient nur headless `codex exec`. Konsequenz: die dynamische
open-tasks-Info wandert vom Hook in die AGENTS.md-Projektion, den Kanal, den Codex
interaktiv wirklich liest. `bridge_projection.py` rendert jetzt einen zweiten
managed Abschnitt "## Bridge: Offene Tasks" (open/blocked, IDs+Titel, Cap 5) VOR
den Learnings, im selben idempotenten Block; Tasks sind fail-soft (fehlende/korrupte
open-tasks.json -> uebersprungen, nie exit 1; Learnings bleiben kanonisch/exit 1).
Trigger unveraendert: das bestehende wrap-up-Bridge-Gate. Der volatile
Cross-Project-Handoff bleibt bewusst Pointer (globale AGENTS.md), nicht projiziert.
Bridge-Testsuite +6 Faelle (Tasks-only, Tasks+Learnings-Reihenfolge, Cap, korrupt
fail-soft, Idempotenz, Widerruf). Der SessionStart-Hook (4.9.2-4.9.4-Fixes) bleibt
fuer den headless-Pfad aktiv und korrekt.

## [2026-07-17] Release v4.9.4 — T-25 Fix: Codex-Briefing-Hook haengt nicht mehr (stdin)

T-25-Retest (interaktive Codex-TUI in membrain) lieferte via Codex' eigenem
Session-Transcript (~/.codex/sessions/) die harte Evidenz: der SessionStart-Hook
FEUERT interaktiv, aber `SessionStart hook failed: timed out after 5s`. Root-Cause
war eine Regression aus 4.9.3: `PAYLOAD=$(cat)` wartet auf stdin-EOF; interaktives
Codex haelt stdin offen -> `cat` blockiert -> Hook wird nach 5s gekillt -> kein
Briefing (reproduziert: exit 124 gegen offene Pipe). Fix: (a) Normalpfad nutzt
`${CLAUDE_PROJECT_DIR:-$PWD}` (in TUI/`codex exec`/Desktop-im-Projekt ist $PWD =
Projekt) und liest stdin GAR NICHT -> schneller (~2,8s statt Timeout), kein
Hang-Risiko; (b) payload.cwd nur noch als Fallback, wenn dort kein Store liegt, und
dann NICHT-blockierend (`read -r -t 1` statt `cat`). Testsuite 28 Checks (+no-hang
statischer Guard gegen Reintroduktion von `$(cat` + timeout-begrenztes read).
Befund am Rande: Codex Desktop im "neue Aufgabe"-Modus laeuft in einem ephemeren
Pro-Prompt-cwd (Documents\Codex\<slug>) ohne Store — dort ist kein Briefing
moeglich; nur TUI/`codex exec` im Projekt werden bedient.

## [2026-07-17] Release v4.9.3 — T-24/T-25 Fix: Codex-Briefing findet den Store (payload.cwd)

T-25-Sichtpruefung (User, interaktive Codex-Session) falsifizierte die
Interaktiv-Annahme: Codex erhielt KEINEN Kontext (fiel auf globales Wissen
zurueck). Root-Cause: `codex-session-briefing.sh` ermittelte das Projekt via
`${CLAUDE_PROJECT_DIR:-$PWD}` — Codex setzt `CLAUDE_PROJECT_DIR` nicht, und
interaktiv startet der Hook nicht zwingend im Projektverzeichnis, also war
`$PWD` falsch, der Store wurde verfehlt und der Hook fiel in `emit_minimal`
(Ausgabe nur `{"continue": true}`, kein additionalContext). Fix: den vom
SessionStart-Payload getragenen `cwd` (S0-a) auswerten; Vorrang
`CLAUDE_PROJECT_DIR > payload.cwd > $PWD`, Windows-Backslashes normalisiert.
Testsuite 26 Checks (+payload-cwd, +precedence, +win-cwd Backslash-Realfall).
Erklaert, warum headless (dort ist `$PWD` = Projekt) funktionierte, interaktiv
nicht. NOTE: bestaetigt nur die Store-Aufloesung; ob interaktives Codex
additionalContext ueberhaupt ingestiert, bleibt der offene T-25-Retest.

## [2026-07-17] Release v4.9.2 — T-24 Fix: Codex-Briefing UTF-8 (Windows-Mojibake)

Pre-Flight zu T-25 (User-Sichtpruefung) deckte auf: `codex-session-briefing.sh`
lieferte auf Windows durchgaengig Mojibake — der JSON-Escaping-Schritt las stdin
per `sys.stdin.read()` mit cp1252 statt utf-8, wodurch alle Umlaute/Sonderzeichen
(ä/ö/ü/ß, Em-Dash, Pfeil) doppelt kodiert in `additionalContext` landeten
(genau die Windows-Subprocess-Falle aus der globalen CLAUDE.md). Fix: Bytes
explizit als utf-8 dekodieren (`sys.stdin.buffer.read().decode('utf-8','replace')`);
`print()` bleibt ASCII-safe, weil `json.dumps` per Default ensure_ascii ausgibt.
Testsuite auf 22 Checks erweitert (fixture-freier UTF-8-Integritaetstest gegen
den statischen Em-Dash-Header). Betrifft nur den Codex-Briefing-Pfad;
Claude-Verhalten unveraendert.

## [2026-07-16] Release v4.9.1 — T-24 Hotfix: Codex-Briefing-Ausgabeschema

Rollout-Verifikation zeigte: Codex ingestiert bei SessionStart-Hooks NUR
`hookSpecificOutput.additionalContext` (oder rohen stdout) — `systemMessage`
wird ignoriert. codex-session-briefing.sh auf additionalContext umgestellt
(Claude-kompatibel), Testsuite auf 21 Checks erweitert.

S0-e-Korrektur aus dem 4.9.0-Deploy: der Trust-Hash wird ueber die
UNAUFGELOESTE Hook-Definition gebildet — Plugin-Updates brechen den Trust nur,
wenn sich hooks.json selbst aendert. codex-hook-trust.py bleibt trotzdem
idempotenter Deploy-Check ("Nichts zu tun" kostet nichts).

---

## [2026-07-16] Release v4.9.0 — T-24 Codex-Session-Lifecycle

Interaktive (und headless) Codex-Sessions bekommen Bootstrap-Briefing +
Dirty-Tracking ueber dieselben Plugin-Hooks wie Claude. Design + S0-Findings:
membrain/memcodexlifecycle.md.

- **scripts/codex-session-briefing.sh (neu):** schmales Codex-Briefing
  (zentraler Handoff, open-tasks, Atlas-Hinweis); KEIN Auto-Init, exit immer 0,
  stderr leer; Escape-Hatch `AGENTIC_OS_CODEX_HEADLESS=1`.
- **session-start.sh:** Routing-Zweig — liegt das Skript unter `/.codex/`
  (Codex-Plugin-Cache), wird nur das Codex-Briefing gefahren; Claude-Pfad
  unveraendert (Testsuite).
- **posttooluse-dirty-tracker.py:** `agent`-Feld (codex/claude via Skriptpfad);
  `apply_patch` getrackt — Pfade aus dem Patch-Text geparst (Codex liefert kein
  file_path); hooks.json-Matcher entsprechend erweitert.
- **session-bootstrap SKILL.md:** RECOVERY-Zeile traegt Codex-Praefix bei
  `agent: "codex"`.
- **scripts/codex-hook-trust.py (neu, Deploy-Werkzeug):** trusted + enabled
  die 2 agentic-os-Hooks in Codex via app-server (`hooks/list` +
  `config/batchWrite`). NACH JEDEM PLUGIN-UPDATE AUSFUEHREN — der versionierte
  Cache-Pfad im Hook-Command bricht den Trust bei jedem Update (S0-e).
- Tests: test-codex-session-briefing.sh (20 Checks, in run-all.sh verdrahtet),
  dirty-tracker-Suite auf 20 Checks erweitert.

---

## [2026-07-15] Release v4.6.1 — Verifier-Findings an der Rueckfluss-Bruecke

Codex-Verifier-Review von 3fa7751: FAIL, 5 Major + 1 Minor — alle eingearbeitet
(P2 bestaetigt sich 6/6; erster Lauf des rueckfluss-delta-gates auf sich selbst).

- **Major 1 (Writer-Widerspruch):** pattern-extractor-Kanon von "only writer"
  auf "sole creator + schema owner" praezisiert; autorisierte Field-GAIN-Writer
  explizit benannt (obsidian-sync: promotion_status/promotion_scope; Haupt-
  Session: implemented_by/validated_by + Daten per Step 6.6). DEPENDENCIES-
  Matrix beide Zeilen nachgezogen.
- **Major 2 (Store-Ownership):** Step 6.6 schreibt Delta-Entwuerfe nur noch
  nach open-tasks.json (Authority-Trias: Tasks darf jeder Agent schreiben);
  Architektur-Entscheide routen ueber context-keeper, decisions.json wird nie
  direkt geschrieben.
- **Major 3 (Zeitregel unpruefbar):** implemented_at/validated_at (ISO, null-
  Default) neben den Ref-Listen kanonisiert; Vergleichsregel: validated_at
  darf implemented_at nicht vorausgehen + Evidenz aus anderer Session.
- **Major 4 (Idempotenz):** Step 6.6 prueft delta_task_id VOR jedem Draft und
  markiert Patterns mit delta_task_id + delta_drafted_at (analog Step 6.5
  generated_skill); vager Trigger ("clearly implies") gestrichen — nur noch
  explizit benannte Komponenten, sonst Unmatched.
- **Major 5 (Taxonomie erreichte Report nicht):** memory-audit Step-4-Template
  um FINDINGS-Block mit GAP-CLASS-Spalte ergaenzt.
- **Minor 1 (Test zu lasch):** Contract-Test section-scoped (awk-Extraktion je
  Step), Kopplungs-Checks (Scope-Bedingungen beidseitig, Idempotenz-Marker,
  Ownership-Routing, GAP CLASS im Report), Template-Bindung der neuen Felder.

## [2026-07-15] Release v4.6.0 — Rueckfluss-Bruecke Pattern→Verhaltensaenderung (membrain T-15/T-17)

Loop-8-Ernte (membrain memloop8harvest.md, Rosinen 1+3+4): schliesst die letzte
grosse Luecke des Gedaechtnis-Kreislaufs — vom bestaetigten Pattern zur
validierten Aenderung an BESTEHENDEN Komponenten.

- **pattern-extractor (3.1):** kanonisches Schema um `implemented_by` +
  `validated_by` erweitert (ehrliche Leerlisten, Legacy-Eintraege ohne Felder
  bleiben gueltig — gleicher Kontrakt wie derived_from/review_after in v4.4.0).
  Neuer Step 6.6 (rueckfluss-delta-gate): Patterns mit conf>=0.7, deren
  recommendation eine bestehende Komponente betrifft, erzeugen einen
  4-Zeilen-Delta-Entwurf (Affected component / Observed problem / Proposed
  change / Acceptance check) als Task/Decision — NIE eine Auto-Aenderung.
  implemented_by erst nach gelandetem Change; validated_by nur aus Evidenz,
  die NACH implemented_by datiert (die implementierende Session validiert
  sich nie selbst). Herkunftskette geschlossen: iteration → learning
  (derived_from) → pattern (evidence) → change (implemented_by) → effect
  (validated_by).
- **obsidian-sync (1.4), Scope-Gate:** promotion_status "ready" traegt jetzt
  `promotion_scope` — "global" nur bei source_projects >= 2, sonst "project"
  (Haeufigkeit allein beweist keine Uebertragbarkeit); Wiki-Promotion muss
  den Scope respektieren (projektgebundene Notiz statt Konzeptseite).
- **memory-audit (Command), Luecken-Taxonomie:** Step 3.5 klassifiziert jeden
  Befund in 7 Klassen (knowledge/capture/index/retrieval/link/usage/
  feedback-loop-gap) + Diagnose-Regel "zero-hit nach spaetem Filter beweist
  keine Wissensluecke" (L23-Fehlerklasse).
- **Test:** tests/test-pattern-rueckfluss-contract.sh (TDD, RED verifiziert),
  in run-all.sh registriert.

## [2026-07-15] Release v4.5.1 — Verifier-Findings am Decision-Promotion-Release

Codex-Verifier-Review von 9a3dbc3: FAIL, 2 Major + 2 Minor — alle eingearbeitet
(P2 bestaetigt sich 5/5).

- **context-keeper (3.2), Major 1:** zwei Regel-Widersprueche aufgeloest, die den
  Marker-Writeback regelkonform verhinderbar machten — decisions.json-Modus ist
  jetzt "Append + field-extend" (Records duerfen Felder nur GEWINNEN:
  status/wiki_ref/promoted_at), und die "nur context/"-Verbotsregel nennt den
  Step-3.5-Wiki-Writeback als dokumentierte Ausnahme.
- **obsidian-sync (1.3), Major 2:** Idempotenz-Fehlerfenster geschlossen —
  Duplicate guard vor jedem Append (existiert schon ein `### {id}:`-Block, wird
  nicht erneut angehaengt, sondern nur der fehlende Marker nachgetragen;
  self-healing fuer den Fall Wiki-Write ok / Marker-Write fail).
- **Contract-Test, Minor 3+4:** Step-4.5-Checks auf die Sektion gescoped (awk),
  promoted_at + "must NOT set the marker" + successful-Write-Bindung auch fuer
  context-keeper geprueft, neue Tokens (Duplicate guard, self-healing,
  status active, entity-creation exception), Stale-Ref-Negativ-Check
  whitespace-normalisiert (tr) gegen Zeilenumbruch-Maskierung.

## [2026-07-15] Release v4.5.0 — Decision-Promotion (decisions.json → Wiki-Projektion)

membrain Schnitt 5 (T-3): `context/decisions.json` bleibt der fuehrende
Entscheidungsspeicher; das Wiki erhaelt erstmals eine mechanisch idempotente
Batch-Projektion.

- **obsidian-sync (1.2), neuer Step 4.5 Decision Promotion:** promotet
  architekturrelevante Decisions (`architecture-decision`/`stack-change`,
  status active, ohne `wiki_ref`) als Kompakt-Bloecke in die Sektion
  `## Architecture Decisions` des Projekt-Entities; legt bei Bedarf ein
  minimales Entity an (einzige Entity-Erzeugungs-Ausnahme, wird im Report
  ausgewiesen). Idempotenz via Write-back-Marker `wiki_ref` + `promoted_at`
  im decisions.json-Record (reine Feld-Erweiterung). Supersede-Pflege:
  Status-Zeile im Wiki wird markiert, nie geloescht. Stalen Verweis
  "context-keeper Step 4.5" in Step 4 korrigiert (real: Step 3.5).
- **context-keeper (3.1), Step 3.5:** setzt beim Live-Writeback denselben
  Marker, damit Batch- und Live-Pfad sich nicht doppeln; fehlgeschlagener
  Wiki-Write setzt nie einen Marker.
- **Tests:** neuer Contract-Test `test-obsidian-sync-decision-promotion.sh`
  (beide Writer, Marker-Felder, Typ-Filter, Projektion-Richtung, Stale-Ref-Guard);
  in run-all.sh registriert.

## [2026-07-15] Release v4.4.1 — Recovery-Falsch-Positiv nach Wrap-up-Tail-Writes behoben

Organischer T-1-Befund (membrain): Nach einem sauberen wrap-up schrieben Session-Ende-
Writes AUSSERHALB von `.agent-memory/` (native Claude-Memory, Handoff-Dateien) das
Dirty-File erneut — der Hook clobberte dabei `consolidated_at` auf `null`, und der
naechste Bootstrap meldete die laengst konsolidierte Session als RECOVERY-Kandidat.

- **Hook (`posttooluse-dirty-tracker.py`):** Re-Dirty bewahrt die Konsolidierungs-
  Tatsache — `consolidated_at/by` wandern nach `last_consolidated_at/by`, neuer
  Zaehler `writes_since_consolidation`. 3 neue Tests (J/K/L, jetzt 15).
- **session-bootstrap (recovery-detect, neue Regel 4b):** Dirty-File mit
  `last_consolidated_at`, `writes_since_consolidation <= 5` und session_id im
  Marker → Downgrade auf Ein-Zeilen-Notiz statt RECOVERY-Block. >5 Writes seit
  Konsolidierung = echte Arbeit nach wrap-up → weiterhin voller Block.
- **session-start.sh:** mechanischer Check ueberspringt Dirty-Files mit
  `writes_since_consolidation <= 5` (sed-Extraktion, Feld existiert nur nach
  Konsolidierung).
- **wrap-up Step 9.5:** Self-Healing-Regel dokumentiert die bewahrte Historie.

**T-9-Rest — Pre-Run Commit (backup light):** memory-maintenance (1.2) und
obsidian-sync (1.1) haben einen neuen Step 0: Ist `.agent-memory/` git-versioniert,
wird der Store VOR jedem mutierenden Lauf chirurgisch committet
(`git add .agent-memory`, nie `-A`) — Ein-Kommando-Rollback via
`git checkout {hash} -- .agent-memory`. Fail-open: fehlender Snapshot blockt nie.

**Codex-Verifier-Fixes (Review nach Erst-Commit, 2 Major + 2 Minor):**

- Regel 4b verschaerft: Downgrade zusaetzlich nur bei `updated` <= 15 min nach
  `last_consolidated_at` (echte Nacharbeit mit wenigen Writes + Crash bleibt
  voller RECOVERY-Block); Downgrade-Notiz muss Zaehler + Tail-Dateien nennen.
- session-start.sh: Skip verlangt jetzt auch `last_consolidated_at`-Praesenz —
  ein einsamer Zaehler in korruptem State verschluckt keine Recovery mehr.
- Hook: `_safe_count()` fuer writes_since_consolidation UND write_count — ein
  korrupter Zaehlerwert ("kaputt", Liste) legte das Tracking sonst dauerhaft
  still (int() warf, Fail-soft-Catch schluckte, jeder Folge-Aufruf scheiterte
  erneut; gleiche Fehlerklasse wie E4/P3). Test M (jetzt 16).

---

## [2026-07-14] Release v4.3.0 — Crash-sichere Konsolidierung: Dirty-Tracker, Marker, Recovery

Erster Schnitt aus der membrain-Gedaechtnis-Spezifikation (Realitaets-Abgleich
`membrain/memrealitycheck.md`): Der Uebergang Session → Abschluss → naechster Start
haengt nicht mehr allein an Disziplin bzw. Best-Effort-Prompt-Hooks.

**Neu — PostToolUse Dirty-State-Tracker (Hook 7, `posttooluse-dirty-tracker.py`):**

- Schreibt nach jedem erfolgreichen Write/Edit/MultiEdit/NotebookEdit ausserhalb von
  `.agent-memory/` mechanisch `working/dirty-<session_id>.json` (`dirty: true`,
  `touched_files` max 200, `write_count`, Timestamps). Kein LLM, rein mechanisch.
- Fail-soft-Kontrakt: jeder Fehler → stiller No-op, immer Exit 0; atomare Writes
  (tmp + `os.replace`); Skips: `.agent-memory/`-Pfade, Claude-Scratchpad
  (`AppData/Local/Temp/claude/`), `.git/`. Session-Dateien pro session_id →
  parallele Sessions kollidieren nicht.
- 12 Tests in `tests/test-posttooluse-dirty-tracker.py` (in run-all.sh eingehaengt):
  create, dedup, Skips absolut/relativ/case-insensitiv, relativer Work-Pfad, no-store,
  korrupte Datei, garbage stdin, fremdes Tool, Re-Dirty-Self-Healing, Scratchpad-Skip.

**Codex-Verifier-Fixes (Review nach Erst-Commit):** Skip-Marker greifen jetzt auch bei
relativen Pfaden + case-insensitiv (Windows); session-start.sh nutzt while-read statt
unquoted for-loop (Projektpfade mit Leerzeichen); README/CLAUDE.md auf 7 Hooks/v4.3.0
aktualisiert (Design-Prinzip ehrlich angepasst: einziger Per-Edit-Hook ist der
mechanische Dirty-Tracker).

**wrap-up 4.0 → 4.1 — Konsolidierungsmarker (`consolidation-marker`):**

- Step 1 liest `working/dirty-*.json` als harte Evidenz; Step 1.5 harvestet auch
  fremde/verwaiste Dirty-Sessions (`recovered from session {id}`), erfindet nichts.
- Neuer Step 9.5: schreibt `.agent-memory/consolidation-marker.json`
  (last_wrapup, consolidated_sessions, Zaehler), setzt konsumierte Dirty-Files auf
  `dirty: false` + `consolidated_at/by`. Loescht nie (Archivierung ist
  memory-maintenance). Bei unvollstaendigem wrap-up: kein Marker, kein Reset —
  ehrlicher Dirty-State ist die Recovery-Grundlage. Self-Healing-Regel: konsolidierte
  Parallel-Session re-dirtied sich beim naechsten Write selbst.

**session-bootstrap 3.0 → 3.1 — Recovery Detection (`recovery-detect`, read-only):**

- Dirty-Files mit `dirty: true` und `updated` aelter als 30 Minuten → RECOVERY-Block
  im Briefing (Session-ID, Writes, Beispieldateien, wrap-up-Empfehlung). Juengere
  Dateien = vermutlich laufende Parallel-Session, nie flaggen. Marker-Cross-Check
  gegen False Positives. Bootstrap bleibt strikt read-only.

**session-start.sh v3 → v4:** mechanischer Grep-Check derselben Bedingung direkt im
SessionStart-Hook — die RECOVERY-Zeile erscheint auch, wenn niemand session-bootstrap
aufruft. Live getestet (alte Dirty-Datei erkannt, frische ignoriert).

**memory-maintenance:** archiviert nur konsolidierte Dirty-Files (`dirty: false`,
aelter 7 Tage); `dirty: true` ist Recovery-Evidenz und wird NIE geloescht.

Suite: 49 PreToolUse-Tests + wrap-up-Memory-Contract weiterhin gruen.

---

## [2026-07-06] Release v4.0.0 — Konsolidierung: 9 Skills, Identity-Growth-Fixes, Token-Diaet, Threshold-SSoT

**BREAKING — Komponenten entfernt:**

- **5 Skills geloescht:** `retrospective` (Trend-Report ohne Konsumenten), `research-pipeline`
  (User-Level-Skills decken das besser), `wiki-query` (Wiki-MCP/direktes Read reicht),
  `quality-gate` (Review/TDD wandert zu User-Level-Skills + Test-Suite),
  `skill-generator` (in `pattern-extractor` Step 6.5 gefaltet — der alleinige
  patterns.json-Writer generiert jetzt selbst die Skills seiner Kandidaten). 14 → 9 Skills.
- **1 Agent geloescht:** `quality-gate`. 4 → 3 Agents (context-detective, improvement-agent, research-agent).
- **5 Wrapper-Commands geloescht:** `/log`, `/patterns`, `/research`, `/sync`, `/run-loop` —
  duenne Wrapper um direkt invocierbare Skills (Schatten-Risiko L17). 10 → 5 Commands
  (init, status, rollback, auto-commit, memory-audit).

**Identity-Growth-Fixes (Pipeline verhungerte monatelang still):**

- wrap-up Step 6.5: **Pflicht-Statuszeile** `(identity-visible)` — Identity-Growth skippt nie
  mehr still; jede wrap-up-Ausgabe enthaelt genau eine Identity-Zeile.
- Step 6.3 **Queue-Re-Review** `(queue-re-review)`: JEDER Kandidat in user-candidates.json wird
  reviewt, nicht nur die dieser Session (enqueue-only liess Promotions wochenlang liegen).
- Step 6.1 **Harvest-Checkliste** `(identity-harvest)`: konkreter 5-Punkte-Scan (Korrekturen,
  explizite Regeln, Workflow-Gewohnheiten, bestaetigte Ansaetze, Kommunikations-Anforderungen)
  statt vagem "scan the session".
- Step 6.4 **Eskalationspfad** `(escalation-path)`: promotete user.md-Eintraege, die 2+ Sessions
  re-bestaetigt wurden oder Agent-Verhalten beschreiben, eskalieren nach soul-candidates.md.
- SessionStart-Hook injiziert jetzt **identity/user.md** in den Session-Kontext.

**Token-Diaet (Descriptions/Prompts landen permanent in jedem System-Prompt):**

- Hook-Prompts gestrafft; Skill-/Agent-Descriptions auf ~50-60 Woerter gekuerzt
  (`<example>`-Bloecke raus, Trigger auf die 5-6 wichtigsten reduziert, Englisch erhalten).
- session-bootstrap: Read-Deckelung (Learnings via RAG/`scripts/learnings_top.py` statt
  Full-Read, errors.json nur Tail, Entity-Seiten max 80 Zeilen).

**Neue SSoT-Skripte:**

- `scripts/memory-thresholds.sh` — EINZIGE Definition aller Skalierungs-Schwellen
  (exit 10 bei Ueberschreitung). Konsumiert von session-bootstrap Step 3, wrap-up Step 9,
  memory-maintenance Step 3. Skill-Bodies nennen keine Zahlen mehr (iteration-loggers
  widerspruechliche 500/200er-Rotation entfernt).
- `scripts/learnings_top.py` — deterministisches Salience-Ranking
  (`importance*0.4 + recency*0.3 + tag_overlap*0.3`) fuer den Bootstrap-Fallback.
- `skills/wrap-up/references/handoff-template.md` — SSoT fuer den Cross-Project-Handoff
  (Prepend-Algorithmus, Dedup, Hard-Cap, Templates), von wrap-up Step 7.6 gelesen.
- memory-maintenance Step 3b: raeumt `working/`-Leichen auf (*.py/*.tmp/*.bak aelter 7 Tage;
  current-session.json + user-candidates.json ausgenommen) — bisher fuehlte sich kein Skill
  zustaendig.

Doku nachgezogen: plugin.json (4.0.0, 9 Skills), CLAUDE.md, DEPENDENCIES.md (v4-Datenfluss +
Removed-Begruendungen), PROJECT/CAPABILITIES/ARCHITECTURE.

## [2026-06-27] Release v3.9.0 — Wiki-Session-Summary-Auto-Sync gehaertet

Die Auto-Wiki-Session-Zusammenfassung (SessionEnd-Hook → wrap-up Step 7.5 → obsidian-sync)
existierte vollstaendig, feuerte aber unzuverlaessig: bei normal beendeten Sessions verfehlte
das Gate einzelne reale Iterationen, und ein nicht erfuelltes Gate fuehrte zu einem **stillen
Skip ohne jede Ausgabe** — wodurch sich das Feature "kaputt" anfuehlte (agentic-os-plugin
selbst hatte seit 2026-06-12 keine Wiki-Note mehr, obwohl mehrere Releases dazwischenlagen).
Drei Haertungs-Hebel, alle innerhalb der bestehenden Kette, je strip→FAIL-verifiziert (L11):

- **(wiki-sync-visible):** wrap-up Step 7.5 und obsidian-sync skippen nie mehr still — in
  jedem Fall eine sichtbare Status-Zeile (`Note geschrieben → …` / `übersprungen — {Grund}` /
  `fehlgeschlagen — …`). Der stille Skip war die Hauptursache des "passiert nichts"-Eindrucks.
- **(wiki-sync-gate):** Substanzialitaets-Gate gelockert von `>= session_note_threshold (2)`
  auf "ANY: >= 1 Iteration heute ODER heutige Commits ODER importance≥4-Learning ODER neue
  Decision". Eine einzelne echte Iteration / ein Commit rechtfertigt bereits eine Note;
  in wrap-up UND obsidian-sync identisch verankert.
- **(sessionend-wiki-verify):** Der SessionEnd-Hook ist jetzt Backstop — bei sync-enabled +
  substanzieller Session prueft er, ob eine heutige `wiki/queries/{date}-session-{project}*`-Note
  existiert, und ruft sonst obsidian-sync nach. Bleibt reine Delegation (keine dupl. Schreiblogik).

**Bekannte Grenze (bewusst):** Eine plugin-interne Haertung greift NICHT bei hart
abgebrochenen Sessions (Crash) oder headless-Laeufen mit `disableAllHooks` (autonome
Bridge-Runs) — dort feuert kein Hook. Das deckte ein optionaler deterministischer
command-Hook mit git-Fallback-Stub ab (nicht umgesetzt, bewusst verworfen).

Tests: +5 Marker-Tests (4 in validate-skills.sh, 1 in validate-plugin.sh), alle Suiten gruen.

## [2026-06-24] Release v3.8.0 — Eval-driven self-improve (lever 6) + retrospective skill (14.)

Zwei Mechanismen aus der v1.0-"self-improving-agent"-Urgeneration ins aktuelle Plugin
ueberfuehrt (die anderen fuenf Urvaeter-Skills waren bereits — oft moderner — aufgegangen):

- **self-improve lever 6 (Eval-Driven Acceptance Gate):** Phase 0.4 legt pro Ziel-Skill ein
  binaeres Eval-Set an (`improvements/evals/<skill>.eval.json`); Phase 4.2b scort die Mutation
  vor/nach gegen dieses Set und rollbackt bei `EVAL-REGRESSION` (gesunkener Eval-Score) —
  unabhaengig davon, ob die Test-Suite gruen ist. Haertet die bisher weiche, subjektive
  Phase-4.2-Quality-Pruefung (lever 5 schuetzt die Suite, lever 6 den Skill-Kontrakt).
  Verworfene Mutationen landen als Research Asset in `improvements/evals/failed/`.
- **retrospective (14. Skill, quality-Layer):** Multi-Session-Trend-Metriken (Effizienz,
  Qualitaet, Lernen, Wachstum), Blind-Spot-Analyse und Health-Grade, read-only ueber den
  Store, schreibt nur `retrospectives/`. In die bootstrap+wrap-up-Klammer eingehaengt
  (wrap-up Step 10, periodisch: Metriken >7d alt ODER 5+ neue Iterationen) — sonst toter
  Code mit gruener Suite (L19).

Beide TDD-abgesichert (RED→GREEN, Marker `(lever 6)` / `(periodic-retrospective)`,
bidirektional verifiziert, L11). Skill-Count 13→14 ueber alle Manifeste/Doku gezogen
(plugin.json, marketplace.json, README, CLAUDE.md, ARCHITECTURE, CAPABILITIES,
skill-template, DEPENDENCIES). Versions-Bump `3.7.0` → `3.8.0`.

## [2026-06-21] Release v3.7.0 — Skill-Datenfluss-Fixes + Versions-Bump

Versions-Bump `3.6.0` → `3.7.0`. Buendelt die seit 3.6.0 angesammelte Feature-Arbeit
(PreToolUse Shell-Circuit-Breaker-Hook, die `verified_scanner`/`generate_watermark`/
`refresh_verify_status`-Tool-Pipeline, quality-gate-Tool-Signal, wrap-up Long-Term-Memory-
Routine) zu einem Release und ergaenzt zwei funktionale Skill-Fixes aus Self-Improve-
Iteration #81:

- **skill-generator** liest jetzt die kanonischen Pattern-Felder `evidence`/`recommendation`
  statt der Legacy-Namen `error_ids`/`recommended_action`/`avoid`, die pattern-extractor
  (alleiniger Writer) wegnormalisiert — repariert die Pattern→Skill-Generierungs-Pipeline.
- **obsidian-sync** Rolling-Synthesis gated jetzt auf `importance >= 4` (learnings.json-
  Schema, wie wrap-ups eigener Trigger) statt auf das nie geschriebene Feld `salience`.

Beide mit RED→GREEN-Tests in `validate-skills.sh` abgesichert.

## [2026-06-13] PreToolUse Shell-Circuit-Breaker

Neuer command-basierter `PreToolUse`-Hook fuer `Bash`: `scripts/pretooluse-shell-circuit-breaker.sh`
liest das Claude-Code-Hook-Payload von stdin, extrahiert den Shell-Befehl und blockiert
bekannte Hochrisiko-Aktionen deterministisch mit Exit-Code `2`. Abgedeckt sind unter
anderem rekursives Forced-Delete, `git reset --hard`, `git clean -fd*`, Remote-Script-Pipes,
PowerShell-Download-Cradles, Disk-/Shutdown-Kommandos sowie rekursive Rechte-/Owner-Aenderungen.

`hooks/hooks.json`, README, Scripts-Doku und `docs/CAPABILITIES.md` dokumentieren die neue
sechste Hook-Flaeche. Neuer Funktionstest `tests/test-pretooluse-shell-circuit-breaker.sh`
prueft Allow-/Block-Faelle inklusive Exit-Code `2` und ist in `tests/run-all.sh` eingebunden.

## [2026-06-13] Refresh Verify Status Wrapper

Neues Python-Artefakt `tools/refresh_verify_status.py` mit `main`: ruft den
Verified-Scanner und den README-Watermark-Generator nacheinander auf. Der
Standardaufruf `python tools/refresh_verify_status.py` scannt `docs/`, nimmt das
aelteste `verified: YYYY-MM-DD` als Watermark-Datum und aktualisiert `README.md`.

`--dry-run` erzeugt eine Diff-Preview ohne Schreibzugriff. Die Exit-Codes sind
dokumentiert: `0` bei Erfolg, `1` bei fatalen Eingabefehlern und `2` bei
recoverable Skip-Faellen wie fehlendem `docs/`, fehlenden Markdown-Dokumenten
oder keinen gueltigen `verified:`-Zeilen. CI-Integration bleibt Folge-Sprint.

Tests: neuer Integrationstest in `tests/test_refresh_verify_status.py` mit
Temp-Repo-Mock fuer README-Update, Dry-Run und recoverable Skip-Faelle.

## [2026-06-13] README-Wasserscheide-Anzeige

Neues Python-Artefakt `tools/generate_watermark.py` mit
`inject_verify_watermark(readme_path, min_date)`: schreibt die README-Konvention
`<!-- Doku verifiziert bis: YYYY-MM-DD -->` als einzelne Watermark-Zeile direkt nach
dem ersten H1-Heading oder, falls kein H1 existiert, am Dateianfang. Bestehende
Watermarks werden ersetzt und Duplikate auf eine kanonische Zeile reduziert.

Tests: neue Python-Unit-Tests in `tests/test_generate_watermark.py` fuer
Idempotenz, Datums-Updates, Duplikat-Bereinigung und README-Dateien ohne H1.

## [2026-06-13] Verified-Frontmatter-Scanner

Neues Python-Artefakt `tools/verified_scanner.py` mit
`find_min_verified_date(docs_root)`: traversiert Markdown-Dokumentation rekursiv,
extrahiert robuste `verified: YYYY-MM-DD`-Varianten, validiert ISO-Daten und gibt
`{"min_date": "...", "entries": [...]}` zurueck. Die Doku-Wurzel kann direkt uebergeben
oder per `VERIFIED_SCANNER_DOCS_ROOT` gesetzt werden; leere Verzeichnisse, fehlende
Treffer, malformed Daten und unlesbare Dateien erzeugen keine Exception.

Tests: neue Python-Unit-Tests in `tests/test_verified_scanner.py`, eingebunden in
`tests/run-all.sh`.

## [2026-06-12] Session-Bracket-Coverage: wrap-up Session-Harvest + Decision-Scan (v3.6.0)

Der minimal unterstuetzte Workflow ist die Zwei-Aufruf-Klammer (bootstrap am Anfang, wrap-up
am Ende, dazwischen nichts). Befund: die Arbeitsphasen-Kette iteration-logger →
pattern-extractor → skill-generator hing komplett an manuellen `/log`-Aufrufen — wer nur die
Klammer nutzt, fuetterte die Pattern-Pipeline NIE (Live-Beweis: 5 Iterationen, 3 Errors,
Quality-Score null nach Monaten). Zwei neue wrap-up-Schritte schliessen das:

- **Step 1.5 Session-Harvest `(session-harvest)`:** hat iteration-log.md keine heutigen
  Eintraege, rekonstruiert wrap-up die Iterationen der Session (Konversation + git log) und
  delegiert pro Iteration an iteration-logger (1-5 distinct iterations, Counting-Rule).
  Schreibrechte unveraendert: iteration-logger bleibt einziger Writer von iteration-log.md/
  errors.json. Danach Re-Gather, damit Step 4 (pattern-extractor ab 3+) echte Daten sieht.
- **Step 4.5 Decision-Scan `(decision-scan)`:** Architektur-/Stack-/Policy-Entscheidungen
  der Session werden erkannt und an context-keeper delegiert (decisions.json blieb sonst
  leer, weil niemand "record decision" sagt). Trust boundary: conversation+repo only.
- **DEPENDENCIES.md:** Execution-Order + Matrix + Prinzip 4 nachgezogen; neue Sektion
  "Session-Bracket Coverage" dokumentiert, was die Klammer abdeckt und was bewusst
  on-demand bleibt (quality-gate voll, sync-context, self-improve, research-pipeline,
  wiki-query, skill-generator-Erzeugung).
- **Guard-Tests (TDD, erst rot 4×):** validate-plugin.sh bindet beide Marker-Bloecke an die
  Delegation (iteration-logger/context-keeper), die Write-Ownership-Klausel und die
  Graph-Doku (181/185 rot → 185/185 gruen).
- **Bugfix sharepoint-pull-check.ps1:** Handoff-Dateien ohne `target_agent`-Frontmatter
  (z.B. INDEX.md) warfen "Index auf NULL-Array" (live im Bootstrap 2026-06-12). Fix:
  Get-FmField-Guard statt Direktzugriff auf .Matches.Groups; gegen echten Sharepoint
  verifiziert; in den 3.5.1-Cache gespiegelt (byte-diff ok), regulaeres Deploy mit 3.6.0.

Tests gruen: 185 validate-plugin (+4 Bracket-Guards auf Basis 181) +
165 validate-skills + 19 global-schema.

## [2026-06-12] Fix: Command/Skill-Namensschatten entfernt (v3.5.1)

Ein Command mit demselben Namen wie ein Skill beschattet den Skill im Skill-Tool: der Aufruf
`agentic-os:wrap-up` lieferte den COMMAND-Wrapper zurueck (der wiederum "invoke the skill" sagt)
statt des Skill-Bodys — Endlos-Indirektion (L17, live beobachtet 2026-06-12, zwei identische
Versuche). Betroffen waren genau die zwei Wrapper, deren Name mit einem Skill kollidierte:
`commands/wrap-up.md` und `commands/quality-gate.md`.

- **Fix:** beide Wrapper-Commands GELOESCHT (nicht umbenannt). Skills sind direkt
  slash-invocierbar (ground-truth: `/agentic-os:session-bootstrap` laeuft ohne Command-Wrapper)
  — `/agentic-os:wrap-up` und `/agentic-os:quality-gate` funktionieren weiter und treffen jetzt
  direkt den Skill. Umbenennen haette den Schatten nur verschoben.
- **Guard-Test (TDD, erst rot):** validate-plugin.sh prueft, dass KEIN `commands/<name>.md` ein
  `skills/<name>/`-Verzeichnis spiegelt; fing vor der Loeschung beide Kollisionen.
- Doku nachgezogen: CLAUDE.md (10 Commands + Schatten-Verbot), PROJECT.md, CAPABILITIES bleibt
  unveraendert (listete Commands nie), architecture-map.html Sektion 2 (5 Wrapper / 5 Inline /
  8 Skills ohne Command).
- 12 → 10 Slash-Commands. hooks.json (SessionEnd "invoke agentic-os:wrap-up") loest jetzt
  eindeutig zum Skill auf — unveraendert gelassen.

Tests gruen: 180 validate-plugin (−6 Frontmatter-Checks der geloeschten Dateien, +1 Guard) +
165 validate-skills + 19 global-schema.

## [2026-06-12] Handoff-Ownership — lokale vs. globale Uebergaben (v3.5.0)

Next Steps leben jetzt genau einmal — projekt-lokal in `context/open-tasks.json` (neuer
wrap-up **Step 5.5**, SSoT mit `{id,title,status,created,updated,source,cross_project}`; die Hooks erwarteten das
Schema schon, nur schrieb es bisher kein Skill systematisch). Der zentrale Handoff
(`~/AI/.agent-memory/session-summary.md`) haelt max. **1 Block pro Projekt** (7.6a
Ownership-Dedup, Regel 2.5) und **verweist** auf die lokale Quelle statt Next Steps zu
kopieren — inline nur noch `[cross-project]`-Punkte. session-bootstrap liest die lokale
SSoT zuerst (Step 6 Prioritaet gedreht, Dedup lokal-gewinnt). SESSION-WORKFLOW.md §3/§7
entsprechend angepasst (explizit User-genehmigt 2026-06-12, Aenderungsvermerk im Dokument).
Bestands-Handoff migriert (6 → 3 Bloecke, Gate-B-genehmigt, Backup `.bak-2026-06-12`).
4 neue Marker-Tests (`open-tasks-ssot`, `handoff-dedup`, `next-steps-pointer`,
`open-tasks-priority`), alle bidirektional strip→FAIL-verifiziert (L11).
Behebt: Next-Step-Duplikate (2–3x) durch gestapelte Session-Bloecke desselben Projekts.
Plan: `docs/plans/2026-06-12-handoff-ownership-master-plan.md`.

## [2026-06-03] Fix: qualitative Confidence in 4.A-Migration (v3.4.1)

`migrate-global-schema-4A.sh` stuerzte auf realen globalen Stores mit `ValueError: could not convert string to float: 'low'` ab: Legacy-Patterns tragen qualitative Confidence (`low`/`medium`/`high`) neben numerischen Werten, und die Promotion-Gate-Berechnung rief blind `float(out["confidence"])`. Beobachtet am Live-Store `~/.claude-memory/global/` (23 Patterns, 5 mit String-Confidence).

- **Fix:** `coerce_conf()` mappt `very low`/`low`/`medium`/`high`/`very high` → `0.1`/`0.3`/`0.5`/`0.8`/`0.9` (numerische Strings parsen weiterhin; Unbekanntes → Default `0.5`). `out["confidence"]` wird durchnormalisiert, sodass auch der gespeicherte Wert numerisch ist.
- **Regressionstest:** `test-global-schema.sh` erhaelt einen `confidence: "low"`-Pattern, der ohne Crash migrieren, zu `0.3` coercen und als `candidate` landen muss (4 neue Assertions).

Tests gruen: test-global-schema 19/19 (von 16), run-all ALL PASSED. Migration bleibt idempotent, `--dry-run`-Default, Backups `*.4A.bak`, row-count-invariant (in==out).

## [2026-06-03] Global Memory Layer 4.A — Provenance, Promotion, Decay, Privacy (v3.4.0)

Macht den globalen Cross-Project-Layer (`~/.claude-memory/global/`) von einem flachen Pattern-Store zu einem provenance-grounded, selektiv promotenden, alterungsfaehigen Gedaechtnis. Master-Plan: `Downloads/2026-06-03-global-memory-layer-4A-master-plan.md`. **Architektur-Entscheidung: Hybrid** — pure testbare Logik in `scripts/global-schema.sh` (sourcebar), Orchestrierung im sync-context-Prompt, damit die kritischen Invarianten echte strip→FAIL-Unit-Tests bekommen statt nur Marker-greps (L11). Durchgehend TDD, bidirektional verifiziert.

- **Phase 0 — Denylist + Helper (SSoT):** `MEM_GLOBAL_DENY_TAGS` in `mem-schema.sh` (credentials/pii/secrets); 5 pure Helfer in `scripts/global-schema.sh` (`normalize`, `compute_scope`, `passes_promotion_gate`, `apply_decay`, `is_denied`) mit echten Unit-Tests in neuer `tests/test-global-schema.sh` (in run-all.sh; final 16 nach dem Gate-Konsistenz-Fix).
- **Phase 1 — Provenance-Schema + Privacy-Pre-Filter:** sync-context Push stempelt `G-<type>-<n>`, `scope`, `valid_from`, `source_evidence`, `lifecycle`, `source_projects`. Privacy-Filter laeuft VOR dem Gate (denied tags / `signal_type:mood` erreichen den globalen Store nie). `migrate-global-schema-4A.sh` (idempotent, `--dry-run`-Default, Backups `*.4A.bak`).
- **Phase 2 — Promotion-Gate + Pull-Filter + Migration angewandt:** Promotion zu `active` nur bei `confidence≥0.6 ∧ occurrences≥3 ∧ |source_projects|≥2` (0.6-Schwelle woertlich erhalten); Pull serviert nur `lifecycle:active`. **Migration real angewandt:** 44 Eintraege (12 Patterns + 32 Learnings) → 44, 0 Verlust, alle Provenance-Felder gesetzt, `schema_version:4A`.
- **Phase 3 — Decay + Staleness-Wrap:** memory-maintenance Step 4b: globaler Decay −0.1/90 Tage ohne Recall, Floor 0.3, `lifecycle:archived` ab 365d (nie hartes Loeschen). session-bootstrap: read-only `[STALE? …]`-Anzeige >90d (kein Write — Decay bleibt Maintenance-Job).
- **Phase 4 — /memory-audit GLOBAL-Sicht:** read-only Report ueber un-migrierte Eintraege, promotion-gate-Verstoesse, decay-due — nennt den heilenden Skill, mutiert nie.

Tests gruen: validate-plugin 185/185, validate-skills 161/161, test-global-schema 16/16 (von 183/155). Boundaries gewahrt: sync-context manuell, bootstrap read-only, nie hartes Loeschen, Privacy-vor-Gate. Codex-Verifier-MINOR (Doku-Test-Count 14→16, durch den Gate-Konsistenz-Fix) behoben; Live-/memory-audit fand 35 promotion-gate-violations aus dem Migrations-Default → gate-konsistente lifecycle-Zuweisung nachgezogen.

## [2026-06-03] Memory-Audit restliche Hebel #3–#6 (v3.3.1)

Die nach Ground-Truth-Verifikation real verbliebenen Hebel aus dem Memory-Audit (nach Sprint #1+#2). Wiki-TODO: `2026-06-03-agentic-os-memory-growth-restliche-hebel`. Durchgehend TDD, marker-basierte bidirektional verifizierte Drift-Tests.

- **#3 patterns.json-Schema vereinheitlicht:** 3 divergierende Schemata → Kanon = `pattern-extractor` (der einzige Schreiber): `description`/`recommendation`/`evidence` + `severity`. Legacy-Normalisierungs-Tabelle im Skill (`solution`/`prevention`→`recommendation`, `source_errors`/`error_ids`→`evidence`, `name`/`title`→`description`, `pattern-001`→`P{n}`+`previous_id`) + Re-Dedup. Reale 4 Bestands-Einträge lokal mit-normalisiert.
- **#4 Recency-Supersession in sync-context:** Konflikt-Auflösung von Confidence-only auf Write-Time-Supersession umgestellt — neuerer Eintrag bleibt `active`, älterer → `lifecycle:superseded`+`superseded_by` (nie gelöscht), max 1 `active` pro `(type, scope)`. Behebt die Mem0-Interferenz (stale-high-confidence schlägt neu). Confidence rankt nur noch nicht-widersprechende Merges. `lifecycle`-Feld im pattern-extractor-Schema.
- **#5 `/memory-audit`-Command:** read-only Drift/Staleness/Provenance-Report über `.agent-memory/`. Verhindert genau die veraltete-Daten-Panne, die das manuelle Audit hatte (es maß 3 statt 10 learnings → Phantom-Gaps). Meldet nur, mutiert nie, nennt den heilenden Skill. 11 → 12 Slash-Commands.
- **#6 open-tasks-Drift-Trigger:** Heal-Mechanismus existierte (`memory-maintenance` Step 8.2), war aber threshold-gated → lief nie. Fix: Schritt 1.5 im SessionEnd-Hook (liest `context/open-tasks.json` ohnehin) erkennt stray Root-Datei, merged, löscht. Alt-Root-Datei (leer, seit 25. Mai) entfernt.

Tests gruen: validate-plugin 181/181, validate-skills 155/155. Codex-Verifier: durch.

## [2026-06-03] Memory Growth Engine — user.md + soul.md wachsen mit (v3.3.0)

Sprint #1+#2 aus dem Memory-Audit (`Downloads/agentic-os-memory-audit-2026-06.md`). Behebt, dass `user.md` nach 80 Iterationen noch der Init-Stub war und `soul.md` nicht mitwuchs — ohne die Sicherheits-Boundary zu brechen, dass nichts Untrusted autonom in die Agent-Identität schreibt. Master-Plan: `docs/plans/2026-06-03-memory-growth-engine-master-plan.md`. Durchgehend TDD, bidirektional verifizierte Drift-Tests.

- **Phase 0 — Schema (SSoT):** 3 neue Stores in `scripts/mem-schema.sh`: `working/user-candidates.json` (Präferenz-Queue), `identity/user-changelog.json` (Audit/Rollback), `identity/soul-candidates.md` (soul-Growth-Queue). RED-first via voller Datei-Liste in `validate-plugin.sh`.
- **Phase 1 — user.md Growth (wrap-up Step 6):** Toter "3+ Korrekturen"-Direct-Write ersetzt durch Kandidaten-Queue mit `observed/inferred/confirmed`-Klassifikation. Promotion nur `confirmed` ODER (`inferred` + occ≥2 + conf≥0.6). Schwelle 3→2 gesenkt. `signal:mood` wird NIE promoted. Jede Änderung → `user-changelog.json` VOR dem Write (Atomarität). **Trust-Boundary:** Kandidaten nur aus User-Konversation, nie aus web/docs/NotebookLM/Wiki (Memory-Poisoning-Schutz, Unit-42).
- **Phase 2 — soul.md Growth Stufe B (propose, don't commit):** `wrap-up` Step 6.5 sammelt Identitäts-Kandidaten in `soul-candidates.md` (nie Auto-Write). `session-bootstrap` Step 6.5 zeigt beim Start "SOUL CANDIDATES: n — [j/n]"; soul.md-Write NUR auf explizites `j` (die eine, präzisierte read-only-Ausnahme). `memory-maintenance`: 80-Zeilen-Anti-Bloat-Linter für soul.md.
- **6 neue Drift-Tests** (marker-basiert: `(user-growth)`/`(soul-growth)`/`(trust-boundary)` + Konzept-Phrase). Bidirektional verifiziert (strip→FAIL, restore→PASS); der trust-boundary-Test wurde nach erster zu lockerer Fassung gehärtet (gleiche Lehre wie bei den self-improve-Hebeln). Suiten gruen: validate-plugin 175/175, validate-skills 153/153.
- **DEPENDENCIES.md** nachgezogen (neue Stores + Schreiber + die bedingte bootstrap-Ausnahme).

## [2026-06-03] self-improve-Loop um 5 Haertungs-Hebel erweitert (v3.2.6)

Umsetzung des Wiki-TODO `2026-06-02-self-improve-mechanismus-haerten` (5 Hebel aus der 80-Iterationen-Retro). Reine Spec-/Prozess-Haertung am `self-improve`-SKILL.md-Body, manuell eingebaut (No-Self-Mod-Boundary, Policy 5 — der Loop editiert seinen eigenen Pfad nicht autonom). Jeder Hebel ist mit einem eindeutigen `(lever N)`-Marker im Body verankert und durch einen Drift-Test gepinnt.

- **Hebel 1 (Phase 3, groesster ROI):** Pre-Commit-Grep des gerade gefixten Musters ueber den ganzen Skill/Plugin-Tree — alle Vorkommen in derselben Iteration fixen statt nur die Erst-Fundstelle (haette ~6-8 Iterationen gespart: `tools:`->`allowed_tools:` iter 5/56, DE->EN iter 41/50, "10 skills" iter 32/52).
- **Hebel 2 (Circuit Breaker):** substanz-basierter Stopp — 3 Iterationen in Folge nur kosmetische Fixes (Sprache/Counts, kein funktionaler Bug) -> `SUBSTANCE-CONVERGENCE`-Pause. Plus `functional_fixes`/`cosmetic_fixes` im State-Eintrag. Fix-Count allein feuerte iter 35-54 nie.
- **Hebel 3 (Phase 2):** funktionale Analyse-Lens (Output-Gaps, Gate-Integritaet, Lifecycle-Dead-Ends, Control-Flow) — adressiert dass nur ~8% der Funde echte Logik-Bugs waren und die spaet/doppelt kamen.
- **Hebel 4 (Phase 4):** State<->.md-Atomaritaet — `.md`-Block vor State-Eintrag schreiben, `STATE-MD-DRIFT`-Konsistenz-Check + Backfill (iter 56-80 hatten keinen `.md`-Log).
- **Hebel 5 (Phase 0/4):** absoluter Baseline-Sanity-Check — Test-Zahl 0 oder auf <=Haelfte gefallen -> `BASELINE-SANITY`-Abort/Rollback, nicht nur das Per-Iteration-Delta (iter 64 hatte 0 Plugin-Tests, unbemerkt).
- **5 neue Drift-Tests** in `validate-skills.sh` (marker-basiert, bidirektional verifiziert: strip->5x FAIL, restore->5x PASS). Suiten gruen: validate-plugin 174/174, validate-skills 146/146 (war 141).

## [2026-06-02] DEPENDENCIES.md gegen Skill-Realitaet korrigiert + Inter-Skill-Call-Test (v3.2.5)

- `skills/DEPENDENCIES.md` vollstaendig gegen die 13 SKILL.md + 4 Agents neu gefasst: fehlende Reads/Writes ergaenzt (session-bootstrap Cross-Project + learnings.json + working/; wrap-up obsidian-sync-Aufruf Step 7.5 + Cross-Project-Handoff; context-keeper docs-als-SoT + Wiki-Writeback; obsidian-sync patterns.json promotion_status)
- Design-Prinzip 4 korrigiert: Invoker sind wrap-up/self-improve/memory-maintenance (NICHT quality-gate — dessen pattern-extractor/context-keeper stehen nur in toten depends-on-Metadaten); Prinzip 10 (docs-als-SoT) ergaenzt
- Neuer Test (validate-plugin.sh #41b): prueft, dass jeder Skill mit echtem Body-Aufruf eines anderen Skills in Prinzip 4 gelistet ist (depends-on-Metadaten ausgenommen). In beide Richtungen verifiziert; fand sofort einen falschen quality-gate-Invoker-Claim in der Neufassung
- Prio-3-Carry-over: self-improve-Haertungs-TODO im Wiki festgehalten (5 Hebel aus 80-Iterationen-Retro)

## [2026-06-02] Reference-Docs gegen SSoT korrigiert + Drift-Test (v3.2.4)

- `references/memory-structure.md` gegen die SSoT (`scripts/mem-schema.sh`) korrigiert: fehlende Store-Files ergaenzt (`learnings/learnings.json`, `context/open-tasks.json`, `working/current-session.json`); Archiving-Schwellen gegen `memory-maintenance` Step 3/4 berichtigt (iteration-log 500->100, errors 200->50, patterns `last_seen >60d OR confidence <0.3`); SSoT-Source-Header
- `references/skill-template.md`: Layer-Guide gegen die echten 13 Skills (geloeschte `code-reviewer`/`test-validator`/`tdd` -> `quality-gate`), v2->v3
- Neuer Drift-Guard in `validate-plugin.sh`: jeder in `memory-structure.md` dokumentierte Store-Pfad muss real von der SSoT erzeugt werden (doc subset of real); in beide Richtungen verifiziert (173/173)
- Codex-Verifier-Runde: 2 MINOR behoben (patterns-Schwelle vollstaendig, mktemp-Guard robuster)
- PROJECT.md-Version 3.2.2 -> 3.2.4 nachgezogen (war beim 3.2.3-Bump nicht mitgezogen)

## [2026-06-01] Docs-als-SoT durchgezogen + Codex-Verifier-Fixes (v3.2.2)

- Veraltete `docs/plugin-documentation.md` (v2-Stand, nannte geloeschte Agents) entfernt — die Regel-13-Docs decken den Inhalt aktueller ab
- Divergenz-Pfade geschlossen: context-detective + /init lesen jetzt die Docs ZUERST, bevor sie project-context.md schreiben
- Neuer Konsistenz-Test: alle project-context.md-Schreiber muessen Docs-als-SoT referenzieren
- context-keeper: partial-doc-fallback, Retrieval-Mode liest Docs zuerst, Quellenliste konsistent
- PROJECT.md-Version 3.2.1 -> 3.2.2 korrigiert; Hook-Layout um `*Last updated*`-Zeile ergaenzt

## [2026-06-01] Projekt-Dokumentation + Docs-als-Source-of-Truth

- Regel-13-Skelett angelegt: PROJECT.md, CAPABILITIES.md, ARCHITECTURE.md, CHANGELOG.md, HOW-TO-USE.md
- context-keeper liest jetzt die Docs als primaere Quelle fuer project-context.md (Docs = Source of Truth, project-context.md = Cache)
- Hook-Init schreibt das volle 7-Sektionen-Layout (Format-Drift behoben)

## [2026-06-01] Schema Single Source of Truth (v3.2.0/3.2.1)

- `.agent-memory/`-Schema in `scripts/mem-schema.sh` extrahiert; Hook + /init konsumieren dieselbe Quelle (L4-Drift beseitigt)
- Phase-2-Backfill heilt partielle Stores vollstaendig; negativer Drift-Guard im Test
- Codex-Verifier: 5 MAJOR + 2 MINOR behoben

## [2026-06-01] Cross-Project-Handoff gehaertet (v3.1.8/3.1.9)

- Pfad-Fix (~/AI/.agent-memory/session-summary.md), Schreib-Luecke geschlossen
- Status-Board `cross-project-status.md` eingefuehrt; zentraler Handoff auf prepend (Datenverlust-Schutz)

## [4.0.1] - 2026-07-06

### Fixed
- Codex-Verifier-Runde (§9): memory-thresholds.sh Doppel-Null-Bug bei grep -c ohne Treffer; memory-maintenance Step 6/7 Zeilen-Limits an Threshold-SSoT delegiert; optimization-goals C3 als obsolet markiert; architecture-map.html Historik-Banner.
