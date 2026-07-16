"""
Self-Summary 自总结（Loop Engineering L6）
4 个 cron 节点：
- 5min: 增量摘要（近 5 分钟会话）
- daily 02:00: 日报（每日 02:00 跑）
- weekly Mon 03:00: 周报（趋势分析）
- monthly 1st 04:00: 月报（季度策略）
"""
import time
import json
import sqlite3
from pathlib import Path
from collections import Counter
from config.settings import SQLITE_PATH, LOG_DIR


def _now_ts():
    return int(time.time())


def _read_recent_threads(since_ts: float) -> list:
    """从 SqliteSaver 读取指定时间戳之后的所有 thread（轻量版）"""
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    try:
        # 先确保 SqliteSaver 表存在（懒初始化）
        conn.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints ("
            "thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, "
            "parent_ts REAL, PRIMARY KEY (thread_id, ts))"
        )
        conn.commit()
        rows = conn.execute(
            "SELECT DISTINCT thread_id, MAX(ts) FROM checkpoints WHERE ts > ? GROUP BY thread_id",
            (since_ts,)
        ).fetchall()
        return [{"thread_id": r[0], "last_ts": r[1]} for r in rows]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def _read_feedback(since_ts: float) -> list:
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    try:
        rows = conn.execute(
            "SELECT user_id, rating, comment, ts FROM feedback WHERE ts > ?", (since_ts,)
        ).fetchall()
        return [{"user_id": r[0], "rating": r[1], "comment": r[2], "ts": r[3]} for r in rows]
    finally:
        conn.close()


def summary_5min() -> dict:
    """Cron 1：5min 增量摘要"""
    since = _now_ts() - 300
    threads = _read_recent_threads(since)
    return {
        "type": "5min",
        "window_s": 300,
        "active_threads": len(threads),
        "threads": threads[:20],
    }


def summary_daily() -> dict:
    """Cron 2：每日 02:00 日报"""
    since = _now_ts() - 86400
    threads = _read_recent_threads(since)
    feedback = _read_feedback(since)
    avg_rating = sum(f["rating"] for f in feedback) / len(feedback) if feedback else 0
    return {
        "type": "daily",
        "window_s": 86400,
        "active_threads": len(threads),
        "feedback_count": len(feedback),
        "avg_rating": round(avg_rating, 2),
        "low_rating_comments": [f for f in feedback if f["rating"] <= 2][:10],
    }


def summary_weekly() -> dict:
    """Cron 3：每周一 03:00 周报（趋势分析）"""
    since = _now_ts() - 7 * 86400
    feedback = _read_feedback(since)
    rating_dist = Counter(f["rating"] for f in feedback)
    return {
        "type": "weekly",
        "window_s": 7 * 86400,
        "feedback_total": len(feedback),
        "rating_distribution": dict(rating_dist),
        "trend": "stable",  # v1.0.0 简化
    }


def summary_monthly() -> dict:
    """Cron 4：每月 1 号 04:00 月报（季度策略）"""
    since = _now_ts() - 30 * 86400
    threads = _read_recent_threads(since)
    feedback = _read_feedback(since)
    return {
        "type": "monthly",
        "window_s": 30 * 86400,
        "active_threads": len(threads),
        "feedback_total": len(feedback),
        "action_items": [
            "检查 L1/L2 缓存命中率，若 < 50% 调整预热策略",
            "复盘 frustrated 工单占比，若 > 10% 升级 soul_injector",
        ],
    }


def save_summary(summary: dict):
    """落盘到 logs/summary.jsonl"""
    out = LOG_DIR / "summary.jsonl"
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")


def run_all():
    """一次性跑完 4 个（用于测试 / 手动触发）"""
    for fn in (summary_5min, summary_daily, summary_weekly, summary_monthly):
        s = fn()
        save_summary(s)
        print(f"[{s['type']}] {json.dumps(s, ensure_ascii=False)}")