"""Локальные счётчики. Тексты запросов и IP-адреса здесь не хранятся."""

from contextlib import closing
from datetime import date, timedelta

import db

BRANCHES = ("words", "model", "rag", "refuse", "web")
LOCAL = ("words", "model", "rag", "refuse")


def init_stats(db_path):
    with closing(db.connect(db_path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS branch_stats (
                branch TEXT PRIMARY KEY, hits INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS searches_daily (
                day TEXT NOT NULL, branch TEXT NOT NULL, hits INTEGER NOT NULL,
                elapsed_ms REAL NOT NULL, corrected INTEGER NOT NULL,
                PRIMARY KEY (day, branch)
            );
            CREATE TABLE IF NOT EXISTS views_daily (
                day TEXT NOT NULL, card_id TEXT NOT NULL, views INTEGER NOT NULL,
                PRIMARY KEY (day, card_id)
            );
            CREATE TABLE IF NOT EXISTS feedback (
                card_id TEXT NOT NULL, voter TEXT NOT NULL, day TEXT NOT NULL,
                helpful INTEGER NOT NULL CHECK (helpful IN (0, 1)),
                PRIMARY KEY (card_id, voter)
            );
        """)
        conn.executemany("INSERT OR IGNORE INTO branch_stats VALUES (?, 0)",
                         [(name,) for name in BRANCHES])


def add_hit(db_path, branch, elapsed_ms=0, corrected=False):
    with closing(db.connect(db_path)) as conn, conn:
        # Старый /stats сохраняет свой набор из пяти счётчиков.
        conn.execute("UPDATE branch_stats SET hits = hits + 1 WHERE branch = ?", (branch,))
        conn.execute("""
            INSERT INTO searches_daily VALUES (?, ?, 1, ?, ?)
            ON CONFLICT(day, branch) DO UPDATE SET hits = hits + 1,
                elapsed_ms = elapsed_ms + excluded.elapsed_ms,
                corrected = corrected + excluded.corrected
        """, (date.today().isoformat(), branch, elapsed_ms, int(corrected)))


def reset_counts(db_path):
    with closing(db.connect(db_path)) as conn, conn:
        conn.execute("UPDATE branch_stats SET hits = 0")
        conn.execute("DELETE FROM searches_daily")


def read_counts(db_path):
    with closing(db.connect(db_path)) as conn:
        return dict(conn.execute("SELECT branch, hits FROM branch_stats"))


def open_card(db_path, card_id, voter):
    with closing(db.connect(db_path)) as conn, conn:
        conn.execute("""
            INSERT INTO views_daily VALUES (?, ?, 1)
            ON CONFLICT(day, card_id) DO UPDATE SET views = views + 1
        """, (date.today().isoformat(), card_id))
        row = conn.execute("SELECT helpful FROM feedback WHERE card_id=? AND voter=?",
                           (card_id, voter)).fetchone()
        return row[0] if row else None


def vote(db_path, card_id, voter, helpful):
    with closing(db.connect(db_path)) as conn, conn:
        if helpful is None:
            conn.execute("DELETE FROM feedback WHERE card_id=? AND voter=?", (card_id, voter))
        else:
            conn.execute("""
                INSERT INTO feedback VALUES (?, ?, ?, ?)
                ON CONFLICT(card_id, voter) DO UPDATE SET
                    helpful = excluded.helpful, day = excluded.day
                WHERE helpful != excluded.helpful
            """, (card_id, voter, date.today().isoformat(), helpful))


def card_totals(conn, since):
    # Черновики и снятые с публикации темы не должны попасть в отчёт.
    return conn.execute("""
        WITH views AS (
            SELECT card_id, SUM(views) AS opens FROM views_daily WHERE day >= ? GROUP BY card_id
        ), votes AS (
            SELECT card_id, SUM(helpful) AS yes, SUM(1-helpful) AS no
            FROM feedback WHERE day >= ? GROUP BY card_id
        )
        SELECT c.card_id, c.question, c.category, COALESCE(opens, 0) AS opens,
               COALESCE(yes, 0) AS yes, COALESCE(no, 0) AS no
        FROM cards c LEFT JOIN views USING(card_id) LEFT JOIN votes USING(card_id)
        WHERE c.status='проверено' AND (opens IS NOT NULL OR yes IS NOT NULL)
        ORDER BY opens DESC, no DESC, c.rank
    """, (since, since)).fetchall()


def percent(part, total):
    return round(100 * part / total) if total else None


def report(db_path, period):
    today = date.today()
    days = 30 if period == "30" else 7
    dates = [(today - timedelta(days=i)).isoformat() for i in reversed(range(days))]
    since = "" if period == "all" else dates[0]
    with closing(db.connect(db_path)) as conn:
        conn.execute("BEGIN")
        rows = conn.execute("SELECT * FROM searches_daily WHERE day >= ?", (since,)).fetchall()
        historical = dict(conn.execute("SELECT branch, hits FROM branch_stats"))
        cards = card_totals(conn, since)

    counts = dict.fromkeys((*BRANCHES, "charter"), 0)
    series = {d: 0 for d in dates}
    elapsed = corrected = 0
    for row in rows:
        counts[row["branch"]] += row["hits"]
        if row["day"] in series:
            series[row["day"]] += row["hits"]
        if row["branch"] in LOCAL:
            elapsed += row["elapsed_ms"]
            corrected += row["corrected"]
    timed = sum(counts[name] for name in LOCAL)
    undated = 0
    if period == "all":
        undated = sum(historical.values()) - sum(counts[name] for name in BRANCHES)
        counts.update(historical)
    local = sum(counts[name] for name in LOCAL)
    yes = sum(row["yes"] for row in cards)
    no = sum(row["no"] for row in cards)
    return dict(counts=counts, total=sum(counts.values()), local=local,
                refused=percent(counts["refuse"], local), corrected=corrected,
                timed=timed, average=round(elapsed / timed, 1) if timed else None,
                series=series, peak=max(series.values()) or 1, undated=undated,
                cards=cards, yes=yes, no=no, helpful=percent(yes, yes+no))
