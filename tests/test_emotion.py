"""
情绪识别 v1.1.0 测试
- 外部 7 类 API 映射（mock httpx）
- 降级链：外部 API 失败 → 关键词 → neutral
- 完整覆盖 5 类 SkillBuddy 情绪
"""
import json
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
import httpx

from tools.emotion import (
    rule_based_emotion,
    external_emotion_api,
    detect_emotion,
    detect_emotion_sync,
    EXTERNAL_7_TO_5,
    SKILLBUDDY_EMOTIONS,
)
import tools.emotion as emotion_mod


# ============ 测试数据 ============
EXTERNAL_API_RESPONSES = {
    # 中文 angry 文本 → 7 类 angry → 5 类 frustrated
    ("你们太过分了，我要投诉！", "angry"): {"label": "angry",    "confidence": 0.92, "risk_level": "high",   "action": "escalate_to_human_priority"},
    ("这服务真让人恶心",         "disgust"):{"label": "disgust",  "confidence": 0.88, "risk_level": "high",   "action": "escalate_to_human_priority"},
    ("等了三天还没发货",         "sad"):    {"label": "sad",      "confidence": 0.85, "risk_level": "medium", "action": "empathize_and_solve"},
    ("担心商品有质量问题",       "fear"):   {"label": "fear",     "confidence": 0.78, "risk_level": "medium", "action": "empathize_then_escalate"},
    ("感谢客服小姐姐~",         "happy"):  {"label": "happy",    "confidence": 0.95, "risk_level": "low",    "action": "normal_reply"},
    ("哇，这么快就到了！",       "surprise"):{"label":"surprise","confidence": 0.82, "risk_level": "low",    "action": "normal_reply"},
    ("请问发货时间？",           "neutral"):{"label": "neutral",  "confidence": 0.60, "risk_level": "low",    "action": "normal_reply"},
}


def _mock_response(label, conf, risk, action):
    """构造 httpx Response mock - 异步 post 返回的真实对象"""
    from unittest.mock import MagicMock
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "label": label, "confidence": conf, "risk_level": risk, "action": action,
        "all_probs": {}, "model_votes": {}, "latency_ms": 73.0,
    }
    resp.raise_for_status.return_value = None
    return resp


async def _async_return(value):
    """让 MagicMock 在 await 时返回 value（httpx.Response 必须以协程形式 await）"""
    return value


class TestEmotionMapping:
    """测试 7→5 类映射表本身的正确性"""

    @pytest.mark.parametrize("label_7,expected_5", [
        ("angry",    "frustrated"),
        ("disgust",  "frustrated"),
        ("sad",      "confused"),
        ("fear",     "confused"),
        ("happy",    "happy"),
        ("surprise", "urgent"),
        ("neutral",  "neutral"),
    ])
    def test_all_7_mapped_to_5(self, label_7, expected_5):
        assert EXTERNAL_7_TO_5[label_7] == expected_5
        assert EXTERNAL_7_TO_5[label_7] in SKILLBUDDY_EMOTIONS

    def test_no_unknown_labels(self):
        """所有 7 类标签都必须被映射"""
        required = {"happy", "angry", "sad", "fear", "disgust", "surprise", "neutral"}
        assert set(EXTERNAL_7_TO_5.keys()) >= required

    def test_no_5_class_label_lost(self):
        """每个 SkillBuddy 5 类必须由至少一个外部 7 类支撑"""
        from collections import Counter
        counts = Counter(EXTERNAL_7_TO_5.values())
        for emo in SKILLBUDDY_EMOTIONS:
            assert counts.get(emo, 0) >= 1, f"{emo} 无来源"


class TestRuleBasedEmotion:
    """原 L2 关键词规则（v1.0.0 保留）"""

    @pytest.mark.parametrize("text,expected", [
        ("这个功能气死我了，完全没用",     "frustrated"),
        ("太过分了！我要投诉！",            "frustrated"),
        ("紧急！在线等，帮忙催一下",        "urgent"),
        ("马上！立刻！催一下",              "urgent"),
        ("不懂，怎么回事",                   "confused"),
        ("担心商品有质量问题",             "confused"),
        ("太棒了！谢谢，给力！",             "happy"),
        ("请问如何上传 Skill？",            "neutral"),
    ])
    def test_keywords(self, text, expected):
        assert rule_based_emotion(text)["emotion"] == expected

    def test_rule_metadata(self):
        e = rule_based_emotion("垃圾")
        assert e["confidence"] == 0.6
        assert e["method"] == "rule"

    def test_rule_default(self):
        e = rule_based_emotion("XXXXXX")
        assert e["emotion"] == "neutral"
        assert e["method"] == "rule-default"


class TestExternalAPISuccess:
    """外部 API 成功路径（mock httpx）"""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("text,label_7", [
        ("你们太过分了，我要投诉！", "angry"),
        ("这服务真让人恶心",         "disgust"),
        ("等了三天还没发货",         "sad"),
        ("担心商品有质量问题",       "fear"),
        ("感谢客服小姐姐~",         "happy"),
        ("哇，这么快就到了！",       "surprise"),
        ("请问发货时间？",           "neutral"),
    ])
    async def test_all_7_classes_through_api(self, text, label_7):
        resp = _mock_response(label_7, 0.9, "low", "normal_reply")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = await external_emotion_api(text)
        assert result is not None
        assert result["emotion_7class"] == label_7
        assert result["method"] == "external-api"
        assert result["emotion"] in SKILLBUDDY_EMOTIONS
        assert result["latency_ms_total"] >= 0

    @pytest.mark.asyncio
    async def test_external_api_attaches_7class_label(self):
        """验证 7→5 映射通过 API 落地"""
        resp = _mock_response("angry", 0.95, "high", "escalate_to_human_priority")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = await external_emotion_api("你们太过分了")
        assert result["emotion"] == "frustrated"   # 7 angry → 5 frustrated
        assert result["risk_level"] == "high"
        assert result["action"] == "escalate_to_human_priority"


class TestExternalAPIFailure:
    """外部 API 失败 → L2/L3 降级"""

    @pytest.mark.asyncio
    async def test_timeout_returns_none(self):
        with patch.object(httpx.AsyncClient, "post",
                          new=AsyncMock(side_effect=httpx.TimeoutException("slow"))):
            result = await external_emotion_api("什么文本都行")
        assert result is None

    @pytest.mark.asyncio
    async def test_http_error_returns_none(self):
        resp = AsyncMock()
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "500", request=AsyncMock(), response=AsyncMock(status_code=500)
        )
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = await external_emotion_api("...")
        assert result is None

    @pytest.mark.asyncio
    async def test_connection_error_returns_none(self):
        with patch.object(httpx.AsyncClient, "post",
                          new=AsyncMock(side_effect=httpx.ConnectError("dns fail"))):
            result = await external_emotion_api("...")
        assert result is None

    @pytest.mark.asyncio
    async def test_empty_url_returns_none(self):
        """无配置 URL 时直接 None"""
        with patch.object(emotion_mod, "EMOTION_API_URL", ""):
            result = await external_emotion_api("...")
        assert result is None


class TestDetectEmotionFallback:
    """主入口：3 级降级链"""

    @pytest.mark.asyncio
    async def test_external_api_hit(self, temp_env):
        """场景：外部 API 成功"""
        resp = _mock_response("angry", 0.9, "high", "escalate_to_human_priority")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = json.loads(await detect_emotion.ainvoke({"text": "太过分了", "user_id": "test1"}))
        assert result["emotion"] == "frustrated"
        assert result["method"] == "external-api"
        assert result["ttl_seconds"] == 3600

    @pytest.mark.asyncio
    async def test_fallback_to_rule_keyword(self, temp_env):
        """场景：外部 API 不可用，关键词命中 frustrated"""
        with patch.object(emotion_mod, "external_emotion_api", new=AsyncMock(return_value=None)):
            result = json.loads(await detect_emotion.ainvoke({"text": "气死我了崩溃", "user_id": "test2"}))
        assert result["emotion"] == "frustrated"
        assert result["method"] == "rule"

    @pytest.mark.asyncio
    async def test_fallback_to_neutral_when_nothing_matches(self, temp_env):
        """场景：外部挂 + 无关键词 → neutral"""
        with patch.object(emotion_mod, "external_emotion_api", new=AsyncMock(return_value=None)):
            result = json.loads(await detect_emotion.ainvoke({"text": "请问", "user_id": "test3"}))
        assert result["emotion"] == "neutral"
        assert result["method"] == "fallback-neutral"

    @pytest.mark.asyncio
    async def test_persist_with_user_id(self, temp_env):
        """带 user_id 时会写入长期记忆"""
        resp = _mock_response("happy", 0.9, "low", "normal_reply")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            raw = await detect_emotion.ainvoke({"text": "谢谢", "user_id": "persist_user"})
        result = json.loads(raw) if isinstance(raw, str) else raw
        assert isinstance(result, dict), f"expect dict, got {type(result).__name__}: {result!r}"
        assert result["emotion"] == "happy"

        # 读回来验证
        from memory.long_term import get_long_term_memory
        lt = get_long_term_memory().get("persist_user")
        assert lt is not None
        # emotion 字段是 nested dict {emotion, confidence, method}
        emo_blob = lt.get("emotion")
        assert emo_blob is not None
        assert emo_blob["emotion"] == "happy"

    @pytest.mark.asyncio
    async def test_no_user_id_no_persist(self, temp_env):
        """不带 user_id 不写库"""
        resp = _mock_response("happy", 0.9, "low", "normal_reply")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = json.loads(await detect_emotion.ainvoke({"text": "thanks"}))
        assert result["emotion"] == "happy"

        from memory.long_term import get_long_term_memory
        # 不应该写入匿名用户
        assert get_long_term_memory().get("") is None


class TestSyncWrapper:
    """同步便捷接口（降级链同 async）"""

    def test_sync_external_hit(self):
        resp = _mock_response("fear", 0.88, "medium", "empathize_then_escalate")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = detect_emotion_sync("担心")
        assert result["emotion"] == "confused"  # fear → confused
        assert result["method"] == "external-api"

    def test_sync_fallback_rule(self):
        with patch.object(emotion_mod, "external_emotion_api", return_value=None):
            # 直接绕过 async 用 mock 替换
            import asyncio
            async def fake_return_none(*a, **k): return None
            with patch.object(emotion_mod, "external_emotion_api", new=fake_return_none):
                result = detect_emotion_sync("糟糕，崩溃")
        assert result["emotion"] == "frustrated"
        assert result["method"] == "rule"

    def test_sync_fallback_neutral(self):
        async def fake_return_none(*a, **k): return None
        with patch.object(emotion_mod, "external_emotion_api", new=fake_return_none):
            result = detect_emotion_sync("不知道说啥好")
        assert result["emotion"] == "neutral"
        assert result["method"] == "fallback-neutral"


class TestEndToEndFlow:
    """端到端：输入 → 三级降级 → 输出"""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("text,expected_5", [
        ("你们太过分了，我要投诉！",     "frustrated"),   # angry → frustrated
        ("这服务真让人恶心",             "frustrated"),   # disgust → frustrated
        ("等了三天还没发货，太失望了", "confused"),     # sad → confused
        ("担心商品有质量问题",           "confused"),     # fear → confused
        ("感谢客服小姐姐~",             "happy"),
        ("哇，这么快就到了！",           "urgent"),       # surprise → urgent
        ("请问发货时间？",               "neutral"),
    ])
    async def test_e2e_through_external(self, text, expected_5, temp_env):
        """端到端：mock API 命中 → 7→5 映射"""
        # 找到该文本对应的 7 类标签
        inv = {v: k for k, v in EXTERNAL_7_TO_5.items()}
        # 从 expected_5 反推一个 7 类
        for k, v in EXTERNAL_7_TO_5.items():
            if v == expected_5:
                label_7 = k
                break
        else:
            label_7 = "neutral"

        resp = _mock_response(label_7, 0.9, "low", "normal_reply")
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=resp)):
            result = json.loads(await detect_emotion.ainvoke({"text": text}))
        assert result["emotion"] == expected_5
