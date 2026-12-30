import os
import sqlite3
from types import SimpleNamespace

import pytest

from oscar_mcp.database import OscarDatabase


@pytest.mark.skipif(os.name != "posix", reason="POSIX snapshot")
def test_snapshot_is_read_only(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    connect = sqlite3.connect
    con = connect(path)
    con.execute("CREATE TABLE example(x)")
    con.close()

    def restricted(url, **kwargs):
        if "immutable" not in url:
            error = sqlite3.OperationalError("read-only environment")
            error.sqlite_errorcode = sqlite3.SQLITE_CANTOPEN
            raise error
        return connect(url, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", restricted)
    db = OscarDatabase(SimpleNamespace(db_path=path))
    assert db.query("SELECT * FROM example") == []
    with pytest.raises(sqlite3.OperationalError):
        db.connection.execute("DELETE FROM example")
    with connect(path) as writer:
        writer.execute("INSERT INTO example VALUES (1)")
    writer.close()
    assert len(db.query("SELECT * FROM example")) == 1
    (tmp_path / "test.db-wal").touch()
    with pytest.raises(RuntimeError, match="Close OSCAR"):
        db.query("SELECT * FROM example")
