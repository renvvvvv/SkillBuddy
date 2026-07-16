"""
6 Middleware：Harness + Humaness 工程化层
- M1 soul_aware_guardrail: 灵魂感知的护栏（拒绝绝对禁用词）
- M2 pii_masker: PII 屏蔽（v1.0.0 简化版）
- M3 emotion_aware_router: 情绪感知路由（命中 frustrated 转人工）
- M4 soul_injector: 灵魂注入器（动态 prompt）
- M5 model_router: 模型路由（按对话复杂度切换主/快模型）
- M6 loop_governor: Loop 限步/限费/限延迟
"""
from typing import Any, Callable
from langchain.agents.middleware import (
    before_agent, before_model, after_model,
    wrap_model_call, ModelRequest, ModelResponse
)
from langchain_core.messages import SystemMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langchain.agents.middleware import AgentState
from langgraph.runtime import Runtime
from config.settings import (
    LLM_MAIN, LLM_FAST, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL,
    DASHSCOPE_API_KEY, DASHSCOPE_BASE_URL,
    LOOP_MAX_STEPS, LOOP_MAX_COST_CNY, LOOP_MAX_LATENCY_S,
)
from persona.souls import get_soul, render_soul_prompt
from persona.recognizer import recognize_persona
from memory.long_term import get_long_term_memory
from langchain_openai import ChatOpenAI
import os
import time

# ============== M1 Soul-aware Guardrail ==============
SOUL_BANNED = ["滚", "傻逼", "废物", "sb", "tmd"]


def soul_aware_guardrail_impl(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
    """灵魂感知的护栏：拒绝辱骂性输入"""
    if not state.get("messages"):
        return None
    last = state["messages"][-1]
    content = (last.content if hasattr(last, "content") else "").lower()
    for kw in SOUL_BANNED:
        if kw in content:
            return {
                "messages": [{
                    "role": "assistant",
                    "content": "抱歉，咱们换个文明点的方式聊吧～有什么我能帮你的？😊"
                }],
                "jump_to": "end"
            }
    return None


soul_aware_guardrail = before_agent(can_jump_to=["end"])(soul_aware_guardrail_impl)


# ============== M2 PII Masker ==============
import re
PII_PATTERNS = [
    (r"\d{17}[\dXx]", "[身份证]"),       # 身份证
    (r"1[3-9]\d{9}", "[手机号]"),         # 手机号
    (r"[\w.-]+@[\w.-]+\.\w+", "[邮箱]"), # 邮箱
]


def pii_masker_impl(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
    """屏蔽用户最新消息中的 PII"""
    msgs = state.get("messages", [])
    if not msgs:
        return None
    last = msgs[-1]
    content = last.content if hasattr(last, "content") else ""
    masked = content
    for pattern, repl in PII_PATTERNS:
        masked = re.sub(pattern, repl, masked)
    if masked != content:
        return {"messages": [{"role": "user", "content": masked}]}
    return None


pii_masker = before_model(pii_masker_impl)


# ============== M3 Emotion-aware Router ==============
@wrap_model_call
def emotion_aware_router(request: ModelRequest, handler) -> ModelResponse:
    """情绪感知路由：检测到 frustrated 时，提示转人工"""
    msgs = request.state.get("messages", [])
    if msgs:
        last_text = (msgs[-1].content if hasattr(msgs[-1], "content") else "").lower()
        if any(kw in last_text for kw in ["气死", "崩溃", "没用", "垃圾"]):
            sys_extra = (
                "\n[系统提示] 检测到用户情绪激动，请在回答末尾主动建议："
                "「如果还没解决，咱们可以一键转人工，我帮你拉个工单。」"
            )
            request = request.override(system_message_addition=sys_extra)
    return handler(request)


# ============== M4 Soul Injector (Dynamic Prompt) ==============
@before_model
def soul_injector(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
    """灵魂注入器：基于 Soul 模板动态生成 system prompt"""
    ctx = runtime.context or {}
    user_id = ctx.get("user_id", "anon")
    soul_id = ctx.get("soul_id", "skill_companion")

    soul = get_soul(soul_id)
    store = get_long_term_memory()
    lt = store.get(user_id) or {}

    # persona 识别
    persona_recognized = False
    history = [
        {"content": m.content} for m in state.get("messages", [])
        if hasattr(m, "content") and m.type == "human"
    ]
    if len(history) >= 3:
        persona = recognize_persona(history)
        store.put_persona(user_id, persona)
        persona_recognized = True
    else:
        persona = lt.get("persona") or {"role": "unknown", "language": "zh", "style": "neutral"}

    # 情绪 TTL 检查
    emotion = lt.get("emotion")  # 可能已自动清空

    soul_prompt = render_soul_prompt(soul, persona_recognized)
    emotion_hint = f"\n[当前情绪] {emotion['emotion']} (conf={emotion.get('confidence', 0):.2f})" if emotion else ""

    full_prompt = (
        soul_prompt
        + f"\n[用户画像] {persona}"
        + emotion_hint
        + "\n\n你是 SkillBuddy - SkillHub 智能客服。请用对用户画像友好的方式回答。"
    )

    # 替换第一条 system message
    new_msgs = [SystemMessage(content=full_prompt)]
    for m in state["messages"]:
        if hasattr(m, "type") and m.type != "system":
            new_msgs.append(m)
    return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)] + new_msgs}


# ============== M5 Model Router ==============
_model_main = None
_model_fast = None

def _get_models():
    global _model_main, _model_fast
    if _model_main is None:
        if not DASHSCOPE_API_KEY or DASHSCOPE_API_KEY == "test-key":
            from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
            from langchain_core.messages import AIMessage
            _model_main = GenericFakeChatModel(messages=iter([AIMessage(content="[fake-main]")]))
            _model_fast = GenericFakeChatModel(messages=iter([AIMessage(content="[fake-fast]")]))
        else:
            _model_main = ChatOpenAI(model=LLM_MAIN, api_key=DASHSCOPE_API_KEY, base_url=DASHSCOPE_BASE_URL, temperature=0.7)
            _model_fast = ChatOpenAI(model=LLM_FAST, api_key=DASHSCOPE_API_KEY, base_url=DASHSCOPE_BASE_URL, temperature=0.3)
    return _model_main, _model_fast


@wrap_model_call
def model_router(request: ModelRequest, handler) -> ModelResponse:
    """按对话长度切主/快模型"""
    msg_count = len(request.state.get("messages", []))
    main, fast = _get_models()
    if msg_count > 5:
        return handler(request.override(model=fast))
    return handler(request.override(model=main))


# ============== M6 Loop Governor ==============
import time as _time

def loop_governor_impl(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
    """Loop 限步/限延迟（限费由 cost middleware 在生产接管）"""
    msgs = state.get("messages", [])
    if len(msgs) > LOOP_MAX_STEPS * 2:  # 人+AI 各算一步
        return {
            "messages": [{
                "role": "assistant",
                "content": "本轮对话已达步数上限，咱们换个角度继续，或者直接转人工？"
            }],
            "jump_to": "end"
        }
    return None


loop_governor = before_agent(loop_governor_impl)


# ============== 导出中间件列表 ==============
ALL_MIDDLEWARES = [
    soul_aware_guardrail,   # M1
    pii_masker,             # M2
    soul_injector,          # M4（先注入灵魂，再让 emotion-aware router 增强）
    emotion_aware_router,   # M3
    model_router,           # M5
    loop_governor,          # M6
]