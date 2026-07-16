"""
短期记忆：SqliteSaver
用于保存单次会话（thread）的完整消息列表，支持失败恢复。
"""
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver
from config.settings import SQLITE_PATH

def get_short_term_memory() -> SqliteSaver:
    """返回 SqliteSaver 实例（短期记忆）"""
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    return SqliteSaver(conn)