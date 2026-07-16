"""
Persona Recognizer：基于历史消息推断用户画像（角色、语言、风格）
v1.0.0 简化版：关键词 + 历史统计，不调用额外 LLM。
"""
import re
from collections import Counter
from typing import Dict

ROLE_KEYWORDS = {
    "developer": ["代码", "bug", "api", "git", "commit", "merge", "test", "deploy"],
    "manager": ["团队", "汇报", "排期", "进度", "资源", "需求", "立项"],
    "newbie": ["怎么", "小白", "第一次", "不懂", "教我", "基础"],
    "designer": ["ui", "ux", "设计", "界面", "配色", "原型"],
}
LANG_KEYWORDS = {"en": [r"[a-zA-Z]{20,}"], "zh": [r"[\u4e00-\u9fa5]"]}

def recognize_persona(messages: list) -> Dict[str, str]:
    """从历史消息推断 persona 标签"""
    if not messages:
        return {"role": "unknown", "language": "zh", "style": "neutral"}

    text = " ".join((m.get("content", "") if isinstance(m, dict) else str(m.content)) for m in messages)
    text_lower = text.lower()

    # 角色推断
    role_scores = Counter()
    for role, kws in ROLE_KEYWORDS.items():
        for kw in kws:
            if kw in text_lower:
                role_scores[role] += 1
    role = role_scores.most_common(1)[0][0] if role_scores else "unknown"

    # 语言推断
    en_score = sum(1 for p in LANG_KEYWORDS["en"] if re.search(p, text))
    zh_score = sum(1 for p in LANG_KEYWORDS["zh"] if re.search(p, text))
    language = "en" if en_score > zh_score else "zh"

    # 风格：消息长度均值
    avg_len = sum(len(m.get("content", "") if isinstance(m, dict) else str(m.content)) for m in messages) / len(messages)
    style = "brief" if avg_len < 15 else "detailed"

    return {"role": role, "language": language, "style": style}