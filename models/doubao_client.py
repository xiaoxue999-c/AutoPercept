"""
豆包（火山方舟）多模态 API 客户端（异步版）。

关键变更：
- Ark → AsyncArk
- call_doubao_multimodal / call_doubao_text 改为 async

使用异步客户端的收益：
FastAPI 端点等待豆包 API 响应时不会阻塞事件循环，
其他请求可以继续处理。
"""

from arkruntime import AsyncArk
from core.config import settings
from utils.logger import get_logger
from utils.langfuse_trace import llm_generation

logger = get_logger(__name__)

# 全局异步客户端（单例）
_client = None


def _get_client() -> AsyncArk:
    """
    获取或初始化火山方舟异步客户端（单例）。

    AsyncArk.volc() 使用火山引擎中国区端点。
    """
    global _client
    if _client is None:
        if not settings.ark_api_key:
            raise ValueError("ARK_API_KEY 未设置。请在 .env 文件中配置。")
        _client = AsyncArk.volc(api_key=settings.ark_api_key)
        logger.info(f"豆包异步客户端初始化 | 模型={settings.doubao_model}")
    return _client


async def call_doubao_multimodal(
    content_blocks: list[dict],
    model: str = None,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    response_format: dict = None,
) -> str:
    """
    调用豆包多模态模型进行内容理解（异步）。

    Args:
        content_blocks: 多模态内容块列表，支持 text / image_url / input_audio
        model: 模型名称，默认使用配置中的豆包模型
        temperature: 采样温度（多模态理解建议低温度）
        max_tokens: 最大输出 token 数
        response_format: 响应格式，如 {"type": "json_object"}

    Returns:
        str: 模型返回的文本内容
    """
    client = _get_client()
    model = model or settings.doubao_model

    kwargs = {
        "model": model,
        "messages": [{"role": "user", "content": content_blocks}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    if response_format:
        kwargs["response_format"] = response_format

    try:
        async with llm_generation(
            name="doubao-multimodal",
            model=model,
            messages=[{"role": "user", "content": content_blocks}],
            temperature=temperature,
            max_tokens=max_tokens,
            source="multimodal_parser",
        ) as gen:
            completion = await client.chat.completions.create(**kwargs)
            content = completion.choices[0].message.content

            usage_report = None
            if completion.usage:
                usage_report = {
                    "input": completion.usage.prompt_tokens,
                    "output": completion.usage.completion_tokens,
                }
            gen.update(output=content or "", usage=usage_report)

            # 记录 token 使用量
            if completion.usage:
                logger.debug(
                    f"豆包 API | 输入={completion.usage.prompt_tokens} "
                    f"| 输出={completion.usage.completion_tokens}"
                )

        return content or ""

    except Exception as e:
        logger.error(f"豆包 API 调用失败: {e}", exc_info=True)
        raise


async def call_doubao_text(
    system_prompt: str,
    user_message: str,
    model: str = None,
    temperature: float = 0.3,
    max_tokens: int = 4096,
) -> str:
    """
    调用豆包纯文本模型（异步）。

    用于不需要多模态的场景，成本比多模态低。
    """
    client = _get_client()
    model = model or settings.doubao_model

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    async with llm_generation(
        name="doubao-text",
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        source="doubao-text",
    ) as gen:
        completion = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = completion.choices[0].message.content or ""

        usage_report = None
        if completion.usage:
            usage_report = {
                "input": completion.usage.prompt_tokens,
                "output": completion.usage.completion_tokens,
            }
        gen.update(output=content, usage=usage_report)

    return content