import re
import sqlite3
from contextlib import contextmanager

from config import DB_PATH


@contextmanager
def connect_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def get_user_settings(user_id: int) -> dict:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT rating, year, movies_only FROM user_settings "
            "WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        return {}
    settings = {"movies_only": bool(row[2])}
    for key, value in zip(("rating", "year"), row[:2]):
        if value is not None:
            settings[key] = value
    return settings


def save_user_settings(user_id: int, settings: dict):
    for key, minimum, maximum in (("rating", 0, 10), ("year", 1800, 9999)):
        value = settings.get(key)
        if value is None or (key == "year" and value == ""):
            continue
        if not isinstance(value, str) or not re.fullmatch(
            r"\d+(?:\.\d+)?-\d+(?:\.\d+)?", value
        ):
            raise ValueError("Некорректный диапазон фильтра")
        low, high = map(float, value.split("-"))
        if not minimum <= low <= high <= maximum:
            raise ValueError("Диапазон фильтра вне допустимых границ")
    movies_only = settings.get("movies_only", False)
    if type(movies_only) is not bool:
        raise ValueError("Режим фильмов должен быть логическим значением")
    with connect_db() as conn:
        conn.execute(
            """
            INSERT INTO user_settings (user_id, rating, year, movies_only)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                rating = excluded.rating, year = excluded.year,
                movies_only = excluded.movies_only
        """,
            (
                user_id,
                settings.get("rating"),
                settings.get("year"),
                int(movies_only),
            ),
        )


def clear_user_settings(user_id: int):
    with connect_db() as conn:
        conn.execute("DELETE FROM user_settings WHERE user_id = ?", (user_id,))


def init_db():
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                rating TEXT,
                year TEXT,
                movies_only INTEGER NOT NULL DEFAULT 0
                    CHECK (movies_only IN (0, 1))
            )
        """)
