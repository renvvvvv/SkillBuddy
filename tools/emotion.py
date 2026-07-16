"""
Tools: 情绪识别（v1.1.0 升级 - 集成外部 7 类情绪 API）

三级降级链：
  L1 - 外部 7 类 API（happy/angry/sad/fear/disgust/surprise/neutral）
  L2 - 本地关键词规则（frustrated/urgent/confused/happy/neutral）
  L3 - 默认 neutral

外部 7 类 → SkillBuddy 5 类映射：
  angry + disgust        -> frustrated
  fear + sad             -> confused
  happy                  -> happy
  surprise               -> urgent
  neutral                -> neutral

TTL：1 小时，跟着账户走。
"""
import json
import time
import logging
from langchain_core.tools import tool
import httpx
from config.settings import (
    EMOTION_API_URL, EMOTION_API_KEY, EMOTION_API_TIMEOUT,
)
from memory.long_term import get_long_term_memory

logger = logging.getLogger("skillbuddy.emotion")

# ============== SkillBuddy 5 类（向下兼容） ==============
SKILLBUDDY_EMOTIONS = {"frustrated", "urgent", "confused", "happy", "neutral"}

# ============== 7→5 类映射（v1.1.0 新增） ==============
EXTERNAL_7_TO_5 = {
    "angry":    "frustrated",
    "disgust":  "frustrated",   # 厌恶归入不满
    "sad":      "confused",     # 失望/沮丧 → 困惑与无助
    "fear":     "confused",     # 担忧/害怕 → 同上
    "happy":    "happy",
    "surprise": "urgent",       # 意外 → 急切
    "neutral":  "neutral",
}

# ============== 本地关键词兜底（v1.0.0 保留） ==============
EMOTION_KEYWORDS = {
    "frustrated": ["气死", "不行", "没用", "垃圾", "崩溃", "烦死了", "什么破", "太过分", "投诉"],
    "urgent":     ["紧急", "马上", "立刻", "在线等", "催", "急", "赶紧"],
    "confused":   ["不懂", "不明白", "怎么回事", "怎么搞", "看不懂", "失望", "担心"],
    "happy":      ["谢谢", "非常好", "棒", "给力", "赞"],
}


# ============== L2 关键词规则 ==============
def rule_based_emotion(text: str) -> dict:
    """规则层兜底：快速判定"""
    text_lower = text.lower()
    for emo, kws in EMOTION_KEYWORDS.items():
        for kw in kws:
            if kw in text_lower:
                return {"emotion": emo, "confidence": 0.6, "method": "rule"}
    return {"emotion": "neutral", "confidence": 0.5, "method": "rule-default"}


# ============== L1 外部 API ==============
async def external_emotion_api(text: str, history: list = None) -> dict | None:
    """
    L1: 调外部 7 类情绪识别 API
    - 单句模式: POST /api/v1/predict  {text}
    - 多轮模式: POST /api/v1/predict_dialogue  {text, history}
    返回 5 类映射后的情绪 dict；失败/超时返回 None
    """
    if not EMOTION_API_URL or not EMOTION_API_KEY:
        return None

    # 优先用多轮 API（更准），有 history 时
    if history and len(history) > 0:
        url = f"{EMOTION_API_URL.rstrip('/')}/api/v1/predict_dialogue"
        payload = {"text": text[:2048], "history": history[-5:]}  # 上限 5 条
    else:
        url = f"{EMOTION_API_URL.rstrip('/')}/api/v1/predict"
        payload = {"text": text[:2048]}

    headers = {
        "X-API-Key": EMOTION_API_KEY,
        "Content-Type": "application/json",
    }

    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=EMOTION_API_TIMEOUT) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        label_7 = data.get("label", "neutral")
        conf = float(data.get("confidence", 0.5))

        # 7→5 映射
        label_5 = EXTERNAL_7_TO_5.get(label_7, "neutral")

        return {
            "emotion": label_5,
            "emotion_7class": label_7,
            "confidence": conf,
            "risk_level": data.get("risk_level", "low"),
            "action": data.get("action", "normal_reply"),
            "method": "external-api",
            "latency_ms_external": data.get("latency_ms", (time.time() - t0) * 1000),
            "latency_ms_total": (time.time() - t0) * 1000,
        }
    except httpx.TimeoutException:
        logger.warning(f"Emotion API timeout after {EMOTION_API_TIMEOUT}s")
        return None
    except httpx.HTTPStatusError as e:
        logger.warning(f"Emotion API HTTP {e.response.status_code}")
        return None
    except Exception as e:
        logger.warning(f"Emotion API error: {type(e).__name__}: {e}")
        return None


# ============== 主入口 ==============
@tool
async def detect_emotion(text: str, user_id: str = "") -> str:
    """
    检测用户情绪（3 级降级：外部 API → 关键词 → neutral）。
    入参：text 用户最新消息，user_id 用于关联账户（携带记忆）。
    返回：JSON 字符串，含 emotion / confidence / method / ttl_seconds。
    """
    result = None

    # L1: 外部 API 优先
    result = await external_emotion_api(text)

    # L2: 外部失败 → 关键词规则
    if result is None:
        rule = rule_based_emotion(text)
        if rule["emotion"] != "neutral":
            result = rule
        else:
            # L3: 全 neutral
            result = {"emotion": "neutral", "confidence": 0.5, "method": "fallback-neutral"}

    # 写入长期存储（带 TTL）
    if user_id:
        try:
            store = get_long_term_memory()
            store.put_emotion(user_id, {
                "emotion": result["emotion"],
                "confidence": result.get("confidence", 0.5),
                "method": result.get("method", "unknown"),
            })
        except Exception as e:
            logger.warning(f"Failed to persist emotion: {e}")

    result["ttl_seconds"] = 3600
    return json.dumps(result, ensure_ascii=False)


# ============== 异步便捷接口（供 dual_api chat 调用，避免 asyncio.run 陷阱） ==============
async def detect_emotion_async(text: str, user_id: str = "", history: list = None) -> dict:
    """
    异步版 — 走 L1→L2→L3 降级链，支持 history
    """
    flat_hist = []
    if history:
        for h in history[-5:]:
            if isinstance(h, dict):
                flat_hist.append(str(h.get("text", "")))
            else:
                flat_hist.append(str(h))

    # L1 外部 API（async）
    try:
        result = await external_emotion_api(text, history=flat_hist or None)
        if result is not None:
            if user_id:
                try:
                    store = get_long_term_memory()
                    store.put_emotion(user_id, {
                        "emotion": result["emotion"],
                        "confidence": result.get("confidence", 0.5),
                        "method": result.get("method", "unknown"),
                        "risk_level": result.get("risk_level", "low"),
                    })
                except Exception as e:
                    logger.warning(f"Failed to persist emotion: {e}")
            return result
    except Exception:
        pass

    # L2 关键词规则
    rule = rule_based_emotion(text)
    if rule["emotion"] != "neutral":
        return rule

    return {"emotion": "neutral", "confidence": 0.5, "method": "fallback-neutral"}


# ============== 同步便捷接口（供测试 / dual_api 单步调用） ==============
def detect_emotion_sync(text: str, user_id: str = "", history: list = None) -> dict:
    """
    同步版 — 走 L1→L2→L3 降级链，支持 history（多轮对话）
    history: [{role, text}, ...] 或 [str, ...]
    """
    import asyncio

    # 规范化 history 为纯文本列表
    flat_hist = []
    if history:
        for h in history[-5:]:
            if isinstance(h, dict):
                flat_hist.append(str(h.get("text", "")))
            else:
                flat_hist.append(str(h))

    # 先试 L1（外部 API）
    try:
        result = asyncio.run(external_emotion_api(text, history=flat_hist or None))
        if result is not None:
            # 写入长期记忆（带 TTL）
            if user_id:
                try:
                    store = get_long_term_memory()
                    store.put_emotion(user_id, {
                        "emotion": result["emotion"],
                        "confidence": result.get("confidence", 0.5),
                        "method": result.get("method", "unknown"),
                        "risk_level": result.get("risk_level", "low"),
                    })
                except Exception as e:
                    logger.warning(f"Failed to persist emotion: {e}")
            return result
    except Exception:
        pass

    # L2 关键词规则
    rule = rule_based_emotion(text)
    if rule["emotion"] != "neutral":
        return rule

    # L3 neutral fallback
    return {"emotion": "neutral", "confidence": 0.5, "method": "fallback-neutral"}
