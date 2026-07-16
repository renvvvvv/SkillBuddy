"""
SkillBuddy · 双视角后端 API（v1.0）
- /api/users            → 所有用户（long_term 列表）
- /api/users/{uid}      → 单用户详情
- /api/users/{uid}/emotion → 当前情绪
- /api/users/{uid}/history → 短期历史（SqliteSaver checkpoints）
- /api/conversations    → 活跃对话汇总
- /api/feedback         → 所有评分
- /api/queue            → 待处理队列（frustrated + urgent）
- /api/hot_questions    → 热门问题
- /api/auth             → 颁发 token
- /api/chat             → 客户消息入口（调用 graph）
- /api/agent/reply      → 坐席直接回复（写入短期记忆）
- /api/agent/escalate   → 坐席手动转人工
- /api/agent/auto       → 坐席触发自动回复（AI 接替）
"""
import sys, os, json, time, sqlite3, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

from tools.auth import issue_token, verify_token
from memory.long_term import get_long_term_memory
from tools.feedback import submit_feedback
from tools.rag_tool import escalate_to_human
from tools.auth import get_hot_questions
from tools.emotion import detect_emotion_sync, detect_emotion_async

app = FastAPI(title="SkillBuddy · Dual-View API", version="1.0.0")
logger = logging.getLogger("skillbuddy.dual_api")

# CORS 全开（前端直连）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = Path(__file__).resolve().parent / "data" / "skillbuddy.db"
HTML_PATH = Path(__file__).resolve().parent / "dual_view.html"


# ============ Static UI ============
from fastapi.responses import HTMLResponse

@app.get("/", response_class=HTMLResponse)
def root_ui():
    """直接 serve dual_view.html"""
    if HTML_PATH.exists():
        return HTMLResponse(content=HTML_PATH.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>dual_view.html not found</h1>", status_code=404)


def _db():
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_tickets_table():
    """确保工单表存在"""
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id    TEXT PRIMARY KEY,
            user_id      TEXT NOT NULL,
            question     TEXT,
            reason       TEXT,
            ai_summary   TEXT,
            messages     TEXT,
            emotion      TEXT,
            risk_level   TEXT,
            status       TEXT DEFAULT 'pending',
            assigned_to  TEXT,
            created_at   REAL,
            updated_at   REAL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_user ON tickets(user_id, created_at DESC)")
    conn.commit()
    conn.close()


async def _generate_ticket_summary(user_id: str, question: str, reason: str,
                                    history: list = None, emotion: dict = None) -> str:
    """
    AI 生成工单交接摘要（基于对话上下文 + 情绪 + 原因）
    输出 4 段 markdown 文本
    """
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import SystemMessage, HumanMessage
    from config.settings import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
    import re as _re
    def _strip_thinking(s):
        if not s: return s
        s = _re.sub(r"<think\b[^>]*>.*?</think\s*>", "", s, flags=_re.DOTALL | _re.IGNORECASE)
        s = _re.sub(r"<thinking\b[^>]*>.*?</thinking\s*>", "", s, flags=_re.DOTALL | _re.IGNORECASE)
        s = _re.sub(r"<\|thinking\|>.*?<\|/thinking\|>", "", s, flags=_re.DOTALL)
        s = _re.sub(r"<reasoning\b[^>]*>.*?</reasoning\s*>", "", s, flags=_re.DOTALL | _re.IGNORECASE)
        return s.strip()

    # 拼接历史
    hist_lines = []
    if history:
        for h in history[-12:]:
            role = "客户" if h.get("role") == "user" else "SkillBuddy"
            text = (h.get("text", "") or "").strip()
            if text:
                hist_lines.append(f"{role}: {text[:200]}")
    hist_text = "\n".join(hist_lines) if hist_lines else "(无历史对话)"

    emo = emotion or {}
    emo_label = emo.get("emotion", "neutral")
    risk = emo.get("risk_level", "low")
    conf = emo.get("confidence", 0.5)

    if not LLM_API_KEY or LLM_API_KEY == "test-key":
        return _fallback_summary(question, emo_label, risk, hist_text)

    sys = SystemMessage(content=(
        "你是 SkillBuddy 的'工单摘要生成器'。"
        "请基于客户与 SkillBuddy 的对话上下文，为即将接管的人工坐席生成 4 段简洁交接摘要（markdown 格式）：\n"
        "1. **客户诉求** — 一句话总结客户的核心问题\n"
        "2. **情绪状态** — 当前客户情绪 + 风险等级\n"
        "3. **已尝试方案** — SkillBuddy 给过哪些回答/步骤\n"
        "4. **建议处理** — 人工坐席接手时建议做什么（1-2 条要点）\n"
        "总字数控制在 200 字以内，语气专业克制。"
    ))
    user = HumanMessage(content=(
        f"客户ID: {user_id}\n"
        f"触发原因: {reason}\n"
        f"客户最新消息: {question}\n"
        f"情绪: {emo_label} (conf={conf:.2f}, risk={risk})\n"
        f"\n--- 对话历史 ---\n{hist_text}\n\n"
        f"请生成交接摘要："
    ))

    try:
        llm = ChatOpenAI(model=LLM_MODEL, api_key=LLM_API_KEY, base_url=LLM_BASE_URL, temperature=0.5, timeout=20)
        out = await llm.ainvoke([sys, user])
        raw = out.content if isinstance(out.content, str) else str(out.content)
        return _strip_thinking(raw)[:600]
    except Exception as e:
        logger.warning(f"ticket summary LLM failed: {e}")
        return _fallback_summary(question, emo_label, risk, hist_text)


def _fallback_summary(question: str, emo_label: str, risk: str, hist_text: str) -> str:
    """LLM 不可用时的兜底摘要"""
    turns = hist_text.count("\n")
    return (
        f"**客户诉求**：{question[:80]}\n\n"
        f"**情绪状态**：{emo_label}（风险：{risk}）\n\n"
        f"**已尝试方案**：SkillBuddy 已与客户对话 {turns // 2 + 1} 轮\n\n"
        f"**建议处理**：请人工坐席优先安抚客户情绪，再确认具体诉求细节。"
    )


# ============ Models ============
class ChatMsg(BaseModel):
    user_id: str
    text: str
    role: str = "user"


class AgentReply(BaseModel):
    user_id: str
    thread_id: str
    text: str


class AuthReq(BaseModel):
    user_id: str = "alice"
    role: str = "user"


# ============ Health ============
@app.get("/api/health")
def health():
    return {"status": "ok", "ts": time.time()}


# ============ Auth ============
@app.post("/api/auth")
def auth(req: AuthReq):
    tok = issue_token(req.user_id, req.role)
    return {"token": tok, "user_id": req.user_id, "role": req.role}


@app.post("/api/auth/verify")
def verify(token: str = Body(..., embed=True)):
    info = verify_token(token)
    if not info:
        raise HTTPException(401, "invalid token")
    return info


# ============ Users (long_term) ============
@app.get("/api/users")
def list_users():
    """列出所有用户（从 long_term 表）"""
    conn = _db()
    rows = conn.execute(
        "SELECT user_id, profile, emotion, emotion_ts, persona, updated_at FROM long_term ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()

    users = []
    for r in rows:
        persona = json.loads(r["persona"]) if r["persona"] else {}
        emo = json.loads(r["emotion"]) if r["emotion"] else None
        profile = json.loads(r["profile"]) if r["profile"] else {}
        # emotion TTL
        if emo and r["emotion_ts"]:
            age = time.time() - r["emotion_ts"]
            if age > 3600:
                emo = None
        users.append({
            "user_id": r["user_id"],
            "persona": persona,
            "emotion": emo,
            "emotion_age_s": (time.time() - r["emotion_ts"]) if r["emotion_ts"] else None,
            "profile": profile,
            "updated_at": r["updated_at"],
        })
    return {"users": users, "count": len(users)}


@app.get("/api/users/{user_id}")
def get_user(user_id: str):
    """单个用户详情"""
    lt = get_long_term_memory().get(user_id)
    if not lt:
        raise HTTPException(404, "user not found")
    return lt


@app.post("/api/users/{user_id}/create")
def create_user(user_id: str):
    """
    新建一个客户档案（独立 thread + long_term entry）
    - 已存在：返回 409（前端会直接切换）
    - 不存在：创建空 persona + 空 emotion
    """
    import re
    if not re.match(r"^[a-zA-Z0-9_\-]{1,32}$", user_id):
        raise HTTPException(400, "invalid user_id (only a-zA-Z0-9_- allowed, 1-32 chars)")
    lt = get_long_term_memory()
    existing = lt.get(user_id)
    if existing and (existing.get("persona") or existing.get("profile") or existing.get("emotion")):
        raise HTTPException(409, "user already exists")
    # 默认 persona（recognize_persona 接受 list；给空列表回 fallback）
    from persona.recognizer import recognize_persona
    persona = recognize_persona([])
    # 用 user_id 推断 lang/style
    if "zh" in user_id.lower() or user_id.isascii() is False:
        persona["language"] = "zh"
    else:
        persona["language"] = persona.get("language", "zh")
    persona["role"] = persona.get("role", "user")
    persona["style"] = persona.get("style", "neutral")
    lt.put_persona(user_id, persona)
    return {"ok": True, "user_id": user_id, "persona": persona, "created": True}


# ============ User History + Summary ============
@app.get("/api/users/{user_id}/history")
def user_history(user_id: str, limit: int = 10):
    """
    获取某用户的对话历史（从 SqliteSaver checkpoints）
    聚合 user + bot 消息，按时间排序
    """
    import pickle
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, parent_ts REAL,
            PRIMARY KEY (thread_id, ts)
        )
    """)
    # 查找包含该 user 的所有 thread（基于 user_id 字段）
    rows = conn.execute("""
        SELECT thread_id, ts, checkpoint FROM checkpoints
        ORDER BY ts DESC LIMIT ?
    """, (limit * 10,)).fetchall()
    conn.close()

    msgs = []
    seen = set()
    for r in rows:
        try:
            cp = pickle.loads(r["checkpoint"]) if r["checkpoint"] else None
            if not cp: continue
            # dict 或对象都支持
            ch_vals = (cp.get("channel_values") if isinstance(cp, dict) else getattr(cp, "channel_values", {})) or {}
            mlist = ch_vals.get("messages", [])
            uid = ch_vals.get("user_id", "")
            if uid != user_id: continue
            for m in mlist:
                if isinstance(m, dict):
                    role = m.get("type", "")
                    content = m.get("content", "") or ""
                else:
                    role = getattr(m, "type", "")
                    content = getattr(m, "content", "") or ""
                if not content or role not in ("human", "ai"): continue
                msgs.append({
                    "thread_id": r["thread_id"],
                    "ts": r["ts"],
                    "role": "user" if role == "human" else "bot",
                    "text": content[:240],
                })
        except Exception:
            continue
    msgs.sort(key=lambda x: x["ts"], reverse=True)
    return {"user_id": user_id, "messages": msgs[:limit * 2], "count": len(msgs)}


@app.get("/api/users/{user_id}/summary")
def user_summary(user_id: str):
    """
    自动总结用户的当前问题：
    - 取最近一次 human 消息 + 最近 ai 回复
    - 提取 long_term profile 中的常问意图
    - 输出结构化摘要
    """
    import pickle
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, parent_ts REAL,
            PRIMARY KEY (thread_id, ts)
        )
    """)
    rows = conn.execute("""
        SELECT thread_id, ts, checkpoint FROM checkpoints ORDER BY ts DESC LIMIT 50
    """).fetchall()
    conn.close()

    last_user = None
    last_bot = None
    total_turns = 0
    topic_keywords = []
    for r in rows:
        try:
            cp = pickle.loads(r["checkpoint"]) if r["checkpoint"] else None
            if not cp: continue
            ch_vals = (cp.get("channel_values") if isinstance(cp, dict) else getattr(cp, "channel_values", {})) or {}
            if ch_vals.get("user_id") != user_id: continue
            mlist = ch_vals.get("messages", [])
            for m in mlist:
                if isinstance(m, dict):
                    role = m.get("type", "")
                    content = m.get("content", "") or ""
                else:
                    role = getattr(m, "type", "")
                    content = getattr(m, "content", "") or ""
                if not content: continue
                total_turns += 1
                if role == "human" and not last_user:
                    last_user = content[:300]
                    for kw in ["上传", "部署", "认证", "401", "投诉", "Token", "Skill", "开发者", "登录"]:
                        if kw in content and kw not in topic_keywords:
                            topic_keywords.append(kw)
                if role == "ai" and not last_bot:
                    last_bot = content[:200]
        except Exception:
            continue

    long_term = get_long_term_memory().get(user_id) or {}
    persona = long_term.get("persona") or {}
    emotion = long_term.get("emotion") or {}

    # 生成"一句话问题"
    if last_user:
        one_liner = last_user[:60] + ("…" if len(last_user) > 60 else "")
    else:
        one_liner = "(尚无消息记录)"

    # 风险等级
    emo_label = emotion.get("emotion", "neutral")
    risk = "high" if emo_label in ("frustrated", "urgent") else ("medium" if emo_label == "confused" else "low")

    return {
        "user_id": user_id,
        "one_liner": one_liner,
        "last_user_msg": last_user,
        "last_bot_msg": last_bot,
        "total_turns": total_turns,
        "topics": topic_keywords[:5],
        "risk_level": risk,
        "persona": persona,
        "emotion": emo_label,
    }


# ============ Conversations / Threads ============
@app.get("/api/conversations")
def list_conversations():
    """列出所有活跃 thread（从 SqliteSaver checkpoints）"""
    conn = _db()
    # 确保表存在
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            thread_id TEXT,
            ts REAL,
            checkpoint BLOB,
            metadata BLOB,
            parent_ts REAL,
            PRIMARY KEY (thread_id, ts)
        )
    """)
    conn.commit()

    rows = conn.execute("""
        SELECT thread_id, MAX(ts) as last_ts, COUNT(*) as msg_count
        FROM checkpoints
        GROUP BY thread_id
        ORDER BY last_ts DESC
    """).fetchall()
    conn.close()

    return {
        "conversations": [
            {"thread_id": r["thread_id"], "last_ts": r["last_ts"], "msg_count": r["msg_count"]}
            for r in rows
        ],
        "count": len(rows),
    }


@app.get("/api/conversations/{thread_id}/history")
def get_history(thread_id: str, limit: int = 20):
    """获取某 thread 的最近消息"""
    import pickle
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, parent_ts REAL,
            PRIMARY KEY (thread_id, ts)
        )
    """)
    rows = conn.execute(
        "SELECT ts, checkpoint, metadata FROM checkpoints WHERE thread_id=? ORDER BY ts DESC LIMIT ?",
        (thread_id, limit),
    ).fetchall()
    conn.close()

    history = []
    for r in rows:
        try:
            cp = pickle.loads(r["checkpoint"]) if r["checkpoint"] else None
            meta = json.loads(r["metadata"]) if r["metadata"] else {}
            # checkpoint 内部有 channel_values / channel_versions
            channel_values = getattr(cp, "channel_values", {}) if cp else {}
            msgs = channel_values.get("messages", [])
            history.append({"ts": r["ts"], "meta": meta, "msg_count": len(msgs), "messages": msgs})
        except Exception as e:
            history.append({"ts": r["ts"], "error": str(e)})

    return {"thread_id": thread_id, "history": history}


# ============ Queue (frustrated + urgent) ============
@app.get("/api/queue")
def queue():
    """待处理队列：情绪高风险 + 未评分"""
    conn = _db()
    rows = conn.execute(
        "SELECT user_id, emotion, emotion_ts, updated_at FROM long_term WHERE emotion IS NOT NULL ORDER BY emotion_ts DESC"
    ).fetchall()
    conn.close()

    items = []
    for r in rows:
        emo = json.loads(r["emotion"]) if r["emotion"] else {}
        label = emo.get("emotion", "neutral")
        risk = "high" if label in ("frustrated", "urgent") else "low"
        if risk == "low":
            continue
        age_s = (time.time() - r["emotion_ts"]) if r["emotion_ts"] else 0
        if age_s > 3600:
            continue
        items.append({
            "user_id": r["user_id"],
            "emotion": label,
            "confidence": emo.get("confidence", 0),
            "method": emo.get("method", "unknown"),
            "age_s": int(age_s),
            "risk": risk,
        })
    return {"queue": items, "count": len(items)}


# ============ Feedback ============
@app.get("/api/feedback")
def list_feedback():
    conn = _db()
    rows = conn.execute(
        "SELECT user_id, thread_id, rating, comment, ts FROM feedback ORDER BY ts DESC LIMIT 100"
    ).fetchall()
    conn.close()
    return {"feedback": [dict(r) for r in rows]}


# ============ Hot Questions ============
@app.get("/api/hot_questions")
def hot_qs(limit: int = 6):
    raw = get_hot_questions.invoke({"limit": limit})
    return {"questions": json.loads(raw)}


# ============ Chat (客户视角发消息) ============
@app.post("/api/chat")
async def chat(msg: ChatMsg):
    """
    客户发消息 → 调 emotion + 生成回复 + 直接写 SqliteSaver checkpoint（保证 history 可读）
    """
    # 1) 情绪检测（多轮：带 history）
    history = _load_recent_history(msg.user_id, limit=5)
    emo = await detect_emotion_async(msg.text, user_id=msg.user_id, history=history)

    # 2) 生成回复：MiniMax-M3 LLM（带模板兜底）
    lt = get_long_term_memory().get(msg.user_id) or {}
    persona = lt.get("persona") or {}
    reply_text = await _llm_reply(msg.text, emo.get("emotion", "neutral"), persona)

    # 3) 如果 frustrated + conf>0.6，自动创建工单
    ticket = None
    if emo.get("emotion") == "frustrated" and emo.get("confidence", 0) > 0.6:
        ticket_raw = escalate_to_human.invoke({
            "user_id": msg.user_id,
            "question": msg.text,
            "reason": "frustrated",
        })
        ticket = json.loads(ticket_raw)
        # 生成 AI 交接摘要并写入 tickets 表
        try:
            _ensure_tickets_table()
            summary = await _generate_ticket_summary(
                msg.user_id, msg.text, "frustrated", history=history, emotion=emo
            )
            conn = _db()
            conn.execute(
                """INSERT OR REPLACE INTO tickets
                   (ticket_id, user_id, question, reason, ai_summary, messages,
                    emotion, risk_level, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (ticket["ticket_id"], msg.user_id, msg.text, "frustrated", summary,
                 json.dumps(history[-10:], ensure_ascii=False) if history else None,
                 emo.get("emotion"), emo.get("risk_level"),
                 time.time(), time.time()),
            )
            conn.commit()
            conn.close()
            ticket["ai_summary"] = summary
        except Exception as e:
            logger.warning(f"save ticket summary failed: {e}")
        reply_text += f"\n\n我已为您创建工单 **{ticket['ticket_id']}**，人工客服会在 5 分钟内联系您。"

    # 4) 写 checkpoint（供 /api/users/{uid}/history 读取）
    _save_checkpoint(msg.user_id, msg.role, msg.text, reply_text, emo)

    return {
        "user_id": msg.user_id,
        "user_text": msg.text,
        "reply": reply_text,
        "emotion": emo,
        "ticket": ticket,
        "ts": time.time(),
    }


def _save_checkpoint(user_id: str, role: str, user_text: str, bot_text: str, emotion: dict):
    """直接写 SqliteSaver checkpoints 表（保证 history 可读）"""
    import pickle
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, parent_ts REAL,
            PRIMARY KEY (thread_id, ts)
        )
    """)
    thread_id = f"t-{user_id}"
    ts = time.time()

    # 构造伪 checkpoint 对象（用 dict，避免 pickle 局部类）
    cp = {
        "v": 1,
        "id": f"cp-{user_id}-{int(ts)}",
        "ts": ts,
        "channel_values": {
            "messages": [
                {"type": "human", "content": user_text},
                {"type": "ai",    "content": bot_text},
            ],
            "user_id": user_id,
            "emotion": emotion,
        },
        "channel_versions": {"messages": 2, "__start__": 1, "user_id": 1},
        "versions_seen": {},
    }
    cp_blob = pickle.dumps(cp)
    meta = {"source": "dual_api", "thread_id": thread_id, "step": 1}
    meta_blob = json.dumps(meta).encode("utf-8")

    conn.execute(
        "INSERT OR REPLACE INTO checkpoints (thread_id, ts, checkpoint, metadata, parent_ts) VALUES (?, ?, ?, ?, ?)",
        (thread_id, ts, cp_blob, meta_blob, None),
    )
    conn.commit()
    conn.close()


def _load_recent_history(user_id: str, limit: int = 5) -> list:
    """加载用户最近 N 条消息（用于多轮 emotion + LLM 上下文）"""
    import pickle
    try:
        conn = _db()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                thread_id TEXT, ts REAL, checkpoint BLOB, metadata BLOB, parent_ts REAL,
                PRIMARY KEY (thread_id, ts)
            )
        """)
        rows = conn.execute(
            "SELECT checkpoint FROM checkpoints WHERE thread_id=? ORDER BY ts DESC LIMIT ?",
            (f"t-{user_id}", limit * 2),
        ).fetchall()
        conn.close()
        history = []
        for r in reversed(rows):
            try:
                cp = pickle.loads(r["checkpoint"])
                ch_vals = (cp.get("channel_values") if isinstance(cp, dict) else getattr(cp, "channel_values", {})) or {}
                for m in ch_vals.get("messages", []):
                    role = m.get("type", "") if isinstance(m, dict) else getattr(m, "type", "")
                    text = m.get("content", "") if isinstance(m, dict) else getattr(m, "content", "")
                    if role == "human" and text:
                        history.append({"role": "user", "text": text})
                    elif role == "ai" and text:
                        history.append({"role": "assistant", "text": text})
            except Exception:
                continue
        return history[-limit * 2:]
    except Exception:
        return []


async def _llm_reply(user_text: str, emotion: str, persona: dict, history: list = None) -> str:
    """用 MiniMax-M3 直接生成回复（带 history 多轮上下文）"""
    try:
        from config.settings import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
        if not LLM_API_KEY or LLM_API_KEY == "test-key":
            return _generate_reply(user_text, emotion, persona)
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
        llm = ChatOpenAI(model=LLM_MODEL, api_key=LLM_API_KEY, base_url=LLM_BASE_URL, temperature=0.7, timeout=20)
        sys = SystemMessage(content=(
            "你是 SkillBuddy，SkillHub 的智能客服助手。"
            f"用户当前情绪: {emotion}。语气要自然、简洁、不超过 80 字。"
            "如涉及具体操作（上传/部署/认证/Token），给出 3-4 步要点。"
        ))
        msgs = [sys]
        # 注入多轮历史（最多 4 轮 = 8 条）
        if history:
            for h in history[-8:]:
                if h.get("role") == "user":
                    msgs.append(HumanMessage(content=h.get("text", "")))
                elif h.get("role") == "assistant":
                    msgs.append(AIMessage(content=h.get("text", "")))
        msgs.append(HumanMessage(content=user_text))
        out = await llm.ainvoke(msgs)
        raw = out.content if isinstance(out.content, str) else str(out.content)
        return _strip_thinking(raw)
    except Exception as e:
        logger.warning(f"LLM call failed: {e}; falling back to template")
        return _generate_reply(user_text, emotion, persona)


def _strip_thinking(text: str) -> str:
    """
    剥离 MiniMax-M3 / DeepSeek / Claude 等思考型 LLM 的 <think>...</think> 块。
    支持多种变体：<think>>...</thinking> / <|thinking|> 等。
    """
    import re
    if not text:
        return text
    # 1) <think>...</think>（贪婪多行）
    text = re.sub(r"<think\b[^>]*>.*?</think\s*>", "", text, flags=re.DOTALL | re.IGNORECASE)
    # 2) <thinking>...</thinking>
    text = re.sub(r"<thinking\b[^>]*>.*?</thinking\s*>", "", text, flags=re.DOTALL | re.IGNORECASE)
    # 3) <|thinking|>...<|/thinking|>
    text = re.sub(r"<\|thinking\|>.*?<\|/thinking\|>", "", text, flags=re.DOTALL)
    # 4) <reasoning>...</reasoning>
    text = re.sub(r"<reasoning\b[^>]*>.*?</reasoning\s*>", "", text, flags=re.DOTALL | re.IGNORECASE)
    # 清掉首尾空白
    text = text.strip()
    return text


def _generate_reply(text: str, emotion: str, persona: dict) -> str:
    """模板化回复（graph 失败时的兜底）"""
    base = {
        "happy":     "很高兴能帮到您 😊 还有别的需要吗？",
        "frustrated":"非常抱歉给您带来困扰，我先帮您查一下详情。",
        "urgent":    "收到，马上为您处理！",
        "confused":  "我理解您的困惑，让我一步步来解释。",
        "neutral":   "好的，我来为您解答。",
    }.get(emotion, "好的，我来为您解答。")
    t = text.lower()
    if "上传" in text or "publish" in t or "发布" in text:
        return base + " 关于上传 Skill 到市场：1) 登录开发者后台 2) 创建 Skill 3) 上传 ZIP + manifest.json 4) 提交审核"
    if "部署" in text or "deploy" in t or "docker" in t:
        return base + " SkillBuddy 支持 Docker / docker-compose / K8s 三种部署方式。"
    if "开发者" in text or "认证" in text or "申请" in text:
        return base + " 申请 Skill 开发者：访问 hub.skillhub.com/developer 提交企业资料。"
    if "401" in text or "token" in t or "鉴权" in text:
        return base + " Token 401 通常是过期或 X-API-Key 缺失。"
    return base + " 这个问题我先记下来，马上为您查找准确答案。"


# ============ Emotion 独立 endpoint（供接管模式下调用） ============
@app.post("/api/emotion")
async def emotion_only(req: dict):
    """
    仅做情绪检测（接管模式下不自动生成 bot 回复）
    入参：{user_id, text}
    返回：{emotion, confidence, method, risk_level}
    """
    user_id = req.get("user_id", "")
    text = req.get("text", "")
    history = _load_recent_history(user_id, limit=5)
    emo = await detect_emotion_async(text, user_id=user_id, history=history)
    return {"emotion": emo}


# ============ Agent Suggest（AI 给坐席生成建议回复） ============
@app.post("/api/agent/suggest")
async def agent_suggest(req: dict):
    """
    AI 给坐席生成 3 条建议回复（不直接发给客户）
    接管模式下：AI 不自动回复，而是给坐席参考。
    """
    user_id = req.get("user_id", "")
    text = req.get("text", "")

    # 拿 persona + history
    lt = get_long_term_memory().get(user_id) or {}
    persona = lt.get("persona") or {}
    history = _load_recent_history(user_id, limit=4)

    # emotion
    emo = await detect_emotion_async(text, user_id=user_id, history=history)
    emo_label = emo.get("emotion", "neutral")

    # LLM 生成 3 条建议（不同策略）
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import SystemMessage, HumanMessage
    from config.settings import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL

    if not LLM_API_KEY or LLM_API_KEY == "test-key":
        return _fallback_suggest(text, emo_label)

    sys = SystemMessage(content=(
        "你是 SkillBuddy 客服助手的'坐席建议生成器'。"
        f"用户当前情绪: {emo_label}（{emo.get('risk_level','low')}风险）。"
        "请生成 3 条供客服坐席参考的回复（不要直接发给客户）："
        "  1) empathetic — 共情优先，先安抚情绪"
        "  2) solution — 解决方案优先，直接给出操作步骤"
        "  3) brief — 简洁直接，1-2 句"
        "每条不超过 60 字，使用 JSON 数组格式：[{\"strategy\":\"empathetic\",\"text\":\"...\"}]"
    ))
    hmsgs = [HumanMessage(content=text)]
    if history:
        for h in history[-6:]:
            if h.get("role") == "user":
                hmsgs.append(HumanMessage(content=f"客户: {h.get('text','')}"))
            else:
                hmsgs.append(HumanMessage(content=f"坐席: {h.get('text','')}"))
        hmsgs.append(HumanMessage(content=f"客户最新: {text}"))

    try:
        llm = ChatOpenAI(model=LLM_MODEL, api_key=LLM_API_KEY, base_url=LLM_BASE_URL, temperature=0.7, timeout=20)
        out = await llm.ainvoke([sys, *hmsgs])
        content = out.content if isinstance(out.content, str) else str(out.content)
        # 剥离思考块
        content = _strip_thinking(content)
        # 解析 JSON
        import re
        match = re.search(r"\[.*?\]", content, re.DOTALL)
        if match:
            suggestions = json.loads(match.group(0))
            # 标准化
            cleaned = []
            for s in suggestions:
                if isinstance(s, dict) and "text" in s:
                    cleaned.append({
                        "strategy": s.get("strategy", "brief"),
                        "text": str(s.get("text", "")).strip()[:200],
                    })
            if cleaned:
                return {"suggestions": cleaned, "emotion": emo_label, "method": "llm"}
        # JSON 解析失败 — 拆行解析
        return _parse_text_suggestions(content, emo_label)
    except Exception as e:
        logger.warning(f"suggest LLM failed: {e}")
        return _fallback_suggest(text, emo_label)


def _parse_text_suggestions(content: str, emo_label: str) -> dict:
    """LLM 没返回 JSON 时，从纯文本拆出 3 条建议"""
    lines = [l.strip() for l in content.split("\n") if l.strip()]
    strategies = ["empathetic", "solution", "brief"]
    suggestions = []
    for i, line in enumerate(lines[:3]):
        # 去掉前缀 1)/1./- 等
        cleaned = re.sub(r"^[\d]+[\.\)、]\s*|^[-•]\s*", "", line).strip()
        # 去掉 strategy 前缀
        for s in strategies:
            if cleaned.lower().startswith(f"{s}:"):
                cleaned = cleaned[len(s)+1:].strip()
        if cleaned:
            suggestions.append({"strategy": strategies[i % 3], "text": cleaned[:200]})
    if not suggestions:
        return _fallback_suggest("", emo_label)
    return {"suggestions": suggestions, "emotion": emo_label, "method": "llm-text"}


def _fallback_suggest(text: str, emo_label: str) -> dict:
    """LLM 失败时的兜底建议"""
    if emo_label == "frustrated":
        return {"suggestions": [
            {"strategy": "empathetic", "text": "非常抱歉给您带来困扰，我先帮您详细了解一下情况。"},
            {"strategy": "solution",   "text": "我已为您创建工单，5 分钟内会有专员联系您。"},
            {"strategy": "brief",      "text": "请您稍等，我立即为您处理。"},
        ], "emotion": emo_label, "method": "fallback"}
    if emo_label == "urgent":
        return {"suggestions": [
            {"strategy": "empathetic", "text": "收到，已标记为紧急，正在为您加急处理。"},
            {"strategy": "solution",   "text": "请提供订单号，我立即为您查询具体进度。"},
            {"strategy": "brief",      "text": "马上为您处理，请稍候片刻。"},
        ], "emotion": emo_label, "method": "fallback"}
    if emo_label == "confused":
        return {"suggestions": [
            {"strategy": "empathetic", "text": "我理解您的困惑，我来一步步为您解释清楚。"},
            {"strategy": "solution",   "text": "您可以尝试以下步骤：1) ... 2) ... 3) ..."},
            {"strategy": "brief",      "text": "请问您现在遇到的具体是什么情况？"},
        ], "emotion": emo_label, "method": "fallback"}
    return {"suggestions": [
        {"strategy": "empathetic", "text": "您好，请问有什么可以帮您？"},
        {"strategy": "solution",   "text": "好的，我来为您查询，请稍等。"},
        {"strategy": "brief",      "text": "收到，我立即为您处理。"},
    ], "emotion": emo_label, "method": "fallback"}


# ============ Agent Console (坐席操作) ============
@app.post("/api/agent/reply")
async def agent_reply(req: AgentReply):
    """
    坐席直接接管回复。
    接管模式下：AI 不参与自动回复 — 只把坐席原话写入 checkpoint 历史。
    """
    # 写 checkpoint：客户看到的就是"坐席接管"消息
    _save_checkpoint(
        req.user_id,
        "admin",
        f"[坐席接管] {req.text}",
        req.text,
        {"emotion": "neutral", "confidence": 0.8, "method": "agent-takeover"},
    )
    return {"ok": True, "thread_id": req.thread_id, "reply": req.text}


@app.post("/api/agent/escalate/{user_id}")
async def agent_escalate(user_id: str, reason: str = Body("manual", embed=True)):
    """坐席手动升级工单（含 AI 交接摘要）"""
    raw = escalate_to_human.invoke({
        "user_id": user_id,
        "question": "坐席手动升级",
        "reason": reason,
    })
    ticket = json.loads(raw)
    try:
        _ensure_tickets_table()
        history = _load_recent_history(user_id, limit=10)
        emo = await detect_emotion_async(history[-1]["text"] if history else "", user_id=user_id, history=history[:-1]) if history else {"emotion":"neutral","confidence":0.5,"risk_level":"low"}
        summary = await _generate_ticket_summary(
            user_id, "坐席手动升级", reason, history=history, emotion=emo
        )
        conn = _db()
        conn.execute(
            """INSERT OR REPLACE INTO tickets
               (ticket_id, user_id, question, reason, ai_summary, messages,
                emotion, risk_level, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (ticket["ticket_id"], user_id, "坐席手动升级", reason, summary,
             json.dumps(history, ensure_ascii=False) if history else None,
             emo.get("emotion"), emo.get("risk_level"),
             time.time(), time.time()),
        )
        conn.commit()
        conn.close()
        ticket["ai_summary"] = summary
    except Exception as e:
        logger.warning(f"manual escalate save failed: {e}")
    return ticket


# ============ Tickets 列表 + 详情 ============
@app.get("/api/tickets")
def list_tickets(user_id: str = None, status: str = None, limit: int = 20):
    """列出工单（按时间倒序）。可选过滤 user_id / status"""
    _ensure_tickets_table()
    conn = _db()
    sql = "SELECT ticket_id, user_id, question, reason, ai_summary, emotion, risk_level, status, created_at, updated_at FROM tickets"
    args = []
    clauses = []
    if user_id:
        clauses.append("user_id = ?")
        args.append(user_id)
    if status:
        clauses.append("status = ?")
        args.append(status)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    tickets = []
    for r in rows:
        t = dict(r)
        if t.get("created_at"):
            t["created_ago"] = fmt_age(t["created_at"])
        tickets.append(t)
    return {"tickets": tickets, "count": len(tickets)}


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: str):
    """获取工单详情（含完整 messages + ai_summary）"""
    _ensure_tickets_table()
    conn = _db()
    row = conn.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "ticket not found")
    t = dict(row)
    if t.get("messages"):
        try:
            t["messages_parsed"] = json.loads(t["messages"])
        except Exception:
            t["messages_parsed"] = []
    if t.get("created_at"):
        t["created_ago"] = fmt_age(t["created_at"])
    return t


def fmt_age(ts):
    if not ts: return "—"
    sec = time.time() - ts
    if sec < 60: return f"{int(sec)}s"
    if sec < 3600: return f"{int(sec/60)}m"
    if sec < 86400: return f"{int(sec/3600)}h"
    return f"{int(sec/86400)}d"


@app.post("/api/agent/auto/{user_id}")
def agent_auto_reply(user_id: str, intent: str = Body("greeting", embed=True)):
    """坐席触发 AI 自动回复"""
    intents = {
        "greeting":  "您好，这里是 SkillBuddy 智能客服，我已接管您的对话。请问有什么可以帮您？",
        "wait":      "人工客服正在为您接入，预计等待 1-2 分钟，请稍候。",
        "resolved":  "很高兴为您解决问题！如还有其他问题，请随时告诉我。",
        "transfer":  "好的，我帮您转接到资深工程师，请稍候。",
    }
    return {"reply": intents.get(intent, intents["greeting"]), "intent": intent}


# ============ Stats ============
@app.get("/api/stats")
def stats():
    """坐席仪表盘统计"""
    conn = _db()
    user_count = conn.execute("SELECT COUNT(*) c FROM long_term").fetchone()["c"]
    emo_rows = conn.execute("SELECT emotion FROM long_term WHERE emotion IS NOT NULL").fetchall()
    emo_dist = {}
    for r in emo_rows:
        try:
            e = json.loads(r["emotion"]).get("emotion", "neutral")
            emo_dist[e] = emo_dist.get(e, 0) + 1
        except Exception:
            pass

    try:
        fb_count = conn.execute("SELECT COUNT(*) c FROM feedback").fetchone()["c"]
        avg_rating = conn.execute("SELECT AVG(rating) a FROM feedback").fetchone()["a"]
    except Exception:
        fb_count = 0
        avg_rating = None
    conn.close()

    return {
        "users": user_count,
        "emotion_dist": emo_dist,
        "feedback_count": fb_count,
        "avg_rating": avg_rating,
        "ts": time.time(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7870, log_level="info")