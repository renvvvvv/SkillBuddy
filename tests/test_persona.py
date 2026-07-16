"""Soul / Persona 单元测试"""
import pytest

from persona.souls import SOUL_LIBRARY, get_soul, render_soul_prompt
from persona.recognizer import recognize_persona


class TestSouls:
    def test_library_has_6_active(self):
        """v1.0.0 启用 6 个 soul"""
        assert len(SOUL_LIBRARY) >= 6

    def test_get_soul_known(self):
        s = get_soul("veteran_engineer")
        assert s["name"] == "老赵"
        assert "scenario" in s
        assert "forbidden" in s
        assert len(s["forbidden"]) > 0

    def test_get_soul_unknown_fallback(self):
        """未知 soul 降级到默认"""
        s = get_soul("nonexistent_soul_xxx")
        assert s["name"] == "小慧"
        assert s["scenario"] == "通用技能问答"

    def test_render_soul_prompt_includes_name(self):
        s = get_soul("data_analyst")
        prompt = render_soul_prompt(s, persona_recognized=False)
        assert "小数" in prompt
        assert "禁用" in prompt or "禁止" in prompt

    def test_render_soul_prompt_with_persona(self):
        s = get_soul("newbie_pal")
        prompt = render_soul_prompt(s, persona_recognized=True)
        assert "已识别" in prompt


class TestRecognizer:
    def test_recognize_developer(self):
        msgs = [{"content": "这个 git merge 冲突怎么解？api 也报错了"}]
        p = recognize_persona(msgs)
        assert p["role"] == "developer"

    def test_recognize_manager(self):
        msgs = [{"content": "团队本周进度和资源排期怎么样？"}]
        p = recognize_persona(msgs)
        assert p["role"] == "manager"

    def test_recognize_newbie(self):
        msgs = [{"content": "我是小白，第一次用，怎么搞？"}]
        p = recognize_persona(msgs)
        assert p["role"] == "newbie"

    def test_recognize_empty(self):
        p = recognize_persona([])
        assert p["role"] == "unknown"

    def test_recognize_language_zh(self):
        msgs = [{"content": "这是一个纯中文问题，没有任何英文"}]
        p = recognize_persona(msgs)
        assert p["language"] == "zh"

    def test_recognize_style_brief(self):
        msgs = [{"content": "hi"}, {"content": "ok"}, {"content": "嗯"}]
        p = recognize_persona(msgs)
        assert p["style"] == "brief"

    def test_recognize_style_detailed(self):
        msgs = [{"content": "我今天碰到一个问题想请教一下，是关于如何在 SkillHub 平台上发布一个 Skill 的详细流程"}]
        p = recognize_persona(msgs)
        assert p["style"] == "detailed"