"""
图片预处理。

职责：
1. 调整图片尺寸（限制最大边长，减少 base64 体积）
2. 统一格式为 JPEG（除非是 PNG 透明图）
3. 压缩质量
"""

import os
from PIL import Image
from utils.logger import get_logger

logger = get_logger(__name__)

# 最大边长（像素），超过则等比缩放
MAX_DIMENSION = 1568
# JPEG 压缩质量
JPEG_QUALITY = 85


def preprocess_image(input_path: str, output_dir: str = None) -> str:
    """
    预处理图片：缩放、格式转换、压缩。

    Args:
        input_path: 输入图片路径
        output_dir: 输出目录

    Returns:
        str: 处理后的图片路径
    """
    if output_dir is None:
        output_dir = os.path.dirname(input_path)

    base_name = os.path.splitext(os.path.basename(input_path))[0]
    output_path = os.path.join(output_dir, f"{base_name}_processed.jpg")

    try:
        img = Image.open(input_path)

        # --- 处理透明度：PNG 透明图转为白色背景 ---
        if img.mode in ("RGBA", "P"):
            background = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            background.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")

        # --- 等比缩放 ---
        width, height = img.size
        if max(width, height) > MAX_DIMENSION:
            ratio = MAX_DIMENSION / max(width, height)
            new_size = (int(width * ratio), int(height * ratio))
            img = img.resize(new_size, Image.LANCZOS)
            logger.info(f"图片缩放: {width}x{height} → {new_size[0]}x{new_size[1]}")

        # --- 保存为 JPEG ---
        img.save(output_path, "JPEG", quality=JPEG_QUALITY, optimize=True)
        logger.info(f"图片预处理完成: {output_path}")

        return output_path

    except Exception as e:
        logger.error(f"图片预处理失败: {e}")
        return input_path