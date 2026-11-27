"""Copy every table from the local SQLite file into the PostgreSQL database given by DATABASE_URL.

    python -m backend.migrate_sqlite_to_postgres              # uses storage/study_app.db -> DATABASE_URL
    python -m backend.migrate_sqlite_to_postgres --sqlite path/to/other.db

Row ids are preserved, so the per-user ChromaDB collections (named by user id) keep matching.
Existing rows in the target with the same primary key are skipped, so the script is safe to re-run.
Uploaded files and the vector index are not touched: they stay in STORAGE_DIR.
"""
from __future__ import annotations

import argparse
import logging
import sys

from sqlalchemy import create_engine, insert, select, text

from .config import settings
from .database import Base

log = logging.getLogger("gapfinder.migrate")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite", default=str(settings.DB_PATH), help="source SQLite file")
    args = parser.parse_args()

    if settings.uses_sqlite:
        sys.exit("DATABASE_URL is not set to a PostgreSQL URL; nothing to migrate to.")

    src = create_engine(f"sqlite:///{args.sqlite}")
    dst = create_engine(settings.sqlalchemy_url, connect_args={"prepare_threshold": None})
    Base.metadata.create_all(dst)

    copied: dict[str, int] = {}
    with src.connect() as s, dst.begin() as d:
        for table in Base.metadata.sorted_tables:  # parents before children (foreign keys)
            rows = [dict(r._mapping) for r in s.execute(select(table))]
            if not rows:
                copied[table.name] = 0
                continue
            existing = {r[0] for r in d.execute(select(table.c.id))} if "id" in table.c else set()
            new_rows = [r for r in rows if r.get("id") not in existing]
            if new_rows:
                d.execute(insert(table), new_rows)
            copied[table.name] = len(new_rows)
            if "id" in table.c:
                d.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), (SELECT COALESCE(MAX(id), 1) FROM {table.name}))"))
    for name, n in copied.items():
        log.info("%-18s %d new row(s)", name, n)
    log.info("Done. Target: %s", settings.database_label)


if __name__ == "__main__":
    main()
