"""Make a consistent backup of the SQLite database (safe while the app is running).

Uses SQLite's online backup API, so it is safe even with WAL mode and active writes.
Keeps the newest --keep backups and deletes older ones.

Usage (from the project root):
    python scripts/backup_db.py
    python scripts/backup_db.py --out-dir /backups --keep 30

In Docker:
    docker compose exec app python scripts/backup_db.py --out-dir /app/data/backups
"""

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", default="backups")
    parser.add_argument("--keep", type=int, default=14, help="number of backups to keep")
    args = parser.parse_args()

    url = get_settings().database_url
    if not url.startswith("sqlite:///"):
        print("Error: only SQLite databases are supported.", file=sys.stderr)
        return 1
    source_path = Path(url.removeprefix("sqlite:///"))
    if not source_path.exists():
        print(f"Error: database not found at {source_path}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"masala_markt-{datetime.now():%Y%m%d-%H%M%S}.db"

    src = sqlite3.connect(source_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    print(f"Backup written to {target.resolve()}")

    backups = sorted(out_dir.glob("masala_markt-*.db"), reverse=True)
    for old in backups[args.keep:]:
        old.unlink()
        print(f"Deleted old backup {old.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
