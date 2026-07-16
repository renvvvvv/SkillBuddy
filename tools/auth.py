"""
Tools: 鉴权、历史、问题推荐
"""
import time
import jwt
from typing import Optional, Dict
from langchain_core.tools import tool
from config.settings import AUTH_SECRET, TOKEN_TTL_HOURS


# 简易 token 签发（生产请用 RS256 + KMS）
def issue_token(user_id: str, role: str = "user") -> str:
    payload = {
        "user_id": user_id,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_HOURS * 3600,
    }
    return jwt.encode(payload, AUTH_SECRET, algorithm="HS256")


def verify_token(token: str) -> Optional[Dict]:
    try:
        info = jwt.decode(token, AUTH_SECRET, algorithms=["HS256"])
        # 附加人类可读字段（侧栏展示用）
        try:
            remaining = max(0, int(info["exp"] - time.time()))
            hours, rem = divmod(remaining, 3600)
            minutes = rem // 60
            info["exp_human"] = f"{hours}h {minutes}m" if hours else f"{minutes}m"
        except Exception:
            info["exp_human"] = "未知"
        return info
    except Exception:
        return None


@tool
def verify_user_token(token: str) -> str:
    """验证用户 token 并返回权限等级。
    入参：token 字符串。
    返回：JSON 字符串，含 user_id / role / exp / status。
    """
    import json
    info = verify_token(token)
    if not info:
        return json.dumps({"status": "invalid"}, ensure_ascii=False)
    return json.dumps({
        "status": "ok",
        "user_id": info["user_id"],
        "role": info["role"],
        "exp": info["exp"],
    }, ensure_ascii=False)


@tool
def get_hot_questions(limit: int = 3) -> str:
    """获取近 24 小时热门问题推荐（Top N）。
    入参：limit（默认 3）。
    返回：JSON 字符串，问题列表。
    """
    import json
    # v1.0.0 简化：硬编码 + 按小时缓存（生产请查 DB / Redis）
    hot = [
        {"q": "如何上传一个 Skill 到市场？", "count": 142},
        {"q": "SkillBuddy 支持哪些部署方式？", "count": 98},
        {"q": "怎么申请成为 Skill 开发者？", "count": 76},
        {"q": "Skill 调用报 401 怎么排查？", "count": 53},
        {"q": "权限 token 怎么生成？", "count": 41},
    ]
    return json.dumps(hot[:limit], ensure_ascii=False)