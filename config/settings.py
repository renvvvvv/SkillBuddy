"""
SkillBuddy v1.0.0 - 全局配置
标准版：单 Docker / 2GB 磁盘 / 1.5GB 内存 / 2 核 CPU
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ============== 路径 ==============
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
LOG_DIR = PROJECT_ROOT / "logs"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ============== LLM ==============
DASHSCOPE_BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")

# MiniMax-M3 主模型（OpenAI 兼容端点）
MINIMAX_BASE_URL = os.getenv("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1")
MINIMAX_API_KEY  = os.getenv("MINIMAX_API_KEY", "")
MINIMAX_MODEL    = os.getenv("MINIMAX_MODEL", "MiniMax-M3")

LLM_MAIN = os.getenv("LLM_MAIN", "MiniMax-M3")           # 主模型（深度思考）
LLM_FAST = os.getenv("LLM_FAST", "MiniMax-M3")           # 快模型（默认走主模型）
LLM_BASE_URL = os.getenv("LLM_BASE_URL", MINIMAX_BASE_URL)
LLM_API_KEY  = os.getenv("LLM_API_KEY",  MINIMAX_API_KEY or DASHSCOPE_API_KEY)
LLM_MODEL    = os.getenv("LLM_MODEL",    MINIMAX_MODEL if MINIMAX_API_KEY else "qwen3-max")

EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-v4")
EMBED_DIM = 1024

# ============== 外部 API ==============
EXTERNAL_RAG_URL = os.getenv("EXTERNAL_RAG_URL", "")  # 外部 RAG 知识库 API
EXTERNAL_RAG_KEY = os.getenv("EXTERNAL_RAG_KEY", "")
WEB_SEARCH_URL = os.getenv("WEB_SEARCH_URL", "https://api.tavily.com/search")
WEB_SEARCH_KEY = os.getenv("WEB_SEARCH_KEY", "")
HUMAN_TICKET_URL = os.getenv("HUMAN_TICKET_URL", "")  # 人工工单系统

# ============== 外部情绪识别 API（v10_v1_ctx 模型）==============
# 支持 predict / predict_dialogue / batch_predict / healthz
# 返回字段：label / confidence / all_probs / risk_level / action / rule_override / used_ctx
EMOTION_API_URL  = os.getenv("EMOTION_API_URL", "https://myself-happen-interval-stamps.trycloudflare.com")
EMOTION_API_KEY  = os.getenv("EMOTION_API_KEY", "sk-emotion-demo-public-2026")
EMOTION_API_TIMEOUT = float(os.getenv("EMOTION_API_TIMEOUT", "5"))  # 5s 短超时，启动降级

# ============== 鉴权 ==============
AUTH_SECRET = os.getenv("AUTH_SECRET", "skillbuddy-dev-secret-change-me")
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "24"))

# ============== Loop Governor ==============
LOOP_MAX_STEPS = 6
LOOP_MAX_COST_CNY = 0.5
LOOP_MAX_LATENCY_S = 30
EMOTION_TTL_HOURS = 1  # 情绪状态有效期

# ============== 持久化 ==============
SQLITE_PATH = str(DATA_DIR / "skillbuddy.db")
SHORT_TERM_THREADS = 30  # SqliteSaver 短期会话预估上限
LONG_TERM_USERS = 30     # SqliteStore 长期用户上限

# ============== Soul Persona ==============
ACTIVE_SOULS = ["skill_companion", "veteran_engineer", "night_owl",
                "data_analyst", "newbie_pal", "manager_brief"]  # 16 中启用 6

# ============== Streamlit ==============
STREAMLIT_PORT = int(os.getenv("STREAMLIT_PORT", "7860"))