import sqlite3
from contextlib import closing
from pathlib import Path


def load_profile(path: Path) -> dict[str, str | int] | None:
    if not path.exists():
        return None
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        row = db.execute(
            "SELECT nickname, favorite_id FROM profile WHERE id = 1"
        ).fetchone()
    if row is None:
        return None
    return {"nickname": row[0], "favorite_id": row[1]}


def save_profile(path: Path, nickname: str, favorite_id: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                nickname TEXT NOT NULL,
                favorite_id INTEGER NOT NULL
            )
        """)
        db.execute(
            """
            INSERT INTO profile (id, nickname, favorite_id) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET nickname = excluded.nickname,
                favorite_id = excluded.favorite_id
        """,
            (nickname, favorite_id),
        )
        db.commit()
