"""
RAG 双层缓存：Cache → External RAG fallback
L1 Cache：内存 + 进程内（命中快答）
L2 External：调用外部 RAG 知识库 API
"""
import time
import hashlib
import json
from typing import Optional, Dict, List
from config.settings import EXTERNAL_RAG_URL, EXTERNAL_RAG_KEY
import httpx


class RAGCache:
    """双层 RAG 缓存
    L1: 内存 dict（命中极快，TTL 30min）
    L2: 进程内 persistent cache（TTL 24h，重启清空）
    L3: 外部 RAG API
    """

    def __init__(self):
        self.l1: Dict[str, dict] = {}  # {hash: {answer, ts}}
        self.l2: Dict[str, dict] = {}  # 同上，TTL 更长
        self.l1_ttl = 1800   # 30 min
        self.l2_ttl = 86400  # 24 h

    def _hash(self, query: str) -> str:
        return hashlib.md5(query.encode("utf-8")).hexdigest()

    def get(self, query: str) -> Optional[dict]:
        h = self._hash(query)
        now = time.time()
        # L1
        if h in self.l1 and now - self.l1[h]["ts"] < self.l1_ttl:
            self.l1[h]["hit"] = "L1"
            return self.l1[h]
        # L2
        if h in self.l2 and now - self.l2[h]["ts"] < self.l2_ttl:
            # 提到 L1
            self.l1[h] = self.l2[h]
            self.l1[h]["hit"] = "L2"
            return self.l2[h]
        return None

    def put(self, query: str, answer: str, sources: List[str] = None, level: str = "L3"):
        h = self._hash(query)
        item = {"query": query, "answer": answer, "sources": sources or [], "ts": time.time(), "hit": level}
        self.l2[h] = item
        self.l1[h] = item  # 写入即更新 L1

    async def external_query(self, query: str, top_k: int = 5) -> dict:
        """L3：调用外部 RAG 知识库 API（异步版）"""
        if not EXTERNAL_RAG_URL:
            return {"answer": "", "sources": [], "error": "EXTERNAL_RAG_URL 未配置"}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(
                    EXTERNAL_RAG_URL,
                    headers={"Authorization": f"Bearer {EXTERNAL_RAG_KEY}"},
                    json={"query": query, "top_k": top_k}
                )
                resp.raise_for_status()
                data = resp.json()
                return {
                    "answer": data.get("answer", ""),
                    "sources": data.get("sources", [])
                }
        except Exception as e:
            return {"answer": "", "sources": [], "error": str(e)}

    def external_query_sync(self, query: str, top_k: int = 5) -> dict:
        """L3：调用外部 RAG（同步版，给 graph.invoke 用）"""
        if not EXTERNAL_RAG_URL:
            return {"answer": "", "sources": [], "error": "EXTERNAL_RAG_URL 未配置"}
        try:
            with httpx.Client(timeout=15) as client:
                resp = client.post(
                    EXTERNAL_RAG_URL,
                    headers={"Authorization": f"Bearer {EXTERNAL_RAG_KEY}"},
                    json={"query": query, "top_k": top_k}
                )
                resp.raise_for_status()
                data = resp.json()
                return {
                    "answer": data.get("answer", ""),
                    "sources": data.get("sources", [])
                }
        except Exception as e:
            return {"answer": "", "sources": [], "error": str(e)}


_rag_instance = None
def get_rag_cache() -> RAGCache:
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = RAGCache()
    return _rag_instance