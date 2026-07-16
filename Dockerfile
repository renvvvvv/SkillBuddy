# SkillBuddy v1.0.0 Dockerfile (标准版)
FROM python:3.11-slim

WORKDIR /app

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc sqlite3 curl \
    && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 代码
COPY . .

# 数据/日志目录
RUN mkdir -p data logs

# 健康检查
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:7860/_stcore/health || exit 1

# 资源限制（compose 层覆盖）
ENV PYTHONUNBUFFERED=1 \
    STREAMLIT_PORT=7860

EXPOSE 7860

# 默认启动：dual_api (FastAPI 7870) + web (Streamlit 7860)
CMD ["sh", "-c", "uvicorn dual_api:app --host 0.0.0.0 --port 7870 & streamlit run web_app.py --server.port=7860 --server.address=0.0.0.0"]