"""
Playwright 浏览器自动化工具（同步版）。

设计决策：
使用同步 Playwright，配合 browser_node 里的 asyncio.to_thread 调度。
好处：
- 完全规避 asyncio 事件循环与 Playwright 子进程的兼容问题
- 在 Windows + Uvicorn + 任意 Python 版本下都稳定
- 代码更简单，调试更容易

调用方（browser_node）需要通过 asyncio.to_thread 调用本模块的函数，
避免阻塞 FastAPI 的事件循环。
"""

import os
import re
import time
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from core.tools.browser_session import (
    get_page, close_session, get_lock, get_step_delay,
)
from utils.logger import get_logger
logger = get_logger(__name__)
def _clean_text(text: str) -> str:
    """清理提取的文本。"""
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(Cookie|Privacy|Terms|Login|Sign up).{0,100}", "", text)
    return text.strip()


def _resolve_selector(page, selector: str, timeout: int = 5000):
    """等待选择器出现，找不到返回 None。"""
    try:
        return page.wait_for_selector(selector, timeout=timeout)
    except PlaywrightTimeout:
        return None


def execute_browser_steps(
    steps: list[dict],
    session_id: str = "default",
    persistent: bool = False,
) -> dict:
    """
    执行浏览器操作步骤（同步）。

    注意：本函数是同步阻塞的，调用方必须通过 asyncio.to_thread 调度，
    否则会阻塞 FastAPI 的事件循环。
    """
    steps = steps or []
    if not steps:
        return {
            "success": False, "steps_executed": [],
            "final_text": "", "error": "步骤列表为空",
            "page_url": "", "persistent": persistent,
        }

    logger.info(
        f"浏览器操作启动 | 步数={len(steps)} | "
        f"会话={session_id} | 持久={persistent}"
    )

    step_delay = get_step_delay()
    lock = get_lock()

    with lock:
        page = get_page(session_id)
        steps_executed = []
        final_text = ""
        error = None
        page_url = page.url

        try:
            for idx, step in enumerate(steps):
                action = step.get("action", "")
                logger.info(f"[步骤 {idx + 1}/{len(steps)}] {action}")

                try:
                    if action == "navigate":
                        url = step.get("url", "")
                        page.goto(url, timeout=30000, wait_until="domcontentloaded")
                        page_url = page.url
                        steps_executed.append({
                            "step": idx + 1, "action": "navigate",
                            "url": url, "result": f"已打开 {url}",
                        })

                    elif action == "fill":
                        selector = step.get("selector", "")
                        value = step.get("value", "")
                        el = _resolve_selector(page, selector)
                        if el:
                            el.fill(value)
                            steps_executed.append({
                                "step": idx + 1, "action": "fill",
                                "result": f"已填入 '{value}'",
                            })
                        else:
                            steps_executed.append({
                                "step": idx + 1, "action": "fill",
                                "result": f"未找到元素: {selector}",
                            })

                    elif action == "click":
                        selector = step.get("selector", "")
                        el = _resolve_selector(page, selector)
                        if el:
                            el.click()
                            steps_executed.append({
                                "step": idx + 1, "action": "click",
                                "result": "已点击",
                            })
                        else:
                            steps_executed.append({
                                "step": idx + 1, "action": "click",
                                "result": f"未找到元素: {selector}",
                            })

                    elif action == "press":
                        selector = step.get("selector", "")
                        key = step.get("key", "Enter")
                        if selector:
                            el = _resolve_selector(page, selector)
                            if el:
                                el.press(key)
                            else:
                                page.keyboard.press(key)
                        else:
                            page.keyboard.press(key)
                        steps_executed.append({
                            "step": idx + 1, "action": "press",
                            "result": f"已按下 {key}",
                        })

                    elif action == "wait":
                        ms = int(step.get("ms", 1000))
                        page.wait_for_timeout(ms)
                        steps_executed.append({
                            "step": idx + 1, "action": "wait",
                            "result": f"等待 {ms}ms",
                        })

                    elif action == "extract_text":
                        selector = step.get("selector")
                        if selector:
                            el = _resolve_selector(page, selector)
                            text = el.inner_text() if el else ""
                        else:
                            text = page.evaluate("""() => {
                                const s = document.querySelectorAll('script, style, noscript');
                                s.forEach(el => el.remove());
                                return document.body.innerText || document.body.textContent || '';
                            }""")
                        final_text = _clean_text(text)[:5000]
                        steps_executed.append({
                            "step": idx + 1, "action": "extract_text",
                            "result": f"提取 {len(final_text)} 字符",
                        })

                    elif action == "screenshot":
                        path = step.get("path") or f"./data/screenshot_{int(time.time())}.png"
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        page.screenshot(path=path, full_page=True)
                        steps_executed.append({
                            "step": idx + 1, "action": "screenshot",
                            "result": "截图已保存",
                        })

                    else:
                        steps_executed.append({
                            "step": idx + 1, "action": action,
                            "result": f"未知操作: {action}",
                        })

                    page.wait_for_timeout(step_delay)

                except Exception as e:
                    logger.error(f"步骤 {idx + 1} 失败: {e}")
                    steps_executed.append({
                        "step": idx + 1, "action": action,
                        "result": f"失败: {str(e)}",
                    })
                    continue

            # 未显式提取文本时，自动提取一次
            if not final_text:
                try:
                    text = page.evaluate("""() => {
                        const s = document.querySelectorAll('script, style, noscript');
                        s.forEach(el => el.remove());
                        return document.body.innerText || document.body.textContent || '';
                    }""")
                    final_text = _clean_text(text)[:5000]
                except Exception:
                    pass

            page_url = page.url

        except Exception as e:
            error = str(e)
            logger.error(f"浏览器操作失败: {e}", exc_info=True)

        # 非持久模式：操作完关闭 context
        if not persistent:
            close_session(session_id)

    logger.info(
        f"浏览器操作完成 | 成功={error is None} | URL={page_url}"
    )

    return {
        "success": error is None,
        "steps_executed": steps_executed,
        "final_text": final_text,
        "error": error,
        "page_url": page_url,
        "persistent": persistent,
    }


# ============================================================
# 兼容旧接口（同步）
# ============================================================
def browser_navigate(url: str, session_id: str = "default") -> str:
    result = execute_browser_steps(
        [{"action": "navigate", "url": url}, {"action": "extract_text"}],
        session_id=session_id,
        persistent=False,
    )
    return result.get("final_text", "")