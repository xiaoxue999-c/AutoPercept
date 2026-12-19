"""
Qwen3.5-Omni API 客户端封装。

设计决策：
通过 DashScope 的 OpenAI 兼容端点调用，
使用标准的 openai Python SDK，而非 dashscope SDK。
原因：
1. OpenAI SDK 生态成熟，文档丰富
2. 兼容端点支持所有多模态输入格式
3. 便于未来切换到其他兼容端点
"""

from openai import OpenAI
from core.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# 全局客户端（单例）
_client = None


def _get_client() -> OpenAI:
    """获取或初始化 OpenAI 兼容客户端。"""
    global _client
    if _client is None:
        if not settings.dashscope_api_key:
            raise ValueError(
                "DASHSCOPE_API_KEY 未设置。请在 .env 文件中配置。"
            )
        _client = OpenAI(
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
        )
        logger.info(f"Qwen 客户端初始化 | 模型={settings.qwen_model}")
    return _client


def call_qwen(
    messages: list[dict],
    model: str = None,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    response_format: dict = None,
) -> str:
    """
    调用 Qwen3.5-Omni 模型。

    Args:
        messages: 消息列表，支持多模态 content blocks
        model: 模型名称，默认使用配置中的模型
        temperature: 采样温度
        max_tokens: 最大输出 token 数
        response_format: 响应格式，如 {"type": "json_object"}

    Returns:
        str: 模型返回的文本内容

    Raises:
        Exception: API 调用失败时抛出
    """
    client = _get_client()
    model = model or settings.qwen_model

    # 构建请求参数
    kwargs = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,  # 非流式，简化状态图处理
    }

    # 如果指定了 response_format，添加到请求中
    if response_format:
        kwargs["response_format"] = response_format

    try:
        response = client.chat.completions.create(**kwargs)

        # 提取文本内容
        content = response.choices[0].message.content

        # 记录 token 使用量（用于成本监控）
        usage = response.usage
        if usage:
            logger.debug(
                f"API 调用 | 输入={usage.prompt_tokens} | 输出={usage.completion_tokens} "
                f"| 模型={model}"
            )

        return content or ""

    except Exception as e:
        logger.error(f"Qwen API 调用失败: {e}", exc_info=True)
        raise