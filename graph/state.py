"""
Graph State：扩展 MessagesState，加入 skillbuddy 专属字段
"""
from typing import TypedDict, Optional, List, Dict, Any
from langgraph.graph import MessagesState


class SkillBuddyState(MessagesState):
    # 用户上下文
    user_id: str
    thread_id: str
    token: str
    soul_id: str = "skill_companion"
    role: str = "user"  # user / developer / admin

    # 运行时
    hot_questions: List[Dict[str, Any]] = []   # 推荐问题
    persona: Dict[str, str] = {}                # 用户画像
    emotion: Optional[Dict[str, Any]] = None    # 当前情绪（带 TTL）
    rag_hits: List[Dict[str, Any]] = []         # RAG 检索轨迹

    # 控制
    step_count: int = 0
    start_ts: float = 0.0
    needs_human: bool = False                   # 是否转人工
    needs_search: bool = False                  # 是否兜底搜索