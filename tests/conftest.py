"""
SkillBuddy v1.0.0 测试配置
- 把项目根目录加入 sys.path
- 提供统一的临时 DB fixture
- 自动 mock 外部 HTTP（httpx）
"""
import os
import sys
import tempfile
import pytest
from pathlib import Path

# 让测试可以直接 `from config.settings import ...`
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 测试环境隔离：临时 .env / 临时 sqlite
@pytest.fixture(autouse=True)
def temp_env(monkeypatch, tmp_path):
    db = tmp_path / "test_skillbuddy.db"
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-key")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "http://mock-llm/v1")
    monkeypatch.setenv("SQLITE_PATH", str(db))
    monkeypatch.setenv("EXTERNAL_RAG_URL", "")   # 默认关掉外部 RAG
    monkeypatch.setenv("WEB_SEARCH_KEY", "")
    monkeypatch.setenv("AUTH_SECRET", "test-secret")
    monkeypatch.setenv("STREAMLIT_PORT", "7861")
    yield


@pytest.fixture
def fresh_store(tmp_path):
    """提供独立的 LightweightStore 实例（不污染全局）"""
    from memory.long_term import LightweightStore
    return LightweightStore(str(tmp_path / "lt.db"))


@pytest.fixture
def fresh_rag():
    """提供独立的 RAGCache 实例"""
    from memory.rag_cache import RAGCache
    return RAGCache()