# Florida development rules

- Only use MafiaUniverse, Media Game, Go Mafia, Wake Up Mafia and Polemica in the MVP.
- Never invent endpoints, selectors, game results, ratings or player identities. Record verified source evidence in `docs/sources/`.
- Respect robots.txt, authentication, rate limits and access restrictions. A blocked source must produce an explicit status, never fabricated records.
- Keep collectors, core and static web independently usable. No production backend is required.
- Every imported entity carries source ID, original ID and source URL. Missing values remain null.
- Never merge accounts based only on nickname. Manual identity and privacy rules live in `data/mappings/`.
- Never track raw HTML, personal data dumps, SQLite files, caches, credentials or runtime state in Git.
- Run `python -m pytest` and `npm run build --prefix web` before delivering changes affecting those modules.
- Production JSON contains only observed, permitted public data. Test fixtures belong only in `tests/`.
- Preserve separate online/offline FGR pools until comparability is established; document the rating version.
