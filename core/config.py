"""
集中配置管理。

所有环境变量和模型参数在此处统一读取，
其他模块通过 `from core.config import settings` 获取配置。

设计决策：
使用 dataclass 而非直接读取 os.environ，
便于在测试中覆盖配置，也便于 IDE 提供类型提示。

关键变更：
- 用 ARK_API_KEY + DEEPSEEK_API_KEY 替代原 DASHSCOPE_API_KEY
- 分别配置豆包模型和 DeepSeek 模型的端点与模型名
"""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """应用配置，从环境变量读取，不可变。"""

    # --- API Keys ---
    ark_api_key: str = field(
        default_factory=lambda: os.getenv("ARK_API_KEY", "")
    )
    deepseek_api_key: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", "")
    )
    tavily_api_key: str = field(
        default_factory=lambda: os.getenv("TAVILY_API_KEY", "")
    )

    # --- 豆包模型配置（感知层）---
    # 火山方舟接入点：预置推理接入点无需创建，直接填模型名
    doubao_model: str = field(
        default_factory=lambda: os.getenv("DOUBAO_MODEL", "doubao-seed-2-1-pro-260628")
    )
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"

    # --- DeepSeek 模型配置（规划层）---
    deepseek_model: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    )
    deepseek_base_url: str = "https://api.deepseek.com"

    # --- Embedding（使用豆包多模态向量化）---
    doubao_embedding_model: str = "doubao-embedding-vision-250615"

    # --- 路径配置 ---
    upload_dir: str = field(
        default_factory=lambda: os.getenv("UPLOAD_DIR", "./data/uploads")
    )
    chroma_persist_dir: str = field(
        default_factory=lambda: os.getenv("CHROMA_PERSIST_DIR", "./data/chroma_db")
    )

    # --- Agent 行为参数 ---
    max_planning_steps: int = 6
    max_search_results: int = 5
    chunk_size: int = 800
    chunk_overlap: int = 100

    # --- 数据库配置（PostgreSQL，替代 SQLite 多并发场景）---
    # 连接串格式：postgresql://user:password@host:port/dbname
    # 本地默认值：docker run -e POSTGRES_USER=autopercept -e POSTGRES_PASSWORD=autopercept
    postgres_dsn: str = field(
        default_factory=lambda: os.getenv(
            "POSTGRES_DSN",
            "postgresql://autopercept:autopercept@localhost:5432/autopercept",
        )
    )
    # LangGraph Checkpointer 连接串（和上面一样的库，但用 psycopg 驱动）
    # AsyncPostgresSaver 用 psycopg，业务层 asyncpg，俩驱动各有优势
    checkpointer_dsn: str = field(
        default_factory=lambda: os.getenv(
            "CHECKPOINTER_DSN",
            "postgresql://autopercept:autopercept@localhost:5432/autopercept",
        )
    )

    # --- 用户认证 ---
    # JWT 签名密钥，生产环境务必改成随机字符串
    # 生成方式：python -c "import secrets; print(secrets.token_urlsafe(32))"
    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", "dev-secret-change-in-production")
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24 * 7  # 7 天

    # --- Langfuse 可观测性（可选，不配则静默跳过）---
    # 注册：https://cloud.langfuse.com
    langfuse_public_key: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_PUBLIC_KEY", "")
    )
    langfuse_secret_key: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_SECRET_KEY", "")
    )
    # 自建部署才需改这个，Langfuse Cloud 不用填
    langfuse_host: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
    )


settings = Settings()