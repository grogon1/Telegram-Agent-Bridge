"""Local SQLite notification queue (single consumer, at-least-once delivery)."""
from pathlib import Path
import sqlite3
import time

class Outbox:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not path.exists():
            path.touch(mode=0o600, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY, message TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value INTEGER NOT NULL)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def add(self, text: str):
        if not text.strip() or len(text) > 3500:
            raise ValueError("notification must contain 1–3500 characters")
        with self.connect() as db:
            cur = db.execute("INSERT INTO queue(message,due) VALUES (?,?)", (text, time.time()))
            return cur.lastrowid

    def next(self):
        with self.connect() as db:
            return db.execute("SELECT id,message,attempts FROM queue WHERE due <= ? ORDER BY id LIMIT 1", (time.time(),)).fetchone()

    def ack(self, item):
        with self.connect() as db:
            db.execute("DELETE FROM queue WHERE id=?", (item,))

    def retry(self, item, attempts):
        with self.connect() as db:
            db.execute("UPDATE queue SET attempts=?,due=? WHERE id=?", (attempts + 1, time.time() + min(600, 2 ** min(attempts + 1, 10)), item))

    def offset(self):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='offset'").fetchone()
            return row[0] if row else 0

    def save_offset(self, value):
        with self.connect() as db:
            db.execute("INSERT INTO settings(key,value) VALUES ('offset',?) ON CONFLICT(key) DO UPDATE SET value=MAX(value,excluded.value)", (value,))
