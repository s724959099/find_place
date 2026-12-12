# Find Place API — agent notes

- Verification entry (the only one): `sh scripts/verify.sh` — ruff lint, ruff format check, pyright type check, pytest, secret scan of tracked files. `.githooks/pre-push` runs it; `.githooks/pre-commit` runs `sh scripts/verify.sh --pre-commit` (same checks minus pytest, secret scan of staged files).
- Hooks: `git config core.hooksPath .githooks` (pre-commit = `verify.sh --pre-commit`, pre-push = `verify.sh`). Type check config lives in `[tool.pyright]` of `pyproject.toml`; editors pick it up too. `# noqa`, `# type: ignore` and `# pyright: ignore` are rejected by verify: fix the code instead (e.g. build `Settings` with `model_validate`; decode media with PyAV instead of starting ffmpeg; git commands stay in `verify.sh`). Modules live flat in `src/` and import each other by name (`from ai import OpenRouterClient`); ruff TID252 rejects relative imports. `src/` is on the path via `--app-dir src` (server), `pythonpath` (pytest) and `extraPaths` (pyright).
- Run: `uv run uvicorn main:create_app --factory --app-dir src`, Swagger at `/docs`.
- First journey smoke: start the server, log in as a `DEMO_USERS` account, `POST /places/lookup` with `https://www.instagram.com/p/C-jfnszynMf/` → 200 with an address containing 苓雅區光華一路164號.
- Secrets only in `.env` (git-ignored); never print key values.
- `yt-dlp` must keep the `[default,curl-cffi]` extras; without `curl_cffi` Instagram returns "empty media response".
