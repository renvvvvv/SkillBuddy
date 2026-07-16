"""Memory 单元测试（短期/长期/RAG 缓存）"""
import time
import pytest


class TestLongTermStore:
    def test_get_nonexistent(self, fresh_store):
        assert fresh_store.get("ghost") is None

    def test_put_and_get_profile(self, fresh_store):
        fresh_store.put_profile("u1", {"name": "alice", "role": "developer"})
        lt = fresh_store.get("u1")
        assert lt["profile"]["name"] == "alice"
        assert lt["emotion"] is None

    def test_put_emotion_persists(self, fresh_store):
        fresh_store.put_emotion("u2", {"emotion": "frustrated", "confidence": 0.8})
        lt = fresh_store.get("u2")
        assert lt["emotion"]["emotion"] == "frustrated"

    def test_emotion_ttl_expires(self, fresh_store, monkeypatch):
        """情绪 TTL=1h 后应自动清空"""
        fresh_store.put_emotion("u3", {"emotion": "urgent", "confidence": 0.9})
        # 手动把 emotion_ts 改成 2 小时前
        import sqlite3, json
        conn = sqlite3.connect(fresh_store.path, check_same_thread=False)
        old_ts = time.time() - 7200
        conn.execute(
            "UPDATE long_term SET emotion_ts=? WHERE user_id=?",
            (old_ts, "u3"),
        )
        conn.commit()
        conn.close()

        lt = fresh_store.get("u3")
        assert lt["emotion"] is None

    def test_put_profile_preserves_emotion(self, fresh_store):
        """Bug 修复验证：put_profile 不应抹掉 emotion"""
        fresh_store.put_emotion("u4", {"emotion": "happy", "confidence": 0.7})
        fresh_store.put_profile("u4", {"name": "bob"})

        lt = fresh_store.get("u4")
        assert lt["profile"]["name"] == "bob"
        assert lt["emotion"]["emotion"] == "happy"  # 关键断言

    def test_put_emotion_preserves_profile(self, fresh_store):
        fresh_store.put_profile("u5", {"name": "carol"})
        fresh_store.put_emotion("u5", {"emotion": "neutral", "confidence": 0.5})

        lt = fresh_store.get("u5")
        assert lt["profile"]["name"] == "carol"
        assert lt["emotion"]["emotion"] == "neutral"

    def test_put_persona_preserves_others(self, fresh_store):
        fresh_store.put_profile("u6", {"name": "dave"})
        fresh_store.put_emotion("u6", {"emotion": "confused", "confidence": 0.6})
        fresh_store.put_persona("u6", {"role": "developer", "language": "zh", "style": "detailed"})

        lt = fresh_store.get("u6")
        assert lt["persona"]["role"] == "developer"
        assert lt["profile"]["name"] == "dave"
        assert lt["emotion"]["emotion"] == "confused"


class TestRAGCache:
    def test_miss_on_empty(self, fresh_rag):
        assert fresh_rag.get("anything") is None

    def test_put_and_get_l1(self, fresh_rag):
        fresh_rag.put("q1", "a1", ["src1"], level="L3")
        hit = fresh_rag.get("q1")
        assert hit["answer"] == "a1"
        assert hit["hit"] == "L1"  # L1 优先命中

    def test_different_query_different_hash(self, fresh_rag):
        fresh_rag.put("qA", "ansA")
        assert fresh_rag.get("qB") is None

    @pytest.mark.asyncio
    async def test_external_query_no_url(self, fresh_rag, monkeypatch):
        """未配置 URL 时返回 error"""
        from config.settings import EXTERNAL_RAG_URL
        monkeypatch.setattr("config.settings.EXTERNAL_RAG_URL", "")
        result = await fresh_rag.external_query("test")
        assert result["answer"] == ""
        assert "error" in result