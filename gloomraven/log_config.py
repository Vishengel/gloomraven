import logging
import logging.config
import sys
import threading
from contextvars import ContextVar
from pathlib import Path
from types import TracebackType
from typing import Any
from uuid import uuid4

from gloomraven.config import BASECONFIG, PROJECT_ROOT_PATH, BaseConfig


class Config(BaseConfig):
    # JSON lines, read back by the web UI's /api/logs
    log_path: Path = PROJECT_ROOT_PATH / "resources" / "logs" / "gloomraven.jsonl"
    log_max_bytes: int = 1_000_000  # Per file
    log_backup_count: int = 4  # Rotated files kept next to the current one, so at most 5 MB in total


CONFIG = Config()

# Short id of the X-Haven update being handled, put on every log line it causes, so one update can be followed
# from the received game state to each light command
_update_id: ContextVar[str | None] = ContextVar("update_id", default=None)


def start_update() -> str:
    update_id = uuid4().hex[:8]
    _update_id.set(update_id)
    return update_id


def get_update_id() -> str | None:
    return _update_id.get()


def set_update_id(update_id: str | None) -> None:
    """Carry an update id over to another thread, such as the one that changes the lights."""
    _update_id.set(update_id)


class UpdateIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.update_id = _update_id.get()
        return True


def get_log_config(log_path: Path) -> dict[str, Any]:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {"update_id": {"()": UpdateIdFilter}},
        "formatters": {
            "text": {"format": "%(asctime)s %(levelname)s [%(name)s] %(message)s"},  # In the local time zone, see TZ
            "json": {
                "()": "pythonjsonlogger.json.JsonFormatter",
                "format": "%(levelname)s %(name)s %(threadName)s %(update_id)s %(message)s",
                "rename_fields": {"levelname": "level", "name": "logger", "threadName": "thread"},
                "timestamp": True,  # ISO 8601 in UTC, under "timestamp"
            },
        },
        "handlers": {
            "stdout": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout", "formatter": "text"},
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": str(log_path),
                "maxBytes": CONFIG.log_max_bytes,
                "backupCount": CONFIG.log_backup_count,
                "encoding": "utf-8",
                "formatter": "json",
                "filters": ["update_id"],
            },
        },
        "root": {"level": BASECONFIG.log_level, "handlers": ["stdout", "file"]},
    }


def configure_logging(log_path: Path = CONFIG.log_path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(get_log_config(log_path))
    sys.excepthook = _log_uncaught_exception
    threading.excepthook = _log_uncaught_thread_exception


def _log_uncaught_exception(
    exc_type: type[BaseException],
    exc_value: BaseException,
    traceback: TracebackType | None,
) -> None:
    # Ctrl+C is not a crash
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, traceback)
        return
    logging.getLogger(__name__).critical("Uncaught exception", exc_info=(exc_type, exc_value, traceback))


def _log_uncaught_thread_exception(args: threading.ExceptHookArgs) -> None:
    # Like the default hook, a thread that calls sys.exit() is not a crash
    if issubclass(args.exc_type, SystemExit):
        return
    thread_name = args.thread.name if args.thread else "unknown"
    logging.getLogger(__name__).critical(
        "Uncaught exception in thread %s",
        thread_name,
        exc_info=args.exc_value,  # Carries its own type and traceback
    )
