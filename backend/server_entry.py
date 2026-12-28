"""PyInstaller entry point for the SIPPAT 734 FastAPI sidecar executable."""

import logging
import multiprocessing
import os
import sys
import traceback
from pathlib import Path


def _log_path() -> Path:
    custom = os.environ.get("SIPPAT_DATA_DIR")
    if custom:
        root = Path(custom).resolve()
    elif getattr(sys, "frozen", False):
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SIPPAT734"
    else:
        root = Path(__file__).resolve().parent
    log_dir = root / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / "server.log"


def _configure_frozen_streams(log_file: Path) -> None:
    # Tauri spawns with Stdio::null() (NUL handle), so sys.stdout may not be None on Windows.
    if getattr(sys, "frozen", False):
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = stream
        sys.stderr = stream
    elif sys.stdout is None:
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = stream
        sys.stderr = stream
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_file, encoding="utf-8")],
        force=True,
    )


def main() -> None:
    multiprocessing.freeze_support()
    log_file = _log_path()
    _configure_frozen_streams(log_file)
    try:
        logging.info("Starting SIPPAT 734 sidecar (frozen=%s)", getattr(sys, "frozen", False))
        import uvicorn
        from app.config import settings
        from app.main import app

        uvicorn.run(
            app,
            host=settings.HOST,
            port=settings.PORT,
            loop="asyncio",
            http="h11",
            ws="none",
            lifespan="on",
            log_level="info",
            log_config=None,
        )
    except Exception:
        tb = traceback.format_exc()
        logging.critical("SIPPAT 734 sidecar failed to start:\n%s", tb)
        try:
            with open(log_file, "a", encoding="utf-8") as fh:
                fh.write("\n" + tb + "\n")
        except OSError:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
