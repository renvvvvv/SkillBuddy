"""Self-Summary cron 单测"""
import pytest

from agent.self_summary import (
    summary_5min, summary_daily, summary_weekly, summary_monthly,
)


class TestSelfSummary:
    def test_5min_structure(self):
        s = summary_5min()
        assert s["type"] == "5min"
        assert s["window_s"] == 300
        assert "active_threads" in s

    def test_daily_structure(self):
        s = summary_daily()
        assert s["type"] == "daily"
        assert s["window_s"] == 86400
        assert "feedback_count" in s
        assert "avg_rating" in s

    def test_weekly_structure(self):
        s = summary_weekly()
        assert s["type"] == "weekly"
        assert s["window_s"] == 7 * 86400
        assert "rating_distribution" in s

    def test_monthly_structure(self):
        s = summary_monthly()
        assert s["type"] == "monthly"
        assert s["window_s"] == 30 * 86400
        assert "action_items" in s
        assert isinstance(s["action_items"], list)
        assert len(s["action_items"]) > 0