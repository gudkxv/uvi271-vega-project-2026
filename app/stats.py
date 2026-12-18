# Счётчики четырёх веток поиска. Лежат в той же базе, что и карточки.

import db

BRANCHES = ["words", "model", "rag", "refuse"]


def init_stats(db_path):
    connection = db.connect(db_path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS branch_stats (
            branch TEXT PRIMARY KEY,
            hits INTEGER NOT NULL
        )
        """
    )
    for branch in BRANCHES:
        connection.execute(
            "INSERT OR IGNORE INTO branch_stats (branch, hits) VALUES (?, 0)",
            (branch,),
        )
    connection.commit()
    connection.close()


def add_hit(db_path, branch):
    connection = db.connect(db_path)
    connection.execute(
        "UPDATE branch_stats SET hits = hits + 1 WHERE branch = ?",
        (branch,),
    )
    connection.commit()
    connection.close()


def reset_counts(db_path):
    connection = db.connect(db_path)
    connection.execute("UPDATE branch_stats SET hits = 0")
    connection.commit()
    connection.close()


def read_counts(db_path):
    connection = db.connect(db_path)
    rows = connection.execute("SELECT branch, hits FROM branch_stats").fetchall()
    connection.close()

    counts = {}
    for branch in BRANCHES:
        counts[branch] = 0
    for row in rows:
        counts[row["branch"]] = row["hits"]
    return counts
