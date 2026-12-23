# Publicarea bazei de cunoștințe

Pachetul pregătit local este `knowledge/work/releases/current/release.json`.
Conține numai documente, fragmente, metadate și vectori. Nu copia `.env`,
`local.env`, conversații brute sau baza locală de utilizatori pe server.

Pe server păstrează cheia API și configurația proprie în `.env`.
Modelul embeddings trebuie să fie `text-embedding-3-small`, dimensiunea 1536.

Verifică în `.env` pe server (vezi `.env.example`): `CHAT_LLM_MODEL`,
`CHAT_REASONING_EFFORT=low`, `CHAT_VISION=true`, `TRANSCRIBE_MODEL=gpt-transcribe`.
Microfonul funcționează numai prin HTTPS. Dacă în fața aplicației este alt proxy,
trebuie să accepte cereri de cel puțin 55 MB și răspunsuri de până la 5 minute,
fără buffering pentru `text/event-stream` și fără `Permissions-Policy: microphone=()`.

1. Transferă codul actualizat și pachetul `release.json` plus `release.sha256`.
2. Verifică pachetul: `shasum -a 256 -c release.sha256`.
3. Construiește aplicația:
   `docker compose -f docker-compose.yml -f docker-compose.knowledge-search.yml build`.
4. Fă backup bazei existente înainte de actualizare:
   `docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > before-knowledge.sql`.
5. Pornește serviciile cu sincronizarea folderului dezactivată:
   `docker compose -f docker-compose.yml -f docker-compose.knowledge-search.yml up -d`.
6. Salvează baza knowledge existentă:
   `docker compose exec -T api ./knowledge export --file /tmp/knowledge-before.json`.
   `docker compose cp api:/tmp/knowledge-before.json ./knowledge-before.json`.
7. Copiază noul pachet:
   `docker compose cp ./release.json api:/tmp/knowledge-release.json`.
8. Validează și importă:
   `docker compose exec -T api ./knowledge validate --file /tmp/knowledge-release.json`.
   `docker compose exec -T api ./knowledge import --file /tmp/knowledge-release.json`.
9. Testează autentificarea, întrebările despre lecții și organizare, o continuare
   și o întrebare fără răspuns în surse. Verifică sursele din contul admin.

Pentru revenire copiază `knowledge-before.json` în container și importă-l cu
aceeași comandă knowledge. Importul înlocuiește numai datele knowledge, fără materialele adăugate din
aplicație;
nu restaura întreaga bază pentru o simplă revenire a materialelor.

Nu rula `ingest` și nu activa sincronizarea folderului pe server.
