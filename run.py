"""
AutoPercept 启动脚本。

作用：
1. 设置 HuggingFace 国内镜像
2. 统一启动参数

说明：
Windows 事件循环问题由 core/tools/browser_session.py 内部的
专用线程处理，本脚本无需设置事件循环策略。
"""

import os
import sys

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import uvicorn


if __name__ == "__main__":
    reload_mode = "--reload" in sys.argv
    print(f"[启动] HF_ENDPOINT={os.environ.get('HF_ENDPOINT')}")
    print(f"[启动] reload={reload_mode} | http://127.0.0.1:7860")

    uvicorn.run(
        "app.server:app",
        host="127.0.0.1",
        port=7860,
        reload=reload_mode,
        loop="asyncio",
    )