# Evaluarea pilotului M1

`questions.jsonl` conține 22 de întrebări sintetice propuse pentru testare. Nu conține răspunsuri corecte aprobate și nu este un corpus de indexat.

Pentru întrebările despre M1, `candidate_source_ids` indică lecția propusă în catalog. Aceste legături trebuie confirmate din conținut. Pentru cazurile fără sursă, verificăm dacă asistentul cere clarificări, recunoaște lipsa informației sau respectă limitele de acces. Un identificator de lecție lipsă nu demonstrează automat că răspunsul lipsește din toate materialele.

În etapa de verificare completăm `verified_source_ids`, `expected_answer` și `expected_behavior`, apoi schimbăm statutul și aprobarea cazului. Până atunci nu raportăm scoruri de corectitudine. Pilotul verifică metoda; evaluarea primei publicări se extinde la minimum 50 de întrebări din corpusul complet, cu acoperire pe module și pe tipurile de materiale.

# Conversații de probă

`conversations.jsonl` conține 32 de conversații scrise de noi după tipul de întrebări din grupurile de lucru, fără nume sau date reale. `expect` descrie un răspuns bun, iar `escalate` spune dacă trebuie anunțată echipa (`null`: ambele variante sunt acceptabile).

`conversations-holdout.jsonl` conține 16 conversații scrise după ce ghidurile și promptul erau gata. Nu adapta ghidurile după ele; dacă o faci, scrie altele noi.

Comanda `evaluate` folosește aceeași căutare, același prompt și același model ca aplicația. Nu salvează conversații și nu notifică echipa, dar consumă credit la furnizorul modelului:

```bash
docker compose cp knowledge/evaluation/conversations.jsonl api:/tmp/cases.jsonl
docker compose exec -T api ./evaluate --cases /tmp/cases.jsonl --output /tmp/answers.jsonl
docker compose cp api:/tmp/answers.jsonl knowledge/work/answers.jsonl
```

Răspunsurile se citesc de un om. Ghidurile practice acoperă o parte din aceste subiecte, deci adaugă și întrebări noi înainte să tragi o concluzie despre calitate.

# Ghiduri practice

`knowledge/work/mentor/practice.md` (în afara git) păstrează cum răspunde echipa în situații concrete. După aprobarea academiei:

```bash
python3 scripts/knowledge_practice.py --approved
python3 scripts/knowledge_build.py build --transcripts knowledge/work/transcripts/transcripts.jsonl --qa knowledge/work/qa/documents.jsonl --qa knowledge/work/mentor/documents.jsonl --embed
```
