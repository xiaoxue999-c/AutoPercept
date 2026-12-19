"""
AutoPercept FastAPI 后端。

职责：
1. 提供会话、消息、记忆的 REST 接口
2. 提供 JWT 用户认证接口
3. 转发聊天请求到 LangGraph Agent（SSE 切片推送）

前端是独立的 Vue3 + Vite 项目，见 frontend/ 目录。
开发时通过 Vite 代理 /api 请求到本服务。

启动方式：
    python run.py
"""

import asyncio
import json
import os
import shutil
import uuid
from contextlib import asynccontextmanager
from typing import List

from fastapi import (
    FastAPI, Request, UploadFile, File, Form, BackgroundTasks, Depends, HTTPException,
)
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from core.graph import build_graph
from core.state import AgentState
from core.config import settings
from core.memory.long_term import extract_memories_from_session
from core.tools.browser_session import close_session, close_all
from multimodal.vector_store import delete_by_thread_id
from storage.db import create_pool, close_pool, init_schema
from storage.session_store import (
    create_session, list_sessions, get_session, get_user_session, get_messages,
    add_message, delete_session, update_session_title,
    get_session_messages_for_memory,
)
from storage.memory_store import (
    get_memories, clear_memories, delete_memory,
    import_from_document, MEMORY_DOC_PATH,
)
from storage.auth import (
    create_access_token, get_current_user, get_current_user_optional,
    authenticate_user, ensure_default_user,
)
from utils.logger import get_logger
from utils.langfuse_trace import session_trace

logger = get_logger(__name__)

# ============================================================
# 启动初始化（全部放到 lifespan 里异步执行）
# ============================================================


# ============================================================
# lifespan
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- 1. 创建 PostgreSQL 连接池 ---
    await create_pool()

    # --- 2. 初始化 schema ---
    await init_schema()

    # --- 3. 确保默认用户存在（dev 模式自动创建 admin/admin123）---
    await ensure_default_user()

    # --- 4. 从 JSON 文档恢复长期记忆（首次启动时自动导入）---
    try:
        existing = await get_memories(user_id=1, limit=1)
        if not existing:
            count = await import_from_document(user_id=1)
            if count:
                logger.info(f"首次启动，从文档恢复 {count} 条长期记忆")
    except Exception as e:
        logger.warning(f"启动时记忆恢复失败: {e}")

    # --- 4. LangGraph Postgres Checkpointer ---
    # from_conn_string 是 async context manager，内部自带 psycopg 连接池
    # setup() 建表（首次运行必调，幂等）
    logger.info(f"应用启动中 | checkpointer_dsn={settings.checkpointer_dsn}")
    async with AsyncPostgresSaver.from_conn_string(
        settings.checkpointer_dsn,
    ) as checkpointer:
        await checkpointer.setup()   # 建 checkpoints 表
        app.state.agent_graph = build_graph(checkpointer=checkpointer)
        logger.info("Agent 图已编译并挂载到 app.state")

        try:
            yield
        finally:
            # --- 关闭顺序：先关 checkpointer，再关业务连接池 ---
            try:
                await asyncio.to_thread(close_all)
            except Exception as e:
                logger.warning(f"关闭浏览器资源失败: {e}")
            await close_pool()
            logger.info("应用已关闭")


app = FastAPI(title="AutoPercept API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# 后台任务管理（防止 asyncio.create_task 被 GC 回收）
# ============================================================
_background_tasks: set = set()


def _spawn_background(coro):
    """创建一个后台任务并保活。"""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


# ============================================================
# 认证接口
# ============================================================
@app.post("/api/auth/register")
async def api_register(username: str = Form(...), password: str = Form(...)):
    """注册新用户。"""
    from storage.auth import create_user, get_user_by_username
    if not username or not password:
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    existing = await get_user_by_username(username)
    if existing:
        raise HTTPException(status_code=400, detail="用户名已存在")
    user = await create_user(username, password)
    token = create_access_token({"sub": user["id"], "username": user["username"]})
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/login")
async def api_login(form: OAuth2PasswordRequestForm = Depends()):
    """登录（OAuth2 标准）。"""
    user = await authenticate_user(form.username, form.password)
    if not user:
        raise HTTPException(
            status_code=401, detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token({"sub": user["id"], "username": user["username"]})
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.get("/api/auth/me")
async def api_me(current_user: dict = Depends(get_current_user)):
    """获取当前登录用户信息。"""
    return {"user": current_user}


# ============================================================
# 会话接口（需要登录）
# ============================================================
@app.get("/api/sessions")
async def api_list_sessions(current_user: dict = Depends(get_current_user)):
    return {"sessions": await list_sessions(user_id=current_user["id"])}


@app.post("/api/sessions")
async def api_create_session(
    current_user: dict = Depends(get_current_user),
    title: str = Form("新对话"),
):
    sid = await create_session(user_id=current_user["id"], title=title)
    return {"session_id": sid}


@app.get("/api/sessions/{session_id}/messages")
async def api_get_messages(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    # 权限校验：确保这个 session 属于当前用户
    session = await get_user_session(session_id, current_user["id"])
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"messages": await get_messages(session_id)}


@app.delete("/api/sessions/{session_id}")
async def api_delete_session(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    # 权限校验
    session = await get_user_session(session_id, current_user["id"])
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    try:
        msgs = await get_session_messages_for_memory(session_id)
        if len(msgs) >= 4:
            await extract_memories_from_session(
                msgs, session_id=session_id, user_id=current_user["id"]
            )
    except Exception as e:
        logger.warning(f"删除前记忆提取失败: {e}")

    # 1. 清理 ChromaDB 中属于该会话的文档 chunk
    deleted_chunks = 0
    try:
        deleted_chunks = delete_by_thread_id(session_id)
    except Exception as e:
        logger.warning(f"ChromaDB chunk 清理失败: {e}")

    # 2. 删除会话本身
    await delete_session(session_id, user_id=current_user["id"])

    # 3. 组装清理提示
    cleanup_notice = None
    if deleted_chunks > 0:
        cleanup_notice = f"已同步清理该会话的 {deleted_chunks} 条文档数据"

    result = {"ok": True}
    if cleanup_notice:
        result["notice"] = cleanup_notice
    return result


# ============================================================
# 辅助函数
# ============================================================
def _save_upload(file: UploadFile) -> str:
    os.makedirs(settings.upload_dir, exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1] or ".bin"
    dest = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}{ext}")
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return dest


def _build_initial_state(
    session_id: str,
    question: str,
    saved_files: list[str],
) -> AgentState:
    return {
        "messages": [{"role": "user", "content": question}] if question else [],
        "user_input_type": "mixed" if saved_files else "text",
        "raw_files": saved_files,
        "parsed_content": {},
        "plan": [],
        "completed_steps": [],
        "search_results": [],
        "browser_actions": [],
        "rag_results": [],
        "final_answer": None,
        "sources": [],
        "current_question": question,
        "session_id": session_id,
        "browser_persistent": False,
        "browser_page_url": "",
    }


async def _try_extract_memory(session_id: str, user_id: int):
    try:
        msgs = await get_session_messages_for_memory(session_id)
        if len(msgs) < 2:
            return
        added = await extract_memories_from_session(
            msgs, session_id=session_id, user_id=user_id,
        )
        if added > 0:
            logger.info(f"长期记忆提取完成 | session={session_id} | user={user_id} | 新增={added}")
    except Exception as e:
        logger.error(f"长期记忆提取失败: {e}", exc_info=True)


async def _post_stream_tasks(session_id: str, answer: str, question: str, user_id: int):
    """SSE 流关闭后执行的后台任务：写库、提取记忆、命名会话。"""
    try:
        if not answer or answer == "（无回复）":
            return

        await add_message(session_id, "assistant", answer)

        try:
            await _try_extract_memory(session_id, user_id)
        except Exception as e:
            logger.warning(f"记忆提取失败: {e}")

        session = await get_session(session_id)
        if session and session.get("title") == "新对话" and question:
            title = question[:30] + ("..." if len(question) > 30 else "")
            await update_session_title(session_id, title)
    except Exception as e:
        logger.error(f"后处理任务失败: {e}", exc_info=True)


# ============================================================
# 聊天接口（非流式）
# ============================================================
@app.post("/api/chat")
async def api_chat(
    request: Request,
    background_tasks: BackgroundTasks,
    session_id: str = Form(...),
    question: str = Form(""),
    files: List[UploadFile] = File(default=[]),
    current_user: dict = Depends(get_current_user),
):
    logger.info(f"[/api/chat] session={session_id} | user={current_user['id']} | q={question[:50]}")

    # 权限校验：session 必须属于当前用户
    session = await get_user_session(session_id, current_user["id"])
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    graph = request.app.state.agent_graph

    saved_files = [_save_upload(f) for f in files if f.filename]
    await add_message(session_id, "user", question, files=saved_files)

    initial_state = _build_initial_state(session_id, question, saved_files)
    config = {"configurable": {"thread_id": session_id}}

    final_state: dict = {}
    try:
        async with session_trace(
            session_id=session_id,
            user_id=str(current_user["id"]),
            metadata={"question": question[:200] if question else ""},
        ) as trace:
            final_state = await graph.ainvoke(initial_state, config=config)

        answer = final_state.get("final_answer") or "Agent 未能生成回答。"
        sources = final_state.get("sources", [])
        steps = final_state.get("completed_steps", [])
    except Exception as e:
        logger.error(f"Agent 执行失败: {e}", exc_info=True)
        answer = f"处理过程中出现错误：{str(e)}"
        sources, steps = [], []

    await add_message(session_id, "assistant", answer)
    background_tasks.add_task(_try_extract_memory, session_id, current_user["id"])

    session = await get_session(session_id)
    if session and session.get("title") == "新对话" and question:
        title = question[:30] + ("..." if len(question) > 30 else "")
        await update_session_title(session_id, title)

    return {
        "answer": answer,
        "sources": sources,
        "steps": steps,
        "browser_persistent": final_state.get("browser_persistent", False),
        "browser_page_url": final_state.get("browser_page_url", ""),
    }


# ============================================================
# 聊天接口（SSE 切片推送）
# ============================================================
@app.post("/api/chat/stream")
async def api_chat_stream(
    request: Request,
    session_id: str = Form(...),
    question: str = Form(""),
    files: List[UploadFile] = File(default=[]),
    current_user: dict = Depends(get_current_user),
):
    """流式聊天接口。"""
    logger.info(f"[/api/chat/stream] session={session_id} | user={current_user['id']} | q={question[:50]}")

    # 权限校验
    session = await get_user_session(session_id, current_user["id"])
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    graph = request.app.state.agent_graph

    saved_files = [_save_upload(f) for f in files if f.filename]
    await add_message(session_id, "user", question, files=saved_files)

    initial_state = _build_initial_state(session_id, question, saved_files)
    config = {"configurable": {"thread_id": session_id}}

    async def event_generator():
        try:
            async with session_trace(
                session_id=session_id,
                user_id=str(current_user["id"]),
                metadata={"question": question[:200] if question else ""},
            ) as trace:
                final_state = await graph.ainvoke(initial_state, config=config)

            answer = final_state.get("final_answer") or "（无回复）"
            sources = final_state.get("sources", [])

            # 切片推送
            chunk_size = 4
            for i in range(0, len(answer), chunk_size):
                piece = answer[i:i + chunk_size]
                payload = json.dumps(
                    {"type": "chunk", "content": piece},
                    ensure_ascii=False,
                )
                yield f"data: {payload}\n\n"
                await asyncio.sleep(0.015)

            # 完成信号
            done_payload = json.dumps(
                {"type": "done", "sources": sources},
                ensure_ascii=False,
            )
            yield f"data: {done_payload}\n\n"

            # 立即启动后台任务
            _spawn_background(_post_stream_tasks(
                session_id, answer, question, current_user["id"],
            ))

        except Exception as e:
            logger.error(f"流式失败: {e}", exc_info=True)
            err = json.dumps(
                {"type": "error", "message": str(e)},
                ensure_ascii=False,
            )
            yield f"data: {err}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ============================================================
# 记忆接口（按用户隔离）
# ============================================================
@app.get("/api/memories")
async def api_list_memories(current_user: dict = Depends(get_current_user)):
    return {"memories": await get_memories(user_id=current_user["id"], limit=50)}


@app.delete("/api/memories")
async def api_clear_memories(current_user: dict = Depends(get_current_user)):
    await clear_memories(user_id=current_user["id"])
    return {"ok": True}


@app.delete("/api/memories/{memory_id}")
async def api_delete_memory(
    memory_id: int,
    current_user: dict = Depends(get_current_user),
):
    # 确保记忆属于当前用户
    from storage.db import db_session
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM memories WHERE id = $1 AND user_id = $2",
            memory_id, current_user["id"],
        )
    if not row:
        raise HTTPException(status_code=404, detail="记忆不存在")
    await delete_memory(memory_id)
    return {"ok": True}


@app.get("/api/memories/document")
async def api_get_memory_document(current_user: dict = Depends(get_current_user)):
    if not os.path.exists(MEMORY_DOC_PATH):
        return {"count": 0, "memories": []}
    with open(MEMORY_DOC_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# 浏览器接口
# ============================================================
@app.post("/api/browser/close")
async def api_close_browser(
    session_id: str = Form(...),
    current_user: dict = Depends(get_current_user),
):
    session = await get_user_session(session_id, current_user["id"])
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    await asyncio.to_thread(close_session, session_id)
    return {"ok": True}