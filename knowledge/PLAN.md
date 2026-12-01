# Planul bazei de cunoștințe Beauty Business

Actualizat: 28 octombrie 2026. Decizie: pregătire și indexare locală, publicare separată pe serverul cu aproximativ 8 GB RAM.

## Decizia de arhitectură

Pe calculatorul local păstrăm originalele, extragem textul, verificăm OCR-ul, transcriem audio/video, eliminăm repetițiile și construim indexul într-o bază PostgreSQL separată de producție. Generarea vectorilor și răspunsurilor folosește furnizorul API configurat; „local” descrie locul procesării și stocării, nu rularea unui model mare pe calculator. Catalogarea inițială nu folosește API-uri.

Serverul păstrează aplicația existentă și PostgreSQL/pgvector. Primește numai o versiune validată a documentelor și fragmentelor aprobate, inclusiv vectorii. Continuă să apeleze API-ul pentru vectorizarea întrebărilor și generarea răspunsurilor. Nu mutăm întreaga bază locală și nu înlocuim utilizatorii, conversațiile, atașamentele sau setările din producție. Nu copiem directorul fizic PostgreSQL între calculatoare.

Aproximativ 8 GB RAM sunt motivul pentru a ține procesarea grea în afara serverului. Nu reprezintă o garanție de capacitate: măsurăm mărimea indexului, latența și memoria pe corpusul real înainte de publicare. Reconstruirea indexurilor și importul consumă resurse și pe server; publicarea va fi limitată și programată după măsurători.

## Etape și criterii de finalizare

| Etapa | Rezultat | Criteriu de finalizare | Stare |
|---|---|---|---|
| 1. Catalog și protecție | Inventar reproductibil, clasificare propusă, duplicate exacte, plan, mod de căutare fără sincronizare | Toate fișierele eligibile pentru inventar apar în manifest sau au eroare raportată; originalele nu sunt modificate; nu există indexare/apeluri API | Implementată local, vezi `knowledge/work/catalog/report.md` după generare |
| 2. Pilot M1 | Cele șapte lecții din toate cele trei foldere, legate de prezentări și fișe | Text verificat, proveniență, titluri corecte, diferențe față de „all in one” explicate, fără pierderea pasajelor unice | Următoarea etapă |
| 3. Corpus oficial complet | Restul modulelor M2–M9, M10 și cursurile bonus potrivit acoperirii reale; ghiduri, bibliografie, teme și șabloane | Documentele au statut explicit; fiecare excludere are motiv; lacunele sunt vizibile | Planificată |
| 4. Instrumente practice | Ghiduri pentru cele 24 de fișiere Excel, tabele și imagini relevante | Fiecare explicație importantă are foaie/celule sau pagină verificabilă; exemplele și datele private sunt separate | Planificată |
| 5. Căutare și index local | Metadate, fragmente coerente, deduplicare, embeddings și căutare hibridă | Indexarea rulează doar într-o bază locală dedicată; modelul și versiunea procesării sunt înregistrate | Planificată |
| 6. Evaluare și corectare | Minimum 50 de întrebări verificate, inclusiv întrebări fără răspuns și de context | Răspunsuri evaluate de om; niciun caz critic de divulgare de date sau regulă inventată în setul de acceptare | Planificată |
| 7. Publicare pe server | Pachet versionat, backup knowledge, import în staging, verificare și activare | Importul nu atinge alte tabele; rollback verificat; sincronizarea blocată pe server | Planificată |
| 8. Extindere din conversații și media | Întrebări/răspunsuri anonimizate și validate, transcrieri cu context | Autorii și firele conversațiilor sunt reconstruite; fiecare afirmație aprobată are proveniență | Planificată separat de prima publicare |

Etapele 3 și 4 se pot pregăti înainte de finalizarea căutării. Prima publicare nu depinde de transcrierea tuturor înregistrărilor. M2 apare în structura originală, dar necesită verificarea acoperirii lecțiilor și a materialelor predominant vizuale, nu inventarea unor transcrieri lipsă.

## Structura de lucru

- `data/`: arhiva originală, păstrată nemodificată și exclusă din Git.
- `knowledge/work/catalog/`: manifest și rapoarte locale, excluse din Git. Nu intră în `documents/`.
- `knowledge/work/extracted/`: text extras și diagnostice de extracție, în etapa 2; excluse din Git.
- `knowledge/work/curated/`: conținut pregătit și fișe de proveniență, înainte de indexare; excluse din Git.
- `knowledge/work/releases/`: pachete aprobate și copii pentru revenire, în etapa 7; excluse din Git.
- `knowledge/evaluation/`: întrebări sintetice de test, fără date personale reale. Răspunsurile corecte și referințele se completează după verificarea lecțiilor.
- `documents/`: sursa actuală a sincronizării aplicației. Nu copiem materialele brute aici în etapele de pregătire.

## Reguli pentru selecția conținutului

Catalogul face propuneri după nume și structură. Nu aprobă automat materiale și nu poate confirma autenticitatea, actualitatea sau absența datelor personale. Hash-ul confirmă numai egalitatea exactă a fișierelor; nu detectează toate suprapunerile semantice.

1. Reunim cele trei foldere pe modul și lecție. Sufixele „2” și „3” nu demonstrează ediții mai noi.
2. Lecțiile oficiale au prioritate pentru explicații. Prezentările sunt legate de ele, cu păstrarea informațiilor suplimentare.
3. Comparăm conținutul agregatelor „all in one” cu lecțiile separate înainte să alegem varianta de bază. Păstrăm pasajele unice și proveniența tuturor variantelor.
4. Temele, modelele și exemplele au tip separat. Procentele, salariile, termenele sau regulile dintr-un exemplu nu devin reguli generale.
5. Materialele din `vechi` sunt excluse implicit din prima versiune. Reactivarea este explicită și motivată.
6. Conversațiile private, răspunsurile la formulare și teme completate cu date personale nu intră direct în corpusul comun. Extragem ulterior explicații reutilizabile, anonimizate și verificate.
7. PDF-urile `AI BOT/gpt` sunt exemple generate de AI. Nu reprezintă automat cunoaștere aprobată a academiei.
8. Prompturile din materiale sunt exemple pentru cursanți, nu instrucțiuni de sistem pentru asistent.
9. Documentele administrative sau de introducere care conțin promisiuni, acces, orare sau termene necesită program/cohortă și perioadă de valabilitate. Asistentul pentru absolvenți nu generalizează promisiuni dintr-un mentorat activ.

## Metadate necesare în etapa de indexare

La nivel de material: `source_id` stabil, calea și hash-ul originalului, titlu, curs/program, modul, lecție, tip, autor/proveniență, statut de verificare, versiune, data de valabilitate dacă există, clasificare de acces, versiunea extracției și relații cu lecții/șabloane/duplicate.

La nivel de fragment: identificator stabil, documentul părinte, traseul secțiunii, conținut, pagină/foaie și celule/marcaje de timp după format, ordinea fragmentului, modelul și versiunea procesării asociate release-ului. Statutul de verificare și accesul se aplică înainte de căutare.

Punct de pornire pentru pilot: aproximativ 400–700 tokeni pe fragment narativ, ajustat după secțiuni și rezultat. Nu despărțim formulele de definiții, listele de pași de condițiile lor sau răspunsul mentorului de întrebarea la care se referă. Folosim contextul vecin când răspunsul depinde de el. Parametrii finali se decid prin evaluare, nu prin dimensiune fixă pentru toate formatele.

## Pilotul M1

Pilotul folosește managementul priorităților pentru a verifica întregul flux pe un modul complet, înainte să repetăm pregătirea pentru restul cursului.

- Reunim lecțiile 1 și 4 din `MODULE CURS`, 5 și 6 din `MODULE CURS  2`, 2, 3 și 7 din `MODULE CURS  3`.
- Comparăm cele șapte lecții cu agregatul din `MODULE CURS  2/M1 MANAGEMENTUL PRIORITATILOR/all in one.docx`.
- Legăm prezentările PDF și temele de lecții numai după verificarea titlului și a conținutului.
- Examinăm jurnalul de timp Excel separat; nu indexăm fiecare celulă ca text fără explicație.
- Păstrăm titluri, paragrafe, liste, tabele și proveniență. Semnalăm graficele și imaginile care necesită explicație/OCR.
- Întrebările inițiale din `knowledge/evaluation/questions.jsonl` sunt propuneri de test, nu răspunsuri de referință aprobate.

## Publicarea și revenirea la versiunea precedentă

Această secțiune descrie cerințele; exportul și importul nu sunt implementate în etapa 1.

1. Construim o bază locală dedicată knowledge, cu aceeași schemă și versiuni compatibile cu serverul. Nu folosim baza de producție pentru pregătire.
2. Pachetul de publicare include documente, fragmente și vectori, un manifest cu versiunea schemei/procesării, modelul/providerul de embeddings, dimensiunea, numărul de documente/fragmente/vectori și checksum-uri. Nu include chei, utilizatori sau conversații.
3. Serverul rulează cu `KNOWLEDGE_READ_ONLY=true`, sincronizare la pornire dezactivată și fără interval periodic. Această opțiune blochează sincronizarea folderului inclusiv din API și comanda ingest; nu dezactivează embeddings pentru întrebări și nu este o permisiune PostgreSQL.
4. Înainte de import verificăm schema, extensiile și modelul. Aceeași dimensiune nu garantează că două modele de embeddings sunt compatibile. Aplicația actuală poate șterge coloana embedding când dimensiunea se schimbă: păstrăm modelul/dimensiunea fixe până la implementarea unei verificări explicite a release-ului la pornire.
5. Salvăm versiunea knowledge existentă, încărcăm noua versiune în tabele temporare/staging și verificăm hash-uri, legături și număr de vectori. Nu folosim o restaurare generală cu `--clean` în baza aplicației.
6. Activăm numai datele knowledge într-o tranzacție controlată. Păstrăm identificatori stabili unde este posibil și testăm accesul la sursele istorice. Actualizăm statisticile și măsurăm căutarea după import.
7. Dacă verificările de după publicare eșuează, restaurăm numai versiunea knowledge anterioară. Utilizatorii și conversațiile rămân intacte.

Nu transferăm 1,37 GB de originale pe server pentru simpla căutare: aplicația actuală citește conținutul și vectorii din PostgreSQL. Descărcarea șabloanelor de către studenți, dacă va fi cerută, are nevoie de un mecanism separat și de fișierele aprobate pentru distribuire.

## Evaluarea înainte de prima publicare

Completăm întrebări despre concepte, pași practici, teme, formule și variante de situație. Adăugăm întrebări fără diacritice, cu greșeli, continuări scurte, întrebări în afara cursului, ambiguități între programe și tentative de a obține datele altui cursant.

Pentru fiecare caz validăm întâi sursa corectă și răspunsul așteptat. Separăm apoi erorile de recuperare a sursei de erorile de redactare. Măsurăm găsirea lecției potrivite, corectitudinea, lipsa afirmațiilor nesusținute, clarificările necesare, timpul de răspuns și memoria serverului. Un răspuns fără suport trebuie să recunoască lipsa informației sau să ceară contextul necesar.

Setul de acceptare trebuie să includă cazurile de risc observate în date: exemple financiare prezentate drept reguli, materiale `vechi`, promisiuni de mentorat aplicate absolvenților și date personale din conversații. Nu indexăm răspunsurile de referință ale testelor în corpus.

## Următorul pas concret

Extracție locală și comparație pentru cele șapte lecții M1, cu raport de diferențe față de agregat și propunere de conținut canonic. Începem indexarea pilot numai după ce avem textele și metadatele verificate. Nu este necesar accesul la server pentru etapele locale.
