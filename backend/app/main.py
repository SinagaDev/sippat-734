from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import inspect

from .config import settings
from .database import Base, SessionLocal, active_db_mode, engine
from .models import PPATTransaction
from .routes import admin, analytics, auth, uploads
from .seed import ensure_seed_data


def _ensure_transaction_indexes() -> None:
    tx_table = PPATTransaction.__table__
    existing = {idx["name"] for idx in inspect(engine).get_indexes(tx_table.name)}
    for idx in tx_table.indexes:
        if idx.name not in existing:
            idx.create(bind=engine, checkfirst=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.APP_ENV.strip().lower() == "production":
        if (
            not settings.APP_SECRET_KEY
            or settings.APP_SECRET_KEY == "dev-secret-change-in-production-kpp-batulicin-734"
            or len(settings.APP_SECRET_KEY) < 32
        ):
            raise RuntimeError(
                "APP_SECRET_KEY wajib diisi string acak minimal 32 karakter pada mode production."
            )
    settings.raw_upload_path.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_transaction_indexes()
    with SessionLocal() as db:
        ensure_seed_data(db)
        uploads.cleanup_stale_uploads(db)
    yield


app = FastAPI(
    title="SIPPAT 734 API — KPP Pratama Batulicin",
    version="1.2.5",
    docs_url="/docs" if settings.APP_ENV != "production" else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(uploads.router, prefix=API_PREFIX)
app.include_router(analytics.router, prefix=API_PREFIX)
app.include_router(admin.router, prefix=API_PREFIX)


@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "service": "sippat-734-backend",
        "env": settings.APP_ENV,
        "database": active_db_mode,
    }


_static_root = settings.static_dir_path
if _static_root is not None:
    _ASSET_EXTS = {".js", ".mjs", ".css", ".woff", ".woff2", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".json", ".xlsx", ".map"}
    _NO_CACHE_HEADERS = {
        "Cache-Control": "no-store, no-cache, must-revalidate",
        "Pragma": "no-cache",
    }

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Endpoint tidak ditemukan.")
        candidate = (_static_root / full_path).resolve()
        if full_path and candidate.is_relative_to(_static_root) and candidate.is_file():
            if full_path in ("index.html", "_app/env.js"):
                return FileResponse(candidate, headers=_NO_CACHE_HEADERS)
            return FileResponse(candidate)
        if full_path.startswith("_app/") or any(full_path.lower().endswith(ext) for ext in _ASSET_EXTS):
            raise HTTPException(status_code=404, detail="Berkas statis tidak ditemukan.")
        return FileResponse(_static_root / "index.html", headers=_NO_CACHE_HEADERS)
