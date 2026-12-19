"""
OCR 工具（可选）。

对于扫描件 PDF 或复杂图片中的文字提取，
本工具提供备用方案。主流程优先使用 Qwen3.5-Omni 的原生图片理解。
"""

from utils.logger import get_logger

logger = get_logger(__name__)


def extract_text_from_image(image_path: str) -> str:
    """
    从图片中提取文字。

    当前实现为占位：实际项目中可接入 PaddleOCR 或
    使用 Qwen3.5-Omni 的图片理解能力。

    Args:
        image_path: 图片文件路径

    Returns:
        str: 提取的文字内容
    """
    # 在实际项目中，这里调用 PaddleOCR 或 Qwen 视觉能力
    # 对于作品集，建议直接使用 multimodal_parser 中的 Qwen 图片理解
    logger.info(f"OCR 占位调用: {image_path}")
    return ""