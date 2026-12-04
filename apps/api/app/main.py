from __future__ import annotations

import html
import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .api import router
from .config import get_settings
from .db import get_db, utcnow
from .models import UnsubscribeToken
from .outreach import suppress
from .shared import DomainError, sha256_hex

log = logging.getLogger("caw")


def create_app() -> FastAPI:
    settings = get_settings()
    problems = settings.production_problems()
    if problems:
        raise RuntimeError("Refusing to start in production: " + " ".join(problems))
    app = FastAPI(title="Client Acquisition Workspace API", version="0.1.0",
                  docs_url=None if settings.is_production else "/api/docs",
                  openapi_url=None if settings.is_production else "/api/openapi.json")

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message,
                                                                       "details": exc.details}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e.get("loc", [])[1:]), "message": e.get("msg")} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"error": {"code": "validation_error",
                                                                "message": "Some fields are missing or invalid.",
                                                                "details": {"fields": fields}}})

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error",
                                                                "message": "Something went wrong on the server. Nothing was changed by the failed step."}})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path.startswith("/u/"):
            response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(router)

    @app.get("/api/health")
    def health(db: Session = Depends(get_db)):
        db.execute(text("select 1"))
        return {"status": "ok", "env": settings.app_env}

    # ------------------------------------------------------------------ public one-click unsubscribe (RFC 8058)
    def page(title: str, body: str) -> HTMLResponse:
        return HTMLResponse(
            f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>{html.escape(title)}</title><body style='font-family:system-ui;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
            f"{body}</body></html>")

    @app.get("/u/{token}")
    def unsubscribe_get(token: str):
        # Non-mutating: link scanners follow GET. The visible button performs the POST.
        t = html.escape(token[:200])
        return page("Unsubscribe", "<h1>Stop these emails</h1><p>Confirm to stop all marketing email from this sender. "
                    "No reason needed.</p>"
                    f"<form method=post action='/u/{t}'><input type=hidden name='List-Unsubscribe' value='One-Click'>"
                    "<button type=submit style='font-size:1rem;padding:.6rem 1rem'>Unsubscribe</button></form>"
                    "<p lang=fr>Pour ne plus recevoir d'e-mails de cet expéditeur, cliquez sur le bouton.</p>")

    @app.post("/u/{token}")
    def unsubscribe_post(token: str, db: Session = Depends(get_db)):
        if len(token) <= 200:
            row = db.scalar(select(UnsubscribeToken).where(UnsubscribeToken.token_hash == sha256_hex(token)))
            if row is not None and row.revoked_at is None:
                suppress(db, row.workspace_id, row.sender_business_id, row.email_key, "unsubscribe_link",
                         f"one-click token {row.id}")
                row.used_at = row.used_at or utcnow()
                db.commit()
        # Same generic answer for every token: discloses nothing about the recipient.
        return page("Unsubscribed", "<h1>You are unsubscribed</h1><p>You will not receive further marketing email "
                    "from this sender.</p><p lang=fr>Vous êtes désinscrit(e).</p>")

    return app


app = create_app()
