"""
SkillBuddy 主图：Harness 9 泳道编排
入口：用户输入 → 鉴权 → 历史 → 推荐 → RAG → 情绪 → Agent → (转人工 | END)
"""
from langgraph.graph import StateGraph, START, END
from graph.state import SkillBuddyState
from graph.nodes import (
    node_auth, node_load_history, node_recommend_questions,
    node_rag_lookup, node_emotion_detect, node_escalate, node_fallback,
    build_agent_node,
)


def should_escalate(state: SkillBuddyState) -> str:
    """判断是否转人工"""
    return "escalate" if state.get("needs_human") else "agent"


def build_graph():
    builder = StateGraph(SkillBuddyState)

    # 节点
    builder.add_node("auth", node_auth)
    builder.add_node("load_history", node_load_history)
    builder.add_node("recommend", node_recommend_questions)
    builder.add_node("rag_lookup", node_rag_lookup)
    builder.add_node("emotion_detect", node_emotion_detect)
    builder.add_node("agent", build_agent_node())  # ReAct Agent
    builder.add_node("escalate", node_escalate)
    builder.add_node("fallback", node_fallback)

    # 边：START → auth → load_history → recommend → rag → emotion → (escalate | agent)
    builder.add_edge(START, "auth")
    builder.add_edge("auth", "load_history")
    builder.add_edge("load_history", "recommend")
    builder.add_edge("recommend", "rag_lookup")
    builder.add_edge("rag_lookup", "emotion_detect")

    # 条件边：情绪触发转人工
    builder.add_conditional_edges(
        "emotion_detect",
        should_escalate,
        {"escalate": "escalate", "agent": "agent"},
    )

    builder.add_edge("escalate", END)
    builder.add_edge("agent", END)
    builder.add_edge("fallback", END)

    return builder.compile(name="skillbuddy")


# ============== 编译好的图实例 ==============
_graph_instance = None
def get_graph():
    global _graph_instance
    if _graph_instance is None:
        _graph_instance = build_graph()
    return _graph_instance