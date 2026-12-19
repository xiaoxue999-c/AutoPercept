"""
Embedding 客户端（本地 sentence-transformers 版本）。

设计决策：
- 用 BAAI/bge-small-zh-v1.5，中文效果好、模型只有 100MB、CPU 上跑也很快
- 首次加载后模型常驻内存，后续调用零延迟
- 不消耗 API 配额，适合作品集项目和对成本敏感的场景

如果希望用云端 embedding，把实现换成 AsyncOpenAI/OpenAI 调用即可。
"""

import os
# === 关键：在导入 sentence_transformers 之前设置镜像 ===
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

from utils.retry import sync_retry
from utils.logger import get_logger


logger = get_logger(__name__)

# 模型名称，可通过环境变量覆盖
MODEL_NAME = os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")

# 全局单例
_model = None


def _get_model():
    """获取或加载本地 embedding 模型（懒加载单例）。"""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        logger.info(f"加载本地 Embedding 模型 | {MODEL_NAME}")
        _model = SentenceTransformer(MODEL_NAME)
        logger.info("本地 Embedding 模型加载完成")
    return _model


@sync_retry(max_attempts=2, base_delay=0.5)
def get_embeddings(texts: list[str]) -> list[list[float]]:
    """
    批量生成文本 Embedding（本地计算）。

    Args:
        texts: 文本列表

    Returns:
        list[list[float]]: 每个文本对应的向量（384 维）
    """
    if not texts:
        return []

    try:
        model = _get_model()
        # normalize_embeddings=True 让输出向量归一化，余弦相似度直接是点积
        embeddings = model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embeddings.tolist()
    except Exception as e:
        logger.error(f"本地 Embedding 生成失败: {e}", exc_info=True)
        return [[0.0] * 384 for _ in texts]