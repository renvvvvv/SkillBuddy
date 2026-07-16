"""
SkillBuddy 入口 - CLI 测试版
用法：
  python main.py
"""
import asyncio
import os
import sys
from pathlib import Path

# 让 Python 找到 skillbuddy_v1 包
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage
from graph.builder import get_graph
from tools.auth import issue_token


def main():
    # 1. 准备测试 token
    token = issue_token("alice", "developer")
    print(f"[token] {token[:32]}...\n")

    graph = get_graph()

    # 2. 发起对话
    config = {"configurable": {"thread_id": "test-001"}}
    queries = [
        "你好",
        "我想上传一个 Skill 到市场，怎么操作？",
        "我刚才看文档看了半天没看懂，怎么搞？",
    ]

    state = {
        "messages": [HumanMessage(content=queries[0])],
        "token": token,
        "thread_id": "test-001",
        "user_id": "alice",
        "soul_id": "skill_companion",
        "role": "developer",
    }

    print(f"[user] {queries[0]}")
    out = asyncio.run(graph.ainvoke(state, config))
    print(f"[bot]  {out['messages'][-1].content}\n")

    # 续问
    state["messages"] = out["messages"] + [HumanMessage(content=queries[1])]
    print(f"[user] {queries[1]}")
    out = asyncio.run(graph.ainvoke(state, config))
    print(f"[bot]  {out['messages'][-1].content}\n")

    # 续问
    state["messages"] = out["messages"] + [HumanMessage(content=queries[2])]
    print(f"[user] {queries[2]}")
    out = asyncio.run(graph.ainvoke(state, config))
    print(f"[bot]  {out['messages'][-1].content}\n")

    print("[done] 演示结束。可执行 python -m cron.scheduler 启动自总结。")


if __name__ == "__main__":
    main()