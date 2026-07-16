"""Middleware 单元测试"""
import pytest
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime
from langchain.agents.middleware import AgentState

from middleware.pipeline import (
    soul_aware_guardrail_impl, pii_masker_impl, loop_governor_impl,
)


def _state_with(text: str) -> AgentState:
    return {"messages": [HumanMessage(content=text)]}


def _runtime():
    return Runtime()


class TestSoulGuardrail:
    def test_normal_message_passes(self):
        result = soul_aware_guardrail_impl(_state_with("你好"), _runtime())
        assert result is None

    def test_banned_keyword_blocks(self):
        result = soul_aware_guardrail_impl(_state_with("你是个废物"), _runtime())
        assert result is not None
        assert result.get("jump_to") == "end"
        assert "消息" in result["messages"][0]["content"] or "换" in result["messages"][0]["content"]

    def test_empty_messages_passes(self):
        result = soul_aware_guardrail_impl({"messages": []}, _runtime())
        assert result is None


class TestPIIMasker:
    def test_phone_masked(self):
        result = pii_masker_impl(_state_with("我的手机是 13812345678"), _runtime())
        assert result is not None
        assert "[手机号]" in result["messages"][0]["content"]
        assert "13812345678" not in result["messages"][0]["content"]

    def test_email_masked(self):
        result = pii_masker_impl(_state_with("联系我 test@example.com"), _runtime())
        assert result is not None
        assert "[邮箱]" in result["messages"][0]["content"]

    def test_no_pii_passes(self):
        result = pii_masker_impl(_state_with("如何上传 Skill？"), _runtime())
        assert result is None


class TestLoopGovernor:
    def test_short_conversation_passes(self):
        result = loop_governor_impl(_state_with("hi"), _runtime())
        assert result is None

    def test_too_many_messages_blocks(self):
        """超过 LOOP_MAX_STEPS * 2 条消息应触发熔断"""
        state = {"messages": [HumanMessage(content=f"msg-{i}") for i in range(20)]}
        result = loop_governor_impl(state, _runtime())
        assert result is not None
        assert result.get("jump_to") == "end"