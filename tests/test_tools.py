"""Tools 单元测试（auth / feedback / escalate）"""
import json
import time
import pytest

from tools.auth import issue_token, verify_token
from tools.feedback import submit_feedback
from tools.rag_tool import escalate_to_human


class TestAuth:
    def test_issue_and_verify(self):
        tok = issue_token("u1", "developer")
        info = verify_token(tok)
        assert info["user_id"] == "u1"
        assert info["role"] == "developer"

    def test_verify_invalid(self):
        assert verify_token("garbage.token.xyz") is None

    def test_verify_tampered(self):
        tok = issue_token("u2", "user")
        # 改最后一位
        tampered = tok[:-1] + ("a" if tok[-1] != "a" else "b")
        assert verify_token(tampered) is None

    def test_default_role(self):
        tok = issue_token("u3")
        info = verify_token(tok)
        assert info["role"] == "user"


# 注：情绪相关测试已迁移到 tests/test_emotion.py 以兼容外部 API


class TestFeedback:
    def test_submit(self, temp_env):
        result = json.loads(submit_feedback.invoke({
            "user_id": "tester",
            "thread_id": "t-1",
            "rating": 5,
            "comment": "nice",
        }))
        assert result["status"] == "ok"
        assert result["rating"] == 5


class TestEscalate:
    def test_escalate_returns_ticket(self):
        result = json.loads(escalate_to_human.invoke({
            "user_id": "alice",
            "question": "如何申请权限？",
            "reason": "frustrated",
        }))
        assert result["ticket_id"].startswith("TKT-")
        assert result["status"] == "pending"
        assert result["user_id"] == "alice"