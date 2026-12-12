import hashlib
import json
import runpy

from sqlalchemy import event, inspect, text

from qa_job_bot import backup_digest, runtime_backup


def reference_digest(database, data_dir):
    tables = {}
    with database.transaction() as connection:
        quote = connection.dialect.identifier_preparer.quote
        for table in sorted(inspect(connection).get_table_names(schema=database.schema)):
            query = f"SELECT row_to_json(r)::text FROM {quote(database.schema)}.{quote(table)} r"
            rows = connection.execute(text(query)).scalars().all()
            tables[table] = {
                "count": len(rows),
                "sha256": hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest(),
            }
    files = runtime_backup.inventory(data_dir)
    return {
        "tables": len(tables),
        "rows": sum(item["count"] for item in tables.values()),
        "database_sha256": hashlib.sha256(json.dumps(tables, sort_keys=True).encode()).hexdigest(),
        "files": len(files),
        "files_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
    }


def test_backup_digest_matches_reference_across_cursor_batches(pg_database, tmp_path):
    values = ["Я", "Z", "a", "é", "😀", '"quoted" with \\ and\na newline'] * 13
    with pg_database.transaction() as connection:
        connection.execute(text('CREATE TABLE "Synthetic rows" (value text)'))
        connection.execute(text('CREATE TABLE "Empty rows" (value text)'))
        connection.execute(
            text('INSERT INTO "Synthetic rows" VALUES (:value)'),
            [{"value": value} for value in values],
        )
    nested = tmp_path / "synthetic"
    nested.mkdir()
    (nested / "данные.txt").write_text("synthetic file", encoding="utf-8")
    expected = reference_digest(pg_database, tmp_path)
    cursor_names = []

    def record_cursor(_connection, cursor, statement, _parameters, _context, _executemany):
        if "row_to_json(" in statement.lower():
            cursor_names.append(getattr(cursor, "name", None))

    event.listen(pg_database.engine, "before_cursor_execute", record_cursor)
    try:
        assert backup_digest.backup_digest(pg_database, tmp_path) == expected
    finally:
        event.remove(pg_database.engine, "before_cursor_execute", record_cursor)
    assert len(cursor_names) == expected["tables"]
    assert all(cursor_names)


def test_backup_digest_script_prints_the_same_report(pg_database, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", pg_database.engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("DATABASE_SCHEMA", pg_database.schema)
    monkeypatch.setenv("WEB_DATA_DIR", str(tmp_path))
    runpy.run_path(backup_digest.__file__, run_name="__main__")
    assert json.loads(capsys.readouterr().out) == reference_digest(pg_database, tmp_path)
