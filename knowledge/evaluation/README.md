# Evaluarea pilotului M1

`questions.jsonl` conține 22 de întrebări sintetice propuse pentru testare. Nu conține răspunsuri corecte aprobate și nu este un corpus de indexat.

Pentru întrebările despre M1, `candidate_source_ids` indică lecția propusă în catalog. Aceste legături trebuie confirmate din conținut. Pentru cazurile fără sursă, verificăm dacă asistentul cere clarificări, recunoaște lipsa informației sau respectă limitele de acces. Un identificator de lecție lipsă nu demonstrează automat că răspunsul lipsește din toate materialele.

În etapa de verificare completăm `verified_source_ids`, `expected_answer` și `expected_behavior`, apoi schimbăm statutul și aprobarea cazului. Până atunci nu raportăm scoruri de corectitudine. Pilotul verifică metoda; evaluarea primei publicări se extinde la minimum 50 de întrebări din corpusul complet, cu acoperire pe module și pe tipurile de materiale.
