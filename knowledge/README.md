## Versiunea pregătită pentru publicare — 29 octombrie 2026

Pachet: `knowledge/work/releases/knowledge-deploy.tar.gz`.
Instrucțiuni de publicare și revenire: [DEPLOY.md](DEPLOY.md).

Index local: 272 documente, 2.079 fragmente și vectori. Toate cele 267 de
surse pregătite au verificare editorială automată fără erori. Materialele
excluse și motivele sunt în raportul pachetului; materialele private brute
nu sunt publicate. 1.171 de surse media au fost transcrise fără erori;
înregistrările private au fost procesate separat pentru anonimizare.
Din 294 de ferestre de conversație au rezultat 12 explicații acceptate.
Verificarea asistată de AI nu reprezintă validare umană a fiecărei afirmații.

Model: `text-embedding-3-small`, 1536 dimensiuni. Păstrează acest model
și dimensiunea pe server. Nu activa sincronizarea folderului documents.

---

# Pregătirea locală a materialelor

Pregătim corpusul local, apoi publicăm numai baza de cunoștințe validată pe server. Planul și criteriile de finalizare sunt în [PLAN.md](PLAN.md).

## Catalogul inițial

Din rădăcina proiectului:

```sh
make knowledge-catalog
```

Comanda folosește Python 3 și biblioteca standard. Citește fișierele originale și scrie numai în `knowledge/work/catalog/`. Nu extrage/transmite conținut către un furnizor AI, nu scrie în PostgreSQL și nu pornește indexarea. Hash-urile necesită citirea fișierelor, inclusiv a înregistrărilor.

Rezultatele:

- `report.md`: inventar lizibil și observații pentru pregătire.
- `manifest.jsonl`: câte o înregistrare pentru fiecare fișier, cu metadate și clasificare propusă.
- `duplicates.json`: grupuri de fișiere identice la nivel de octeți.
- `summary.json`: totaluri pentru verificări și automatizări ulterioare.

Clasificările sunt propuneri bazate pe nume și structură. Un fișier nu este aprobat automat pentru asistent. Materialele originale și rapoartele cu nume private sunt excluse din Git. Regenerarea catalogului înlocuiește doar rapoartele generate; nu modifică arhiva.

Teste pentru catalog:

```sh
make knowledge-catalog-check
```

## Serverul folosește baza publicată

După implementarea și verificarea importului din etapa 7, serverul va putea folosi și configurația opțională:

```sh
docker compose -f docker-compose.yml -f docker-compose.knowledge-search.yml up -d
```

Nu este necesar să pornești acest flux acum. Configurația blochează sincronizarea folderului prin `KNOWLEDGE_READ_ONLY=true`. Protejează o bibliotecă importată de ștergerea provocată de un folder `documents/` gol. Căutarea și vectorizarea întrebărilor rămân active. Opțiunea nu blochează migrările schemei la pornire; modelul și dimensiunea embeddings trebuie să rămână compatibile cu release-ul publicat.

Fișierele originale nu trebuie copiate pe server pentru căutare. Publicarea va transfera numai datele knowledge și manifestul lor, cu backup și posibilitate de revenire, fără a înlocui conturi sau conversații. Exportul/importul se implementează separat; etapa curentă nu publică nimic.
