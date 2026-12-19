# ============================================================
# AutoPercept 容器镜像（豆包 + DeepSeek 架构）
# 基于官方 Playwright Python 镜像，已预装 Chromium 和系统依赖
# ============================================================
FROM mcr.microsoft.com/playwright/python:v1.40.0-jammy

WORKDIR /app

# 先复制依赖文件，利用 Docker 层缓存加速构建
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码
COPY . .

# 创建数据目录
RUN mkdir -p /app/data/uploads /app/data/chroma_db

# 暴露 Gradio 端口
EXPOSE 7860

# 启动应用
CMD ["python", "-m", "app.main"]