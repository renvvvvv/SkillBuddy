"""
Tools: 用户反馈收集（轻量结构化）
"""
import json
import time
import sqlite3
from langchain_core.tools import tool
from config.settings import SQLITE_PATH


def _init_feedback_db():
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            thread_id TEXT,
            rating INTEGER,
            comment TEXT,
            ts REAL
        )
    """)
    conn.commit()
    conn.close()


_init_feedback_db()


@tool
def submit_feedback(user_id: str, thread_id: str, rating: int, comment: str = "") -> str:
    """提交对话反馈评分。
    入参：user_id / thread_id / rating（1-5 分）/ comment。
    返回：JSON 字符串，状态信息。
    """
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    conn.execute(
        "INSERT INTO feedback (user_id, thread_id, rating, comment, ts) VALUES (?, ?, ?, ?, ?)",
        (user_id, thread_id, rating, comment, time.time())
    )
    conn.commit()
    conn.close()
    return json.dumps({"status": "ok", "rating": rating}, ensure_ascii=False)