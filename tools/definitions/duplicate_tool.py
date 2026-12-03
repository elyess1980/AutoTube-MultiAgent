"""Has this topic (same words, ignoring case and punctuation) been used already?"""

import sqlite3

from database.db import topic_key


def check_duplicate(conn: sqlite3.Connection, topic: str) -> bool:
    row = conn.execute("SELECT 1 FROM videos WHERE topic_key = ?", (topic_key(topic),)).fetchone()
    return row is not None
