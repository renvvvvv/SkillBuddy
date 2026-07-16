"""
长期记忆：SqliteStore（实际是 InMemoryStore 的 SQLite 包装）
仅存储：用户 profile + 情绪状态 + persona。轻量化。
"""
import sqlite3
import json
import time
from typing import Optional, Dict, Any
from config.settings import SQLITE_PATH, EMBED_MODEL, EMBED_DIM, EMOTION_TTL_HOURS


class LightweightStore:
    """极简长期存储：避免 InMemoryStore 依赖，标准版轻量化。
    存储字段：profile (json), emotion (json+ttl), persona (json)
    """
    def __init__(self, path: str = None):
        self.path = path or SQLITE_PATH
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS long_term (
                user_id TEXT PRIMARY KEY,
                profile TEXT,
                emotion TEXT,
                emotion_ts REAL,
                persona TEXT,
                updated_at REAL
            )
        """)
        conn.commit()
        conn.close()

    def _read_row(self, conn, user_id: str):
        """读取原始行（含过期 emotion）"""
        return conn.execute(
            "SELECT profile, emotion, emotion_ts, persona FROM long_term WHERE user_id=?",
            (user_id,),
        ).fetchone()

    def get(self, user_id: str) -> Optional[Dict[str, Any]]:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        row = self._read_row(conn, user_id)
        if not row:
            conn.close()
            return None

        profile = json.loads(row[0]) if row[0] else {}
        emotion = json.loads(row[1]) if row[1] else None
        persona = json.loads(row[3]) if row[3] else {}

        # 情绪 TTL 检查 + 过期自动从 DB 清掉
        if emotion and row[2]:
            if time.time() - row[2] > EMOTION_TTL_HOURS * 3600:
                conn.execute(
                    "UPDATE long_term SET emotion=NULL, emotion_ts=NULL WHERE user_id=?",
                    (user_id,),
                )
                conn.commit()
                emotion = None

        conn.close()
        return {"profile": profile, "emotion": emotion, "persona": persona}

    def put_profile(self, user_id: str, profile: Dict):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        # 保留已有 emotion/persona
        row = self._read_row(conn, user_id)
        emotion_json = json.dumps(json.loads(row[1]), ensure_ascii=False) if row and row[1] else None
        emotion_ts = row[2] if row else None
        persona_json = row[3] if row and row[3] else None
        conn.execute(
            "INSERT OR REPLACE INTO long_term (user_id, profile, emotion, emotion_ts, persona, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, json.dumps(profile, ensure_ascii=False), emotion_json, emotion_ts, persona_json, time.time()),
        )
        conn.commit()
        conn.close()

    def put_emotion(self, user_id: str, emotion: Dict):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        row = self._read_row(conn, user_id)
        profile_json = row[0] if row and row[0] else None
        persona_json = row[3] if row and row[3] else None
        conn.execute(
            "INSERT OR REPLACE INTO long_term (user_id, profile, emotion, emotion_ts, persona, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, profile_json, json.dumps(emotion, ensure_ascii=False), time.time(), persona_json, time.time()),
        )
        conn.commit()
        conn.close()

    def put_persona(self, user_id: str, persona: Dict):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        row = self._read_row(conn, user_id)
        profile_json = row[0] if row and row[0] else None
        emotion_json = json.dumps(json.loads(row[1]), ensure_ascii=False) if row and row[1] else None
        emotion_ts = row[2] if row else None
        conn.execute(
            "INSERT OR REPLACE INTO long_term (user_id, profile, emotion, emotion_ts, persona, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, profile_json, emotion_json, emotion_ts, json.dumps(persona, ensure_ascii=False), time.time()),
        )
        conn.commit()
        conn.close()


_store_instance = None
def get_long_term_memory() -> LightweightStore:
    global _store_instance
    if _store_instance is None:
        _store_instance = LightweightStore()
    return _store_instance