from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles
from .config import get_settings
from .database import SessionLocal
from .middleware import BodyLimitMiddleware
from .services.detection import seed_rules
from .routers import auth, monitor, settings, demo, reports, ingest

cfg = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Install the built-in detection rules on first start so a fresh database
    # works without running a CLI command first. Existing rules are never changed.
    with SessionLocal() as db:
        seed_rules(db)
        db.commit()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="SENTINEL API",
    version="1.1.0",
    docs_url=None,  # Keep the strict self-only CSP; use the local OpenAPI JSON.
    redoc_url=None,
    openapi_url="/api/openapi.json" if cfg.environment != "production" else None,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.trusted_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
INGEST_PATH = "/api/ingest/events"
app.add_middleware(
    BodyLimitMiddleware, path_limits={INGEST_PATH: cfg.ingest_max_body_bytes}
)


def is_ingest_call(request: Request):
    # Origin/CSRF protect cookie sessions. The ingestion endpoint ignores cookies and
    # needs a Bearer API key instead, so only this exact path is exempt from Origin.
    return (
        request.url.path == INGEST_PATH
        and request.headers.get("authorization", "")[:7].lower() == "bearer "
    )


@app.middleware("http")
async def boundary(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not is_ingest_call(
        request
    ):
        if request.headers.get("origin") not in cfg.trusted_origins:
            return JSONResponse(
                {"detail": "Untrusted or missing Origin"}, status_code=403
            )
    try:
        response = await call_next(request)
    except Exception as exc:
        import logging

        logging.getLogger("sentinel").error("Request failed: %s", type(exc).__name__)
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    if cfg.cookie_secure:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        {
            "detail": "Invalid request",
            "fields": [".".join(str(v) for v in e["loc"]) for e in exc.errors()],
        },
        status_code=422,
    )


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


@app.get("/api/health")
def health():
    return {"status": "ok", "project": "SENTINEL", "version": "1.1.0"}


for router in [
    auth.router,
    monitor.router,
    settings.router,
    demo.router,
    reports.router,
    ingest.router,
]:
    app.include_router(router)

frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend.is_dir():
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            raise HTTPException(404, "Not found")
        return FileResponse(frontend / "index.html")
