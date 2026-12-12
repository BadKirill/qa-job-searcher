import hashlib
import json
import os
from contextlib import closing
from pathlib import Path

from sqlalchemy import inspect, text

from qa_job_bot.pg_database import Database
from qa_job_bot.runtime_backup import inventory


def _json_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _table_digest(connection, schema, table):
    quote = connection.dialect.identifier_preparer.quote
    statement = text(
        'SELECT row_to_json(backup_row)::text COLLATE "C" AS row_json '
        f"FROM {quote(schema)}.{quote(table)} AS backup_row ORDER BY row_json"
    )
    digest = hashlib.sha256()
    count = 0
    with connection.execute(statement.execution_options(yield_per=32)) as result:
        for count, row in enumerate(result.scalars(), start=1):
            if count > 1:
                digest.update(b"\n")
            digest.update(row.encode())
    return {"count": count, "sha256": digest.hexdigest()}


def backup_digest(database: Database, data_dir: Path):
    with database.transaction() as connection:
        connection.execute(text("SET LOCAL work_mem = '4MB'"))
        tables = {
            table: _table_digest(connection, database.schema, table)
            for table in inspect(connection).get_table_names(schema=database.schema)
        }
    files = inventory(data_dir)
    return {
        "tables": len(tables),
        "rows": sum(table["count"] for table in tables.values()),
        "database_sha256": _json_digest(tables),
        "files": len(files),
        "files_sha256": _json_digest(files),
    }


def main():
    with closing(Database.from_env()) as database:
        digest = backup_digest(database, Path(os.environ["WEB_DATA_DIR"]))
        print(json.dumps(digest, sort_keys=True))


if __name__ == "__main__":
    main()
