"""PyInstaller entry point for the SIPPAT 734 FastAPI sidecar executable."""

import logging
import sys

from app.config import BACKEND_ROOT, settings


def _configure_frozen_streams() -> None:
    log_dir = BACKEND_ROOT / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "server.log"
    # PyInstaller --noconsole on Windows leaves stdout/stderr as None, which breaks uvicorn's formatter.
    if sys.stdout is None:
        sys.stdout = open(log_file, "a", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = sys.stdout
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
        force=True,
    )


def main() -> None:
    _configure_frozen_streams()
    import uvicorn
    from app.main import app

    uvicorn.run(
        app,
        host=settings.HOST,
        port=settings.PORT,
        log_level="info",
        log_config=None,
    )


if __name__ == "__main__":
    main()
