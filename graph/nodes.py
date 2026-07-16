"""
9 泳道对应核心节点（StateGraph）
对应 skillbuddy_flow.html 的 9 条泳道。
"""
import json
import time
import logging
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langgraph.runtime import Runtime
from graph.state import SkillBuddyState
from tools.auth import verify_token, get_hot_questions
from memory.long_term import get_long_term_memory
from memory.rag_cache import get_rag_cache
from persona.recognizer import recognize_persona
from persona.souls import get_soul, render_soul_prompt
from config.settings import LOOP_MAX_STEPS

logger = logging.getLogger("skillbuddy.nodes")


# ============== 节点 1: 鉴权 ==============
def node_auth(state: SkillBuddyState) -> dict:
    """泳道 ② 鉴权/历史 - 解析 token"""
    info = verify_token(state.get("token", ""))
    if not info:
        return {
            "messages": [AIMessage(content="Token 无效或已过期，请重新登录。")],
            "needs_human": False,
        }
    return {
        "user_id": info["user_id"],
        "role": info.get("role", "user"),
    }


# ============== 节点 2: 加载历史 ==============
def node_load_history(state: SkillBuddyState) -> dict:
    """泳道 ② 加载历史 persona/emotion（短期 SqliteSaver 已自动注入 messages）"""
    user_id = state.get("user_id")
    if not user_id:
        return {}
    store = get_long_term_memory()
    lt = store.get(user_id) or {}
    return {
        "persona": lt.get("persona", {}),
        "emotion": lt.get("emotion"),
    }


# ============== 节点 3: 问题推荐 ==============
def node_recommend_questions(state: SkillBuddyState) -> dict:
    """泳道 ③ 问题推荐 - 取 3 条热门问题"""
    hot = json.loads(get_hot_questions.invoke({"limit": 3}))
    return {"hot_questions": hot}


# ============== 节点 4: RAG 快速检索 ==============
def node_rag_lookup(state: SkillBuddyState) -> dict:
    """泳道 ④ RAG 双层缓存 - 先查 L1/L2 cache，未命中转 L3 外部（同步版）"""
    msgs = state["messages"]
    if not msgs:
        return {"rag_hits": []}

    last_user = next((m for m in reversed(msgs) if m.type == "human"), None)
    if not last_user:
        return {"rag_hits": []}

    query = last_user.content
    cache = get_rag_cache()
    hit = cache.get(query)
    if hit:
        return {"rag_hits": [{**hit, "query": query}]}

    # L3 外部 RAG（同步 httpx）
    try:
        import httpx
        ext = cache.external_query_sync(query)
        if ext.get("answer"):
            cache.put(query, ext["answer"], ext["sources"], level="L3")
            return {"rag_hits": [{"query": query, **ext, "hit_level": "L3"}]}
    except Exception as e:
        logger.warning(f"RAG L3 query failed: {e}")

    return {"rag_hits": []}


# ============== 节点 5: 情绪感知 ==============
def node_emotion_detect(state: SkillBuddyState) -> dict:
    """泳道 ⑤ 情绪感知 - 2-3 轮累计，写入长期记忆（TTL 1h）"""
    from tools.emotion import detect_emotion_sync

    msgs = state["messages"]
    human_msgs = [m.content for m in msgs if m.type == "human"]
    if len(human_msgs) < 2:
        return {}  # 不到 2 轮不判

    last_text = human_msgs[-1]
    user_id = state.get("user_id", "")
    emo = detect_emotion_sync(last_text, user_id=user_id)

    needs_human = emo["emotion"] == "frustrated" and emo.get("confidence", 0) > 0.6
    return {"emotion": emo, "needs_human": needs_human}


# ============== 节点 6: Agent 决策 ==============
def build_agent_node():
    """泳道 ⑥ 人机协作 - ReAct Agent"""
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from config.settings import (
        LLM_MAIN, LLM_FAST, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL,
        DASHSCOPE_API_KEY, DASHSCOPE_BASE_URL,
    )
    from tools import ALL_TOOLS
    from middleware import ALL_MIDDLEWARES
    from memory.short_term import get_short_term_memory

    # 无 API Key 时降级到 FakeChatModel（仅用于测试/CI）
    if not LLM_API_KEY or LLM_API_KEY == "test-key":
        llm = GenericFakeChatModel(messages=iter([
            AIMessage(content="（测试模式）我帮你处理一下～"),
            AIMessage(content="好的，已记录。"),
            AIMessage(content="需要转人工吗？"),
        ]))
    else:
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            model=LLM_MODEL,
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
            temperature=0.7,
        )

    checkpointer = get_short_term_memory()

    agent = create_agent(
        model=llm,
        tools=ALL_TOOLS,
        middleware=ALL_MIDDLEWARES,
        checkpointer=checkpointer,
        name="skillbuddy",
    )
    return agent


# ============== 节点 7: 转人工 ==============
def node_escalate(state: SkillBuddyState) -> dict:
    """泳道 ⑥ 转人工 - 生成工单"""
    from tools.rag_tool import escalate_to_human
    msgs = state["messages"]
    last_q = next((m.content for m in reversed(msgs) if m.type == "human"), "")
    reason = state.get("emotion", {}).get("emotion", "manual") if state.get("emotion") else "manual"
    ticket_raw = escalate_to_human.invoke({
        "user_id": state.get("user_id", "anon"),
        "question": last_q,
        "reason": reason,
    })
    ticket = json.loads(ticket_raw)
    return {
        "messages": [AIMessage(
            content=f"已帮你创建工单 {ticket['ticket_id']}，人工客服会在 5 分钟内联系你，请稍候～"
        )]
    }


# ============== 节点 8: 兜底回复 ==============
def node_fallback(state: SkillBuddyState) -> dict:
    """泳道 ⑨ 兜底 - 都没命中时给一个温暖兜底"""
    return {
        "messages": [AIMessage(
            content="这个问题我暂时没找到准确答案，要不咱们换个问法试试？或者直接转人工，我帮你拉工单~"
        )]
    }