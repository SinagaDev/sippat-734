import logging
import os
import re
import socket
import subprocess
import time
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import BACKEND_ROOT, settings

logger = logging.getLogger(__name__)
DEFAULT_XAMPP_URL = "mysql+pymysql://root:root@127.0.0.1:3306/sippat734?charset=utf8mb4"
_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_$-]+$")
_MYSQL_STARTUP_WAIT_SECONDS = 25.0


def _normalize_sqlite_dir(url: str) -> str:
    if url.startswith("sqlite:///./"):
        rel = url.removeprefix("sqlite:///./")
        abs_path = (BACKEND_ROOT / rel).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{abs_path.as_posix()}"
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        raw_path = url.removeprefix("sqlite:///")
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    return url


def _is_tcp_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _find_xampp_root() -> Path | None:
    candidates: list[Path] = []
    if settings.XAMPP_DIR.strip():
        candidates.append(Path(settings.XAMPP_DIR.strip()))
    candidates.extend([Path(r"C:\xampp"), Path(r"D:\xampp"), Path(r"E:\xampp")])
    for root in candidates:
        mysqld = root / "mysql" / "bin" / "mysqld.exe"
        my_ini = root / "mysql" / "bin" / "my.ini"
        if mysqld.is_file() and my_ini.is_file():
            return root
    return None


def _try_start_xampp_mysql(host: str, port: int) -> None:
    if os.name != "nt" or host not in ("127.0.0.1", "localhost") or port != 3306:
        return
    if _is_tcp_open(host, port):
        return
    xampp_root = _find_xampp_root()
    if not xampp_root:
        return
    mysqld = xampp_root / "mysql" / "bin" / "mysqld.exe"
    my_ini = xampp_root / "mysql" / "bin" / "my.ini"
    logger.info("XAMPP MySQL terdeteksi tidak aktif; mencoba menjalankan %s", mysqld)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        subprocess.Popen(
            [str(mysqld), f"--defaults-file={my_ini}", "--standalone"],
            cwd=str(xampp_root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    except OSError as exc:
        logger.warning("Gagal menjalankan XAMPP MySQL: %s", exc)
        return
    deadline = time.monotonic() + _MYSQL_STARTUP_WAIT_SECONDS
    while time.monotonic() < deadline:
        if _is_tcp_open(host, port):
            return
        time.sleep(0.4)


def _ensure_mysql_database(mysql_url: str, timeout: int = 3) -> None:
    parsed = make_url(mysql_url)
    host = parsed.host or "127.0.0.1"
    port = int(parsed.port or 3306)
    db_name = parsed.database or ""
    if not db_name or not _DB_NAME_RE.match(db_name):
        raise ValueError(f"Nama database MySQL tidak valid: {db_name!r}")

    import pymysql

    charset = str(parsed.query.get("charset", "utf8mb4"))
    conn = pymysql.connect(
        host=host,
        port=port,
        user=parsed.username or "root",
        password=parsed.password or "",
        charset=charset,
        connect_timeout=timeout,
        autocommit=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        conn.close()


def _is_mysql_auth_error(exc: Exception) -> bool:
    args = getattr(exc, "args", ())
    return bool(args and isinstance(args[0], int) and args[0] in (1044, 1045))


def _ensure_mysql_with_retry(mysql_url: str, max_wait: float = _MYSQL_STARTUP_WAIT_SECONDS) -> None:
    deadline = time.monotonic() + max_wait
    last_exc: Exception | None = None
    while True:
        try:
            _ensure_mysql_database(mysql_url, timeout=3)
            return
        except (ValueError,) as exc:
            raise exc
        except Exception as exc:
            last_exc = exc
            if _is_mysql_auth_error(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(0.8)


def _resolve_database_url(raw_url: str) -> str:
    cleaned = raw_url.strip()
    is_prod = settings.APP_ENV.strip().lower() == "production"

    if cleaned.lower() == "auto":
        _try_start_xampp_mysql("127.0.0.1", 3306)
        try:
            _ensure_mysql_database(DEFAULT_XAMPP_URL, timeout=3)
            logger.info("Terhubung otomatis ke XAMPP MySQL (database sippat734).")
            return DEFAULT_XAMPP_URL
        except Exception as exc:
            if is_prod:
                raise RuntimeError(
                    "Gagal terhubung ke MySQL XAMPP di 127.0.0.1:3306 pada mode production. "
                    "Fallback otomatis ke SQLite dinonaktifkan agar data tidak terbelah. "
                    "Pastikan service MySQL XAMPP aktif dan atur DATABASE_URL eksplisit di file .env."
                ) from exc
            fallback = _normalize_sqlite_dir(f"sqlite:///{(BACKEND_ROOT / 'data' / 'sippat734.db').as_posix()}")
            logger.warning("XAMPP MySQL belum tersedia (%s); fallback ke SQLite: %s", exc, fallback)
            return fallback

    if cleaned.startswith("mysql"):
        parsed = make_url(cleaned)
        host = parsed.host or "127.0.0.1"
        port = int(parsed.port or 3306)
        _try_start_xampp_mysql(host, port)
        try:
            _ensure_mysql_with_retry(cleaned)
        except Exception as exc:
            if is_prod:
                raise RuntimeError(
                    f"Gagal terhubung ke database MySQL di {host}:{port} ({exc}). "
                    "Pastikan MySQL/MariaDB di XAMPP sudah berjalan dan kredensial DATABASE_URL di .env benar."
                ) from exc
            logger.warning("Gagal memastikan database MySQL ada (%s); mencoba koneksi langsung.", exc)
        return cleaned

    return _normalize_sqlite_dir(cleaned)


db_url = _resolve_database_url(settings.DATABASE_URL)
is_sqlite = db_url.startswith("sqlite")
active_db_mode = "sqlite" if is_sqlite else "mysql"

connect_args = {"check_same_thread": False} if is_sqlite else {}
engine = create_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=not is_sqlite,
    pool_recycle=-1 if is_sqlite else 3600,
    future=True,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
