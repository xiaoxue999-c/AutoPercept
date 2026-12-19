"""
Langfuse 可观测性追踪封装（v3 SDK）。

只在配置了 LANGFUSE_PUBLIC_KEY 和 LANGFUSE_SECRET_KEY 时生效；
未配置时所有函数都是空操作，不影响正常运行。

v3 SDK 关键变化：
- 用 start_as_current_observation() 替代 v2 的 trace()/generation()
- session_id / user_id / tags 通过 propagate_attributes() 或 metadata 里的
  langfuse_session_id / langfuse_user_id / langfuse_tags 特殊字段传递
- 不能自定义 observation_id，用 W3C Trace Context 自动管理
- Langfuse.create_trace_id(seed=...) 可生成确定性 trace ID 做外部关联

集成流程：
1. server.py 的 graph.ainvoke 外层 → propagate_attributes 包裹 session/trace 元数据
2. deepseek_client / doubao_client 的每次 chat.completions.create → generation span
"""

from contextlib import asynccontextmanager
from typing import Optional
from core.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# 全局客户端（延迟初始化，避免没配 key 时 import 报错）
_client = None
_enabled: Optional[bool] = None


def _is_enabled() -> bool:
    """是否启用了 Langfuse（只判断一次）。"""
    global _enabled
    if _enabled is None:
        _enabled = bool(
            settings.langfuse_public_key and settings.langfuse_secret_key
        )
        if _enabled:
            logger.info(
                f"Langfuse 追踪已启用 | host={settings.langfuse_host}"
            )
        else:
            logger.info(
                "Langfuse 未配置（LANGFUSE_PUBLIC_KEY/SECRET_KEY 缺失），"
                "可观测性已关闭"
            )
    return _enabled


def _get_client():
    """延迟初始化 Langfuse 客户端。"""
    global _client
    if not _is_enabled():
        return None
    if _client is None:
        from langfuse import Langfuse
        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    return _client


# ============================================================
# 1. Trace 级追踪（一次用户请求一条 Trace）
# ============================================================

@asynccontextmanager
async def session_trace(
    session_id: str,
    user_id: str = "default",
    tags: list[str] = None,
    metadata: dict = None,
):
    """
    包裹整个 Agent 执行过程，生成一条 Langfuse Trace。

    v3 SDK 做法：用 propagate_attributes 把 session_id/user_id 传播
    给内部所有 span/generation，保证整条 Trace 在 Session 视图里聚合。

    用法（server.py 的 graph.ainvoke 外层）：

        async with session_trace(session_id="abc123"):
            final_state = await graph.ainvoke(...)

    Args:
        session_id: 会话 ID，Langfuse Session 视图按此聚合
        user_id: 用户标识
        tags: 标签列表，便于 Dashboard 筛选
        metadata: 额外元数据，如 {"question": "..."}
    """
    client = _get_client()
    if client is None:
        yield None
        return

    from langfuse import propagate_attributes

    # 用确定性 trace ID，方便后续按 session_id 查询
    trace_id = client.create_trace_id(seed=session_id)

    with propagate_attributes(
        session_id=session_id,
        user_id=user_id,
        tags=tags or ["autopercept"],
    ):
        with client.start_as_current_observation(
            as_type="span",
            name="autopercept-session",
            metadata=metadata or {},
        ) as trace:
            yield trace

    # 刷新确保数据上报
    try:
        client.flush()
    except Exception:
        pass


# ============================================================
# 2. Generation 级追踪（每次 LLM 调用一条 Generation）
# ============================================================

@asynccontextmanager
async def llm_generation(
    name: str,
    model: str,
    messages: list[dict],
    temperature: float = None,
    max_tokens: int = None,
    source: str = "",
):
    """
    包裹一次原生 LLM 调用，生成一条 Langfuse Generation。

    用法（deepseek_client.py / doubao_client.py）：

        async with llm_generation(
            name="deepseek-synthesize",
            model=settings.deepseek_model,
            messages=messages,
        ) as gen:
            response = await client.chat.completions.create(...)
            gen.update(
                output=response.choices[0].message.content,
                usage={"input": N, "output": M},
            )

    Args:
        name: generation 名称，如 "deepseek-plan" / "doubao-multimodal"
        model: 模型名，如 "deepseek-v4-pro"
        messages: 完整 messages 列表（会被记录为 input）
        temperature: 采样温度
        max_tokens: 最大输出
        source: 来源标识，如 "planner" / "synthesizer"
    """
    client = _get_client()

    input_payload = {"messages": messages}
    if source:
        input_payload["source"] = source

    if client is None:
        class _NoopGen:
            def update(self, **kwargs):
                pass
            def end(self, **kwargs):
                pass
        yield _NoopGen()
        return

    extra_meta = {"source": source} if source else {}
    if temperature is not None:
        extra_meta["temperature"] = temperature
    if max_tokens is not None:
        extra_meta["max_tokens"] = max_tokens

    with client.start_as_current_observation(
        as_type="generation",
        name=name,
        model=model,
        input=input_payload,
        metadata=extra_meta or None,
    ) as gen:
        yield gen
