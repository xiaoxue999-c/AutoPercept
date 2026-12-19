"""
文件操作工具。
"""

import os
import shutil
import uuid
from core.config import settings


def ensure_upload_dir() -> str:
    """确保上传目录存在，返回路径。"""
    os.makedirs(settings.upload_dir, exist_ok=True)
    return settings.upload_dir


def save_uploaded_file(file_path: str) -> str:
    """
    将上传的文件保存到上传目录，使用 UUID 避免文件名冲突。

    Args:
        file_path: 源文件路径（Gradio 临时文件）

    Returns:
        str: 保存后的文件路径
    """
    upload_dir = ensure_upload_dir()
    ext = os.path.splitext(file_path)[1]
    new_name = f"{uuid.uuid4().hex}{ext}"
    dest = os.path.join(upload_dir, new_name)
    shutil.copy2(file_path, dest)
    return dest


def cleanup_temp_files(max_age_hours: int = 24):
    """
    清理上传目录中的旧文件。

    Args:
        max_age_hours: 超过此小时数的文件将被删除
    """
    import time

    upload_dir = settings.upload_dir
    if not os.path.exists(upload_dir):
        return

    now = time.time()
    cutoff = now - (max_age_hours * 3600)

    for filename in os.listdir(upload_dir):
        file_path = os.path.join(upload_dir, filename)
        if os.path.isfile(file_path) and os.path.getmtime(file_path) < cutoff:
            try:
                os.remove(file_path)
            except OSError:
                pass