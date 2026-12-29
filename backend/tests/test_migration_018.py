"""Migration 018 only adds an empty column: up, removed by hand, and up again, with the old data untouched."""
from test_migration_010 import query, schema, url  # noqa: F401

from app import db

NEW = "018_close_company.sql"
UNDO = db.MIGRATIONS / "rollback" / "018_remove.sql"


def test_up_down_and_up_again(url, monkeypatch, tmp_path):  # noqa: F811
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name < NEW:
            (tmp_path / f.name).write_bytes(f.read_bytes())
    text = (db.MIGRATIONS / NEW).read_bytes()
    monkeypatch.setattr(db, "MIGRATIONS", tmp_path)
    db.migrate(url)
    before = schema(url)
    (tmp_path / NEW).write_bytes(text)
    assert db.migrate(url) == [NEW] and db.migrate(url) == []
    up = schema(url)
    query(url, UNDO.read_text(encoding="utf8"))
    assert schema(url) == before != up
    assert db.migrate(url) == [NEW] and schema(url) == up
