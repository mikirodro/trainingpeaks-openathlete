"""Qué se ha subido ya. Permite relanzar sin duplicar."""
import sqlite3


class State:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute("CREATE TABLE IF NOT EXISTS item (target TEXT, key TEXT, oa_id TEXT, "
                        "PRIMARY KEY (target, key))")

    def get(self, target, key):
        row = self.db.execute("SELECT oa_id FROM item WHERE target=? AND key=?", (target, key)).fetchone()
        return row[0] if row else None

    def put(self, target, key, oa_id=""):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO item VALUES (?,?,?)", (target, key, str(oa_id)))

    def claimed(self, target):
        return {row[0] for row in self.db.execute("SELECT oa_id FROM item WHERE target=?", (target,))}
