# SkillBuddy v1.0.0

> SkillHub 智能客服助手 - 标准版（Doubao 风格人味 + Harness + Loop Engineering + LangGraph 1.0）

## 核心特性

- **6-8 个对话隔离**：Streamlit Tab 并发支持 30 人内测
- **16 Soul 人设**：Humaness 工程化层（已启用 6 个）
- **6 Middleware**：护栏 / PII / 灵魂注入 / 情绪感知 / 模型路由 / Loop 限步
- **RAG 双层缓存**：L1/L2 内存 → L3 外部 RAG API 兜底
- **情绪感知 TTL=1h**：跟着账户走，自动清空
- **Loop Engineering 6 类循环**：ReAct + RAG + 对话 + 情绪 + 缓存 + 反馈
- **自总结 cron**：5min / daily 02:00 / weekly Mon 03:00 / monthly 1st 04:00
- **SqliteSaver + SqliteStore**：短期/长期记忆一体化
- **Loop Governor**：限步 6 / 限费 ¥0.5 / 限延迟 30s

## 目录结构

```
skillbuddy_v1/
├── agent/             # 自总结 + 主 Agent 入口
├── config/            # 全局配置
├── cron/              # 4 个 cron 调度
├── data/              # SQLite / 缓存落盘
├── graph/             # StateGraph 主流程（9 泳道）
├── logs/              # 运行/审计日志
├── memory/            # 短期/长期记忆 + RAG 缓存
├── middleware/        # 6 Middleware 流水线
├── persona/           # 16 Soul 人设 + 识别器
├── tools/             # 7 个 Tools（鉴权/RAG/搜索/情绪/反馈/工单）
├── app.py             # CLI 测试入口
├── web_app.py         # Streamlit Web UI
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

## 快速开始

### 1) 本地运行（开发）

```bash
cp .env.example .env
# 编辑 .env 填入 DASHSCOPE_API_KEY 等
pip install -r requirements.txt
python app.py            # CLI 测试
streamlit run web_app.py # Web UI
```

### 2) Docker 部署（生产推荐）

```bash
cp .env.example .env
docker-compose up -d
# 访问 http://localhost:7860
```

## 资源占用（标准版）

| 维度 | 数值 |
|------|------|
| Docker 镜像 | ~800 MB |
| Python 依赖 | ~300 MB |
| 数据/日志 | ~300 MB |
| 磁盘合计 | **2 GB** |
| 运行时内存 | **1.5 GB** |
| CPU | **2 核** |
| 端口 | 7860 |
| 月度成本 | ~¥1,500 |

## 9 泳道流程

```
① 用户会话 → ② 鉴权/历史 → ③ 问题推荐 → ④ RAG 双层缓存 →
⑤ 情绪感知 → ⑥ 人机协作（Agent） → ⑦ 反馈闭环 → ⑧ 自总结 cron → ⑨ 出口/兜底
```

完整流程图见 `../skillbuddy_flow.html`

## 6 Middleware

| 编号 | 名称 | 作用 |
|------|------|------|
| M1 | soul_aware_guardrail | 灵魂感知护栏 |
| M2 | pii_masker | PII 屏蔽 |
| M3 | emotion_aware_router | 情绪感知路由 |
| M4 | soul_injector | 灵魂注入器（动态 prompt） |
| M5 | model_router | 模型路由（主/快切换）|
| M6 | loop_governor | Loop 限步/限费/限延迟 |

## 7 Tools

- `verify_user_token` - Token 鉴权
- `get_hot_questions` - 问题推荐
- `rag_query` - RAG 双层检索
- `web_search` - 外部网络搜索
- `detect_emotion` - 情绪识别（带 TTL）
- `escalate_to_human` - 转人工工单
- `submit_feedback` - 反馈评分

## 路线图

- v1.0.0（当前）：单 Docker / 内测 / 核心 9 泳道
- v1.1.0：丰富 Soul 至 12 个 + Persona 准确率优化
- v2.0.0：对接 SkillHub API + 完整工单系统
- v3.0.0：多 Agent Supervisor + Hermes 接入
- v5.0.0：数字分身（拟人声纹/头像）

---
License: Internal © SkillHub Team