import os
import sys
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

IS_FROZEN = bool(getattr(sys, "frozen", False))


def _resolve_backend_root() -> Path:
    custom = os.environ.get("SIPPAT_DATA_DIR")
    if custom:
        p = Path(custom).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p
    if IS_FROZEN:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SIPPAT734"
        base.mkdir(parents=True, exist_ok=True)
        return base
    return Path(__file__).resolve().parent.parent


def _ensure_frozen_env(root: Path) -> None:
    if not IS_FROZEN:
        return
    env_file = root / ".env"
    if env_file.exists():
        return
    # Explicit MySQL XAMPP by default in production so data never splits into SQLite silently.
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=production",
                f"APP_SECRET_KEY={os.urandom(32).hex()}",
                "HOST=0.0.0.0",
                "PORT=8000",
                "DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/sippat734?charset=utf8mb4",
                "# Ganti user/password di atas setelah membuat user khusus (mis. sippat_app) di phpMyAdmin.",
                "# Jika XAMPP terpasang di drive selain C:, isi: XAMPP_DIR=D:\\xampp",
                "# DATABASE_URL=sqlite:///./data/sippat734.db",
                "RAW_UPLOAD_DIR=./data/raw_uploads",
                "COOKIE_SECURE=false",
                "COOKIE_SAMESITE=lax",
                "SEED_DEMO_DATA=false",
                "# Kosongkan SEED_SAMPLE_PASSWORD agar password acak dibuat otomatis ke data/initial-credentials.txt",
                "SEED_SAMPLE_PASSWORD=",
                "",
            ]
        ),
        encoding="utf-8",
    )


BACKEND_ROOT = _resolve_backend_root()
_ensure_frozen_env(BACKEND_ROOT)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_SECRET_KEY: str = "dev-secret-change-in-production-kpp-batulicin-734"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    STATIC_DIR: str = ""
    DATABASE_URL: str = f"sqlite:///{(BACKEND_ROOT / 'data' / 'sippat734.db').as_posix()}"
    RAW_UPLOAD_DIR: str = str(BACKEND_ROOT / "data" / "raw_uploads")
    MAX_UPLOAD_MB: int = 25
    MAX_UNZIPPED_MB: int = 120
    COOKIE_NAME: str = "sippat734_session"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 10
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"
    XAMPP_DIR: str = ""
    SEED_DEMO_DATA: bool = False
    SEED_SAMPLE_PASSWORD: str = ""

    @property
    def raw_upload_path(self) -> Path:
        p = Path(self.RAW_UPLOAD_DIR)
        if not p.is_absolute():
            p = (BACKEND_ROOT / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def static_dir_path(self) -> Path | None:
        candidates: list[Path] = []
        if self.STATIC_DIR:
            candidates.append(Path(self.STATIC_DIR))
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "static_web")
        candidates.append(BACKEND_ROOT / "static_web")
        candidates.append(BACKEND_ROOT.parent / "frontend" / "build-static")
        for c in candidates:
            if (c / "index.html").is_file():
                return c.resolve()
        return None

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def max_unzipped_bytes(self) -> int:
        return self.MAX_UNZIPPED_MB * 1024 * 1024


settings = Settings()
