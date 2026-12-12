"""FastAPI application. Run with: uv run python src/main.py (port 5000)"""

from fastapi import FastAPI

from api import auth, exceptions, lookups, meta, places

DESCRIPTION = """
Paste a public Instagram post URL and get back the place it is about.

1. Click **Authorize**, sign in with a demo account from your `.env` (`DEMO_USERS`).
2. Call `POST /places/lookup` with `{"url": "https://www.instagram.com/p/C-jfnszynMf/"}`.
3. `200` returns the place and which material (caption or video frame) revealed it.

Every error is an [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem document
(`application/problem+json`); branch on its `code`, e.g. `place_not_found`.
"""

app = FastAPI(title="Find Place API", version="0.2.0", description=DESCRIPTION)
app.include_router(meta.router)
app.include_router(auth.router)
app.include_router(places.router)
app.include_router(lookups.router)
exceptions.install(app)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, port=5000)
