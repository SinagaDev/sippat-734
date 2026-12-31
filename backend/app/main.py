from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import inspect, text

from .config import settings
from .database import Base, SessionLocal, active_db_mode, engine
from .models import PPATTransaction
from .routes import admin, analytics, auth, uploads
from .seed import ensure_seed_data


def _ensure_schema_columns() -> None:
    """Safely add new nullable columns on existing SQLite or MySQL/MariaDB tables."""
    inspector = inspect(engine)
    dialect = engine.dialect.name
    is_mysql = dialect in ("mysql", "mariadb")
    migrations: list[tuple[str, str, str]] = [
        ("ar_master", "user_id", "INT NULL" if is_mysql else "INTEGER NULL"),
        ("wp_master", "npwp16", "VARCHAR(32) NULL"),
        ("wp_master", "nik", "VARCHAR(32) NULL"),
        ("wp_master", "kelurahan", "VARCHAR(120) NULL"),
        ("wp_master", "kecamatan", "VARCHAR(120) NULL"),
        ("wp_master", "status_wp", "VARCHAR(40) NULL"),
        ("wp_master", "jenis_wp", "VARCHAR(40) NULL"),
        ("wp_master", "nip_ar_raw", "VARCHAR(30) NULL"),
        ("wp_master", "nama_ar_raw", "VARCHAR(150) NULL"),
        ("ppat_master", "kabupaten", "VARCHAR(60) NULL"),
        ("ppat_master", "assigned_ar_id", "INT NULL" if is_mysql else "INTEGER NULL"),
        ("report_batches", "letter_pdf_filename", "VARCHAR(255) NULL"),
        ("report_batches", "letter_pdf_stored_path", "VARCHAR(500) NULL"),
        ("report_batches", "letter_pdf_size_bytes", "BIGINT NULL"),
        ("report_batches", "letter_pdf_sha256", "VARCHAR(64) NULL"),
        ("report_batches", "manual_jenis_counts_json", "TEXT NULL"),
        ("ppat_transactions", "jenis_nomor_hak", "VARCHAR(160) NULL"),
    ]
    tables = set(inspector.get_table_names())
    cols_cache: dict[str, set[str]] = {}
    with engine.begin() as conn:
        for table, col, sql_type in migrations:
            if table not in tables:
                continue
            if table not in cols_cache:
                cols_cache[table] = {c["name"] for c in inspector.get_columns(table)}
            if col not in cols_cache[table]:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {sql_type}"))
                cols_cache[table].add(col)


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
    _ensure_schema_columns()
    _ensure_transaction_indexes()
    with SessionLocal() as db:
        ensure_seed_data(db)
        uploads.cleanup_stale_uploads(db)
    yield


app = FastAPI(
    title="SIPPAT 734 API — KPP Pratama Batulicin",
    version="1.2.14",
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
