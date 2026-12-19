"""
浏览器会话管理器（同步 Playwright + 线程隔离版）。

设计决策：
Windows 上 Uvicorn 的 SelectorEventLoop 不支持 subprocess，
而 async_playwright 需要在事件循环里创建子进程，导致各种兼容问题。
改用同步 Playwright：它的子进程管理完全独立于 asyncio，
配合 threading.Lock 做并发保护，在所有平台和启动方式下都稳定。

线程模型：
- 每个浏览器操作通过 asyncio.to_thread 提交到工作线程
- 工作线程里是纯同步代码，与主线程的 asyncio 事件循环完全隔离
- 全局单例浏览器实例，用锁保证同一时刻只有一个操作
"""

import os
import threading
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page
from utils.logger import get_logger

logger = get_logger(__name__)

HEADLESS = os.getenv("BROWSER_HEADLESS", "false").lower() == "true"
STEP_DELAY_MS = int(os.getenv("BROWSER_STEP_DELAY", "800"))

# 全局锁，串行化浏览器操作
_lock = threading.Lock()

# 全局单例
_playwright = None
_browser: Browser | None = None
_contexts: dict[str, BrowserContext] = {}
_pages: dict[str, Page] = {}


def _ensure_browser() -> Browser:
    """确保浏览器实例存在（同步）。"""
    global _playwright, _browser

    if _playwright is None:
        _playwright = sync_playwright().start()
        logger.info("Playwright 同步实例已启动")

    if _browser is None or not _browser.is_connected():
        _browser = _playwright.chromium.launch(
            headless=HEADLESS,
            channel="msedge",  # ← 用系统安装的 Edge
            args=["--disable-blink-features=AutomationControlled"],
        )
        logger.info(f"Chromium 已启动 | 无头={HEADLESS}")

    return _browser


def get_page(session_id: str) -> Page:
    """获取或创建指定会话的页面（同步）。"""
    if session_id in _pages:
        try:
            if not _pages[session_id].is_closed():
                return _pages[session_id]
        except Exception:
            pass

    browser = _ensure_browser()

    if session_id not in _contexts:
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        _contexts[session_id] = context
        _pages[session_id] = context.new_page()
        logger.info(f"会话浏览器已创建 | session={session_id}")

    return _pages[session_id]


def close_session(session_id: str):
    """关闭指定会话的浏览器上下文（同步）。"""
    if session_id in _contexts:
        try:
            _contexts[session_id].close()
        except Exception as e:
            logger.warning(f"关闭 context 失败: {e}")
        _contexts.pop(session_id, None)
        _pages.pop(session_id, None)
        logger.info(f"会话浏览器已关闭 | session={session_id}")


def close_all():
    """关闭所有资源（同步）。"""
    global _playwright, _browser

    for sid in list(_contexts.keys()):
        close_session(sid)

    if _browser:
        try:
            _browser.close()
        except Exception:
            pass
        _browser = None

    if _playwright:
        try:
            _playwright.stop()
        except Exception:
            pass
        _playwright = None

    logger.info("所有浏览器资源已释放")


def get_lock() -> threading.Lock:
    return _lock


def get_step_delay() -> int:
    return STEP_DELAY_MS