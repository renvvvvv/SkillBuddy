"""
Tools: RAG 双层检索 + 外部搜索 + 工单
"""
import json
from langchain_core.tools import tool
from memory.rag_cache import get_rag_cache
from config.settings import WEB_SEARCH_URL, WEB_SEARCH_KEY, HUMAN_TICKET_URL


@tool
async def rag_query(query: str) -> str:
    """SkillBuddy 知识库检索（RAG 双层缓存 → 外部 API）。
    入参：query 用户问题。
    返回：JSON 字符串，含 answer / sources / hit_level。
    """
    cache = get_rag_cache()

    # L1/L2 缓存命中
    hit = cache.get(query)
    if hit:
        return json.dumps({
            "answer": hit["answer"],
            "sources": hit["sources"],
            "hit_level": hit["hit"],
        }, ensure_ascii=False)

    # L3 外部 RAG
    result = await cache.external_query(query)
    if result.get("answer"):
        cache.put(query, result["answer"], result["sources"], level="L3")
    return json.dumps({
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "hit_level": "L3" if result.get("answer") else "miss",
        "error": result.get("error", "")
    }, ensure_ascii=False)


@tool
async def web_search(query: str) -> str:
    """外部网络搜索（RAG 不满足时的兜底）。
    入参：query 搜索词。
    返回：JSON 字符串，搜索结果列表。
    """
    import httpx
    if not WEB_SEARCH_KEY:
        return json.dumps({"error": "WEB_SEARCH_KEY 未配置", "results": []}, ensure_ascii=False)
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                WEB_SEARCH_URL,
                json={"api_key": WEB_SEARCH_KEY, "query": query, "max_results": 5}
            )
            resp.raise_for_status()
            return json.dumps(resp.json(), ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "results": []}, ensure_ascii=False)


@tool
def escalate_to_human(user_id: str, question: str, reason: str) -> str:
    """转人工坐席（生成工单）。
    入参：user_id / question / reason。
    返回：JSON 字符串，含 ticket_id。
    """
    import uuid
    ticket_id = f"TKT-{uuid.uuid4().hex[:8].upper()}"
    # v1.0.0：仅生成本地工单记录，v2.0.0 对接 HUMAN_TICKET_URL
    record = {
        "ticket_id": ticket_id,
        "user_id": user_id,
        "question": question,
        "reason": reason,
        "status": "pending",
    }
    # TODO: 写入 data/tickets.jsonl
    return json.dumps(record, ensure_ascii=False)