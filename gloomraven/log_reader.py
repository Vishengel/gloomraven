import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from gloomraven.log_config import CONFIG


def read_log_records(
    min_level: int = logging.DEBUG,
    since: datetime | None = None,
    limit: int = 500,
    update_id: str | None = None,
    log_path: Path = CONFIG.log_path,
) -> list[dict[str, Any]]:
    """
    Get the newest log records from the JSON log files, oldest first.

    :param min_level: Leave out records below this level.
    :param since: Leave out records from before this time. Needs a time zone, as the records are in UTC.
    :param limit: The maximum number of records, counted from the newest.
    :param update_id: Only the records of this X-Haven update.
    """
    records = [
        record
        for path in _get_log_paths_oldest_first(log_path)
        for record in _read_records(path)
        if logging.getLevelNamesMapping().get(record.get("level", ""), logging.NOTSET) >= min_level
        and (since is None or datetime.fromisoformat(record["timestamp"]) >= since)
        and (update_id is None or record.get("update_id") == update_id)
    ]
    return records[-limit:]


def _get_log_paths_oldest_first(log_path: Path) -> list[Path]:
    # RotatingFileHandler moves full files to gloomraven.jsonl.1, .2, ..., where a higher number is older
    backup_paths = [log_path.with_name(f"{log_path.name}.{n}") for n in range(CONFIG.log_backup_count, 0, -1)]
    return [path for path in [*backup_paths, log_path] if path.exists()]


def _read_records(path: Path) -> list[dict[str, Any]]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # A line cut off by a crash
    return records
