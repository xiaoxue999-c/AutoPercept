"""
DeepSeek API 客户端（异步版）。

关键变更：
- OpenAI → AsyncOpenAI
- deepseek_plan / deepseek_synthesize / deepseek_synthesize_stream 全部改为 async
- 客户端单例保持，事件循环内复用连接池

思考模式说明：
DeepSeek V4 在工具调用场景中，assistant 消息的 reasoning_content
需要在后续请求中完整回传，否则会报错。本实现未启用思考模式，
如需启用需在 kwargs 中加 extra_body={"thinking": {"type": "enabled"}}。
"""

import json
from openai import AsyncOpenAI
from core.config import settings
from utils.logger import get_logger
from utils.retry import sync_retry, async_retry
from utils.langfuse_trace import llm_generation

logger = get_logger(__name__)

# 全局异步客户端（单例）
_client = None


def _get_client() -> AsyncOpenAI:
    """获取或初始化 DeepSeek 异步客户端（单例）。"""
    global _client
    if _client is None:
        if not settings.deepseek_api_key:
            raise ValueError("DEEPSEEK_API_KEY 未设置。请在 .env 文件中配置。")
        _client = AsyncOpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
        )
        logger.info(f"DeepSeek 异步客户端初始化 | 模型={settings.deepseek_model}")
    return _client

@sync_retry(max_attempts=3, base_delay=1.0)
async def deepseek_plan(
    system_prompt: str,
    context: str,
    tools: list[dict] = None,
    model: str = None,
    temperature: float = 0.1,
) -> dict:
    """
    调用 DeepSeek 进行任务规划（异步）。

    Args:
        system_prompt: 规划节点的系统提示词
        context: 当前状态上下文
        tools: 可用工具的定义列表（OpenAI Function Calling 格式）
        model: 模型名称，默认使用 deepseek-v4-pro
        temperature: 采样温度（规划建议低温）

    Returns:
        dict: {"action": str, "params": dict, "reason": str}
              或 {"content": str} 如果模型直接返回文本
    """
    client = _get_client()
    model = model or settings.deepseek_model

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": context},
    ]

    kwargs = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }

    # 如果提供了工具定义，启用 Function Calling
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    try:
        async with llm_generation(
            name="deepseek-plan",
            model=model,
            messages=messages,
            temperature=temperature,
            source="planner",
        ) as gen:
            response = await client.chat.completions.create(**kwargs)
            message = response.choices[0].message

            # 上报 usage
            usage_report = None
            if response.usage:
                usage_report = {
                    "input": response.usage.prompt_tokens,
                    "output": response.usage.completion_tokens,
                }
            gen.update(
                output=message.content or (
                    f"[tool_call] {message.tool_calls[0].function.name}"
                    if message.tool_calls else ""
                ),
                usage=usage_report,
            )

        # --- 情况 1：模型决定调用工具 ---
        if message.tool_calls:
            tool_call = message.tool_calls[0]
            return {
                "action": tool_call.function.name,
                "params": json.loads(tool_call.function.arguments),
                "reason": "模型通过 Function Calling 决定",
                "tool_call_id": tool_call.id,
            }

        # --- 情况 2：模型直接返回文本 ---
        return {
            "action": "synthesize",
            "params": {},
            "reason": "模型判断信息足够，直接输出",
            "content": message.content or "",
        }

    except Exception as e:
        logger.error(f"DeepSeek 规划失败: {e}", exc_info=True)
        raise

@async_retry(max_attempts=3, base_delay=1.0)
async def deepseek_synthesize(
    system_prompt: str,
    context: str,
    model: str = None,
    temperature: float = 0.3,
    max_tokens: int = 2048,
) -> str:
    """
    调用 DeepSeek 生成最终回答（异步）。

    Args:
        system_prompt: 综合输出节点的系统提示词
        context: 整合后的完整上下文
        model: 模型名称
        temperature: 采样温度（输出建议略高使表达自然）
        max_tokens: 最大输出 token 数

    Returns:
        str: 最终回答文本
    """

    client = _get_client()
    model = model or settings.deepseek_model

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": context},
    ]

    async with llm_generation(
        name="deepseek-synthesize",
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        source="synthesizer",
    ) as gen:
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = response.choices[0].message.content or ""

        usage_report = None
        if response.usage:
            usage_report = {
                "input": response.usage.prompt_tokens,
                "output": response.usage.completion_tokens,
            }
        gen.update(output=content, usage=usage_report)

    return content

async def deepseek_synthesize_stream(
    system_prompt: str,
    context: str,
    model: str = None,
    temperature: float = 0.3,
    max_tokens: int = 2048,
):
    """
    流式调用 DeepSeek，逐块产出 token（异步生成器）。

    关键点：
    1. 函数内必须有 yield，否则就退化为普通协程函数，
       调用方用 async for 会报 "requires an object with __aiter__"。
    2. AsyncOpenAI 下 create(stream=True) 返回的是 awaitable，
       要先 await 一次拿到 stream 对象。
    3. 拿到 stream 后用 async for 迭代，逐块 yield 出文本。

    用法：
        async for chunk in deepseek_synthesize_stream(...):
            print(chunk, end="")
    """
    client = _get_client()
    model = model or settings.deepseek_model

    # 第一步：await 拿到流对象
    stream = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": context},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
    )

    # 第二步：逐块迭代并 yield
    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta and delta.content:
            yield delta.content