"""SQLite 数据访问层：只使用 Python 标准库 sqlite3。"""
import json
import os
import sqlite3
from datetime import datetime

from flask import current_app, g

from config import DATABASE


def get_db():
    """当前请求内复用一个连接。"""
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    """建表；重复调用安全。"""
    os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
    conn = sqlite3.connect(DATABASE)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS analyses (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            filename        TEXT NOT NULL,
            file_path       TEXT NOT NULL,
            resume_text     TEXT NOT NULL,
            job_description TEXT NOT NULL DEFAULT '',
            score           INTEGER,
            summary         TEXT NOT NULL DEFAULT '',
            strengths       TEXT NOT NULL DEFAULT '[]',
            weaknesses      TEXT NOT NULL DEFAULT '[]',
            suggestions     TEXT NOT NULL DEFAULT '[]',
            raw_response    TEXT NOT NULL DEFAULT '',
            mode            TEXT NOT NULL DEFAULT 'llm',
            created_at      TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE INDEX IF NOT EXISTS idx_analyses_user_time
            ON analyses (user_id, created_at DESC);
        """
    )
    conn.commit()
    conn.close()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------- 用户 ----------------

def create_user(username, password_hash):
    """返回新用户 id；用户名重复时返回 None。"""
    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, _now()),
        )
        db.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get_user_by_username(username):
    return get_db().execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()


def get_user_by_id(user_id):
    return get_db().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()


# ---------------- 分析结果 ----------------

def save_analysis(user_id, filename, file_path, resume_text, job_description, result):
    """把一次分析完整落库。result 为 llm.py 返回的标准化字典。"""
    db = get_db()
    cur = db.execute(
        """
        INSERT INTO analyses
            (user_id, filename, file_path, resume_text, job_description,
             score, summary, strengths, weaknesses, suggestions,
             raw_response, mode, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            filename,
            file_path,
            resume_text,
            job_description,
            result.get("score"),
            result.get("summary", ""),
            json.dumps(result.get("strengths", []), ensure_ascii=False),
            json.dumps(result.get("weaknesses", []), ensure_ascii=False),
            json.dumps(result.get("suggestions", []), ensure_ascii=False),
            result.get("raw_response", ""),
            result.get("mode", "llm"),
            _now(),
        ),
    )
    db.commit()
    return cur.lastrowid


def row_to_dict(row):
    if row is None:
        return None
    data = dict(row)
    for key in ("strengths", "weaknesses", "suggestions"):
        try:
            data[key] = json.loads(data.get(key) or "[]")
        except (ValueError, TypeError):
            data[key] = []
    return data


def list_analyses(user_id):
    rows = get_db().execute(
        """
        SELECT id, filename, score, summary, mode, created_at
        FROM analyses WHERE user_id = ? ORDER BY created_at DESC, id DESC
        """,
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_analysis(analysis_id, user_id):
    """按 id + user_id 查询，天然隔离不同用户的数据。"""
    row = get_db().execute(
        "SELECT * FROM analyses WHERE id = ? AND user_id = ?",
        (analysis_id, user_id),
    ).fetchone()
    return row_to_dict(row)
