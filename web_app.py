"""
SkillBuddy · Apple HIG-Inspired UI v4
- 大字号 hero / 极少装饰 / 单一聚焦 / SF Symbol 风图标 / 真实交互
"""
import asyncio
import sys
import time as _time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage
from graph.builder import get_graph
from tools.auth import issue_token, verify_token
from memory.long_term import get_long_term_memory
from cron.scheduler import start_cron

if "cron_started" not in st.session_state:
    start_cron()
    st.session_state["cron_started"] = True

st.set_page_config(
    page_title="SkillBuddy",
    page_icon="",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ============ CSS ============
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;500;600;700;800;900&family=Inter:wght@300;400;500;600&display=swap" rel="stylesheet">

<style>
:root {
  --bg:        #fbfbfd;          /* Apple system background */
  --bg-2:      #f5f5f7;          /* Apple secondary background */
  --label:     #1d1d1f;          /* Apple label */
  --label-2:   #6e6e73;          /* Apple secondary label */
  --label-3:   #86868b;          /* Apple tertiary label */
  --accent:    #0071e3;          /* Apple blue */
  --accent-2:  #0066cc;
  --green:     #34c759;
  --red:       #ff3b30;
  --orange:    #ff9500;
  --yellow:    #ffcc00;
  --line:      rgba(0,0,0,0.08);
  --line-2:    rgba(0,0,0,0.16);
  --radius-l:  18px;
  --radius-xl: 24px;
}

* { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
html, body, [class*="css"], .stApp, .main, .block-container {
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif !important;
  color: var(--label);
  letter-spacing: -0.01em;
}

.stApp {
  background: var(--bg);
  background-image:
    radial-gradient(900px 600px at 80% 0%, rgba(0,113,227,0.06), transparent 60%),
    radial-gradient(700px 500px at 0% 100%, rgba(52,199,89,0.04), transparent 60%);
  min-height: 100vh;
}

header[data-testid="stHeader"] { background: rgba(251,251,253,0.7); backdrop-filter: saturate(180%) blur(20px); }
#MainMenu, footer, [data-testid="stToolbar"], .stDeployButton { visibility: hidden; display: none !important; }

/* ============ Top Nav (Apple style) ============ */
.ap-nav {
  position: sticky;
  top: 0;
  z-index: 100;
  background: rgba(251,251,253,0.72);
  backdrop-filter: saturate(180%) blur(22px);
  -webkit-backdrop-filter: saturate(180%) blur(22px);
  border-bottom: 1px solid var(--line);
  padding: 0.9rem 0;
  margin-bottom: 2rem;
}
.ap-nav-inner {
  max-width: 980px;
  margin: 0 auto;
  padding: 0 1.5rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.ap-logo {
  font-family: "Inter Tight", sans-serif;
  font-weight: 600;
  font-size: 1.1rem;
  letter-spacing: -0.02em;
}
.ap-logo-icon {
  display: inline-block;
  width: 24px; height: 24px;
  background: linear-gradient(135deg, var(--accent), #5856d6);
  border-radius: 6px;
  margin-right: 8px;
  vertical-align: middle;
}
.ap-nav-links { display: flex; gap: 1.6rem; font-size: 0.78rem; color: var(--label); opacity: 0.85; }
.ap-nav-links span { cursor: pointer; }

/* ============ Hero ============ */
.ap-hero {
  text-align: center;
  padding: 4rem 1rem 3rem;
  max-width: 820px;
  margin: 0 auto;
}
.ap-eyebrow {
  font-size: 0.78rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  color: var(--accent);
  text-transform: none;
  margin-bottom: 0.8rem;
}
.ap-eyebrow::before, .ap-eyebrow::after {
  content: "";
  display: inline-block;
  width: 18px;
  height: 1px;
  background: var(--accent);
  vertical-align: middle;
  margin: 0 12px;
  opacity: 0.5;
}
.ap-title {
  font-family: "Inter Tight", sans-serif;
  font-weight: 700;
  font-size: clamp(2.6rem, 6vw, 4.8rem);
  line-height: 1.05;
  letter-spacing: -0.045em;
  color: var(--label);
  margin: 0 0 1.2rem;
}
.ap-title em {
  font-style: normal;
  background: linear-gradient(120deg, var(--accent), #5856d6, #ff2d55);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.ap-tagline {
  font-size: 1.25rem;
  color: var(--label-2);
  line-height: 1.4;
  font-weight: 400;
  max-width: 600px;
  margin: 0 auto 2.5rem;
  letter-spacing: -0.005em;
}
.ap-cta-row {
  display: flex;
  gap: 0.8rem;
  justify-content: center;
  flex-wrap: wrap;
}
.ap-btn-primary {
  display: inline-block;
  background: var(--accent);
  color: #fff;
  padding: 0.75rem 1.5rem;
  border-radius: 980px;
  font-size: 0.95rem;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  border: none;
  transition: all 0.2s ease;
}
.ap-btn-primary:hover { background: var(--accent-2); transform: translateY(-1px); }
.ap-btn-secondary {
  display: inline-block;
  background: transparent;
  color: var(--accent);
  padding: 0.75rem 1.5rem;
  border-radius: 980px;
  font-size: 0.95rem;
  font-weight: 500;
  cursor: pointer;
  border: 1px solid var(--line-2);
  transition: all 0.2s ease;
}
.ap-btn-secondary:hover { background: rgba(0,113,227,0.08); }

/* ============ Conversation Picker ============ */
.ap-section {
  max-width: 980px;
  margin: 0 auto 3rem;
  padding: 0 1.5rem;
}
.ap-section-label {
  text-align: center;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--label);
  letter-spacing: -0.005em;
  margin-bottom: 1.8rem;
}
.ap-conv-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
}
.ap-conv-card {
  background: #fff;
  border-radius: var(--radius-l);
  padding: 1.4rem 1.2rem;
  border: 1px solid var(--line);
  cursor: pointer;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  text-align: left;
  min-height: 130px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  position: relative;
  overflow: hidden;
}
.ap-conv-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 12px 28px rgba(0,0,0,0.08);
  border-color: var(--accent);
}
.ap-conv-card.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent), 0 8px 20px rgba(0,113,227,0.12);
}
.ap-conv-card .num {
  font-family: "Inter Tight", sans-serif;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--label-3);
}
.ap-conv-card .preview {
  font-size: 0.95rem;
  font-weight: 500;
  color: var(--label);
  line-height: 1.35;
  margin-top: 0.5rem;
}
.ap-conv-card .meta {
  display: flex;
  justify-content: space-between;
  margin-top: 1rem;
  font-size: 0.7rem;
  color: var(--label-3);
}

/* ============ Chat Panel ============ */
.ap-chat {
  background: #fff;
  border-radius: var(--radius-xl);
  border: 1px solid var(--line);
  margin: 0 auto 2rem;
  max-width: 820px;
  overflow: hidden;
  box-shadow: 0 4px 14px rgba(0,0,0,0.04);
}
.ap-chat-header {
  padding: 1rem 1.4rem;
  border-bottom: 1px solid var(--line);
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.ap-chat-header .title {
  font-size: 0.95rem;
  font-weight: 600;
}
.ap-chat-header .badge {
  background: var(--bg-2);
  color: var(--label-2);
  font-size: 0.7rem;
  padding: 0.25rem 0.65rem;
  border-radius: 980px;
  font-weight: 500;
}

.ap-msg-stream {
  padding: 1.4rem;
  max-height: 420px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 1.2rem;
}
.ap-msg {
  display: flex;
  gap: 0.7rem;
  animation: ap-msg-in 0.4s ease both;
}
@keyframes ap-msg-in {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: translateY(0); }
}
.ap-msg.user { flex-direction: row-reverse; }
.ap-avatar {
  width: 30px; height: 30px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 14px;
  font-weight: 600;
  color: #fff;
}
.ap-avatar.bot { background: linear-gradient(135deg, var(--accent), #5856d6); }
.ap-avatar.user { background: linear-gradient(135deg, #ff9500, #ff2d55); }
.ap-bubble {
  background: var(--bg-2);
  padding: 0.75rem 1rem;
  border-radius: 18px;
  max-width: 75%;
  font-size: 0.95rem;
  line-height: 1.45;
  color: var(--label);
  word-wrap: break-word;
}
.ap-msg.user .ap-bubble {
  background: var(--accent);
  color: #fff;
}
.ap-em {
  display: inline-block;
  font-size: 0.65rem;
  padding: 0.15rem 0.55rem;
  border-radius: 980px;
  margin-top: 0.6rem;
  font-weight: 500;
  letter-spacing: 0.02em;
}
.ap-em.frustrated { background: rgba(255,59,48,0.12); color: #d70015; }
.ap-em.urgent     { background: rgba(255,149,0,0.15); color: #b25000; }
.ap-em.confused   { background: rgba(0,113,227,0.12);  color: #003a99; }
.ap-em.happy      { background: rgba(52,199,89,0.14);  color: #1f7a36; }
.ap-em.neutral    { background: rgba(0,0,0,0.06);      color: var(--label-2); }

.ap-chat-empty {
  text-align: center;
  padding: 3rem 2rem;
  color: var(--label-3);
  font-size: 0.9rem;
}
.ap-chat-empty .symbol {
  font-size: 2.5rem;
  color: var(--label-3);
  margin-bottom: 0.5rem;
}

/* ============ Input Bar ============ */
.ap-input-bar {
  border-top: 1px solid var(--line);
  padding: 0.8rem 1rem;
  display: flex;
  gap: 0.6rem;
  align-items: center;
  background: #fff;
}
.stChatInput {
  flex: 1;
}
.stChatInput textarea {
  border-radius: 22px !important;
  border: 1px solid var(--line-2) !important;
  background: var(--bg-2) !important;
  padding: 0.7rem 1rem !important;
  font-size: 0.95rem !important;
  color: var(--label) !important;
  font-family: "Inter", sans-serif !important;
}
.stChatInput textarea:focus {
  border-color: var(--accent) !important;
  box-shadow: 0 0 0 3px rgba(0,113,227,0.12) !important;
  background: #fff !important;
}

/* ============ Side Panel ============ */
button[data-testid="baseButton-headerNoSidebar"] + div button[kind="header"],  /* hide */
.streamlit-expanderHeader { display: none; }

/* ============ Apple-style Badge / Chip ============ */
.ap-chip {
  display: inline-block;
  background: var(--bg-2);
  color: var(--label);
  font-size: 0.72rem;
  padding: 0.3rem 0.7rem;
  border-radius: 980px;
  margin: 0.2rem;
  font-weight: 500;
}
.ap-chip.accent { background: var(--accent); color: #fff; }

/* ============ Toast ============ */
div[data-testid="stToast"] {
  background: var(--label) !important;
  color: #fff !important;
  border-radius: 14px !important;
  font-size: 0.85rem !important;
  font-family: "Inter", sans-serif !important;
}

/* ============ Responsive ============ */
@media (max-width: 768px) {
  .ap-conv-grid { grid-template-columns: repeat(2, 1fr); }
  .ap-hero { padding: 2rem 1rem; }
}
@media (max-width: 480px) {
  .ap-conv-grid { grid-template-columns: 1fr; }
}

/* Hide streamlit's default form/separator visuals */
hr { display: none; }
</style>
""", unsafe_allow_html=True)

# ============ Top Nav ============
st.markdown("""
<div class="ap-nav">
  <div class="ap-nav-inner">
    <div class="ap-logo"><span class="ap-logo-icon"></span>SkillBuddy</div>
    <div class="ap-nav-links">
      <span>对话</span>
      <span>画像</span>
      <span>设置</span>
    </div>
  </div>
</div>
""", unsafe_allow_html=True)

# ============ Hero ============
st.markdown("""
<div class="ap-hero">
  <div class="ap-eyebrow">SkillHub · 智能助手</div>
  <h1 class="ap-title">让对话，<em>更有温度。</em></h1>
  <p class="ap-tagline">六个独立对话空间。十六种人设匹配。两层记忆缓存。一个保持沉默的守夜人。</p>
  <div class="ap-cta-row">
    <button class="ap-btn-primary" onclick="document.querySelector('[data-testid=stChatInput] textarea').focus()">开始对话</button>
    <button class="ap-btn-secondary">了解更多</button>
  </div>
</div>
""", unsafe_allow_html=True)

# ============ 流程图入口（独立 popover）============
with st.popover("查看 9-泳道 流程图 →", use_container_width=False):
    html_path = Path(__file__).parent / "flow_diagram.html"
    if html_path.exists():
        import streamlit.components.v1 as components
        components.html(html_path.read_text(encoding="utf-8"), height=2000, scrolling=True)
    else:
        st.error(f"未找到流程图文件：{html_path}")

# ============ Identity Strip (one-line, Apple-y) ============
_, col_mid, col_right = st.columns([1, 2, 1])
with col_mid:
    with st.popover("登录 / 切换身份", use_container_width=True):
        user_id = st.text_input("用户", "alice", key="ap_uid")
        role = st.selectbox("角色", ["user", "developer", "admin"], key="ap_role")
        if st.button("颁发 Token", use_container_width=True, key="ap_issue"):
            st.session_state["token"] = issue_token(user_id, role)
            st.toast("Token 已签发", icon="")
        token = st.text_input("Token", st.session_state.get("token",""), type="password", key="ap_token")
        info = verify_token(token) if token else None
        if info:
            st.success(f"已登录 · {info['user_id']} · {info['role']} · 剩 {info.get('exp_human','—')}")
        else:
            st.info("请先签发并粘贴 Token")

# Use session-held user info without forcing re-entry
info = verify_token(st.session_state.get("token","")) if st.session_state.get("token","") else None
if not info:
    info = None  # visitor mode
user_id = st.session_state.get("ap_uid", "alice")
role = st.session_state.get("ap_role", "user")
graph = get_graph()

# ============ Conversation Picker (grid of cards, Apple-style) ============
st.markdown('<div class="ap-section">', unsafe_allow_html=True)
st.markdown('<div class="ap-section-label">选择一个对话继续</div>', unsafe_allow_html=True)
st.markdown('<div class="ap-conv-grid">', unsafe_allow_html=True)

TAB_COUNT = 6
HOT_QS = [
    "如何上传一个 Skill 到市场？",
    "SkillBuddy 支持哪些部署方式？",
    "怎么申请成为 Skill 开发者？",
    "Skill 调用报 401 怎么排查？",
    "如何查看 Token 是否过期？",
    "反馈评分数据怎么看？",
]

# Initialize selection in session
if "active_tab" not in st.session_state:
    st.session_state["active_tab"] = 0
if "threads" not in st.session_state:
    st.session_state["threads"] = {
        f"t-{i}": {"messages": [], "user_id": user_id, "token": st.session_state.get("token",""), "soul_id": "skill_companion"}
        for i in range(TAB_COUNT)
    }

cols = st.columns(3, gap="small")
for i in range(TAB_COUNT):
    with cols[i % 3]:
        tid = f"t-{i}"
        sess = st.session_state["threads"][tid]
        # Preview: last user message truncated
        preview = "尚未开始对话"
        if sess["messages"]:
            for m in reversed(sess["messages"]):
                if isinstance(m, HumanMessage):
                    preview = m.content
                    break
        active_class = "active" if st.session_state["active_tab"] == i else ""
        msg_count = len(sess["messages"])
        # Use a container with on_click workaround - render via button
        if st.button(f"对话 {i+1:02d}\n{preview[:18]}…\n{msg_count} 条 · {HOT_QS[i % len(HOT_QS)][:12]}…", key=f"pick_{i}", use_container_width=True):
            st.session_state["active_tab"] = i
            st.rerun()

st.markdown('</div></div>', unsafe_allow_html=True)

# ============ Active Chat Panel ============
active_idx = st.session_state["active_tab"]
tid = f"t-{active_idx}"
sess = st.session_state["threads"][tid]
config = {"configurable": {"thread_id": tid}}

EMOTION_MAP = {
    "frustrated": ("frustrated", "😤"),
    "urgent":     ("urgent",     "⚡"),
    "confused":   ("confused",   "🤔"),
    "happy":      ("happy",      "✦"),
    "neutral":    ("neutral",    ""),
}

st.markdown(f'<div class="ap-section">', unsafe_allow_html=True)
st.markdown(f"""
<div class="ap-chat">
  <div class="ap-chat-header">
    <div class="title">对话 {active_idx+1:02d}</div>
    <div class="badge">独立 thread · {tid}</div>
  </div>
  <div class="ap-msg-stream">
""", unsafe_allow_html=True)

if sess["messages"]:
    for m in sess["messages"]:
        if isinstance(m, HumanMessage):
            st.markdown(f"""
<div class="ap-msg user">
  <div class="ap-avatar user">U</div>
  <div class="ap-bubble">{m.content}</div>
</div>
""", unsafe_allow_html=True)
        else:
            content = m.content
            badge = ""
            if "[emotion=" in content:
                try:
                    em = content.split("[emotion=",1)[1].split("]",1)[0]
                    em_class, em_emoji = EMOTION_MAP.get(em, ("neutral",""))
                    badge = f'<span class="ap-em {em_class}">{em_emoji} {em}</span>'
                    content = content.replace(f"[emotion={em}]","").strip()
                except Exception:
                    pass
            st.markdown(f"""
<div class="ap-msg">
  <div class="ap-avatar bot">B</div>
  <div class="ap-bubble">{content}{badge}</div>
</div>
""", unsafe_allow_html=True)
else:
    st.markdown("""
<div class="ap-chat-empty">
  <div class="symbol">✦</div>
  <div>选择下方快捷提问，或直接键入消息开始。</div>
</div>
""", unsafe_allow_html=True)

st.markdown('</div>', unsafe_allow_html=True)  # /ap-msg-stream

# Quick questions row (chips)
st.markdown('<div style="padding: 0.6rem 1rem; border-top:1px solid var(--line); background:var(--bg-2); display:flex; gap:0.4rem; flex-wrap:wrap;">', unsafe_allow_html=True)
hot_for_active = HOT_QS[:3] if active_idx < 3 else HOT_QS[3:]
chip_cols = st.columns(len(hot_for_active))
for ci, q in enumerate(hot_for_active):
    with chip_cols[ci]:
        if st.button(q[:14] + ("…" if len(q) > 14 else ""), key=f"chip_{active_idx}_{ci}", use_container_width=True):
            sess["messages"].append(HumanMessage(content=q))
            st.rerun()
st.markdown('</div>', unsafe_allow_html=True)

# Input
user_input = st.chat_input(f"发给对话 {active_idx+1:02d}…", key="ap_in")
if user_input:
    sess["messages"].append(HumanMessage(content=user_input))
    state = {
        "messages": sess["messages"],
        "token": sess.get("token",""),
        "thread_id": tid,
        "user_id": sess["user_id"],
        "soul_id": sess["soul_id"],
        "role": role,
    }
    with st.spinner(""):
        try:
            out = asyncio.run(graph.ainvoke(state, config))
            sess["messages"] = out.get("messages", sess["messages"])
        except Exception as e:
            sess["messages"].append(AIMessage(content=f"[ERROR] {e}"))
    st.rerun()

st.markdown('</div>', unsafe_allow_html=True)  # /ap-chat
st.markdown('</div>', unsafe_allow_html=True)  # /ap-section

# ============ Rating Bar (Apple-style segmented) ============
if sess["messages"]:
    st.markdown(f"""
<div class="ap-section" style="text-align:center;">
  <div style="font-size:0.85rem;color:var(--label-2);margin-bottom:0.7rem;">这一轮的回应如何？</div>
</div>
""", unsafe_allow_html=True)
    rcols = st.columns(5)
    for i, c in enumerate(rcols, start=1):
        with c:
            if st.button(f"{'★' * i}", key=f"ap_fb_{active_idx}_{i}", use_container_width=True):
                try:
                    from tools.feedback import submit_feedback
                    submit_feedback.invoke({
                        "user_id": sess["user_id"],
                        "thread_id": tid,
                        "rating": i,
                        "comment": "",
                    })
                    st.toast(f"已记录 {i}★")
                except Exception as e:
                    st.toast(f"失败 · {e}")

# ============ Profile strip (if signed in) ============
if info:
    lt = get_long_term_memory().get(info["user_id"]) or {}
    persona = lt.get("persona") or {}
    if persona or lt.get("emotion"):
        st.markdown('<div class="ap-section" style="text-align:center;">', unsafe_allow_html=True)
        st.markdown('<div class="ap-section-label">已识别的画像</div>', unsafe_allow_html=True)
        chips = "".join([f'<span class="ap-chip">{k}·{v}</span>' for k,v in persona.items() if v])
        st.markdown(f'<div>{chips}<span class="ap-chip accent">emotion · {lt.get("emotion","neutral")}</span></div>', unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)
