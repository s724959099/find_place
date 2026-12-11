# Find Place API — agent notes

- Verification entry (the only one): `sh scripts/verify.sh` — ruff lint, ruff format check, pytest, secret scan of tracked files. `.githooks/pre-push` runs it.
- Hooks: `git config core.hooksPath .githooks` (pre-commit = staged secret scan, pre-push = verify).
- Run: `uv run uvicorn app.main:create_app --factory`, Swagger at `/docs`.
- First journey smoke: start the server, log in as a `DEMO_USERS` account, `POST /places/lookup` with `https://www.instagram.com/p/C-jfnszynMf/` → 200 with an address containing 苓雅區光華一路164號.
- Secrets only in `.env` (git-ignored); never print key values.
- `yt-dlp` must keep the `[default,curl-cffi]` extras; without `curl_cffi` Instagram returns "empty media response".
