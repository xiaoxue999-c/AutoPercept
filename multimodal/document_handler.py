"""
文档解析处理。

职责：
从 PDF、Word、文本文件中提取纯文本内容。
"""

import os
from utils.logger import get_logger

logger = get_logger(__name__)


def extract_pdf_text(file_path: str) -> str:
    """
    从 PDF 文件中提取文本。

    使用 PyMuPDF（fitz）逐页提取文字。
    对于扫描件 PDF，提取结果可能为空。

    Args:
        file_path: PDF 文件路径

    Returns:
        str: 提取的文本内容
    """
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(file_path)
        texts = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text")
            if text.strip():
                texts.append(f"[第 {page_num + 1} 页]\n{text}")

        doc.close()
        full_text = "\n\n".join(texts)

        if not full_text.strip():
            logger.warning(f"PDF 未提取到文本（可能是扫描件）: {file_path}")

        return full_text

    except ImportError:
        logger.error("PyMuPDF 未安装，请运行: pip install PyMuPDF")
        return f"[无法解析 PDF: 缺少依赖]"
    except Exception as e:
        logger.error(f"PDF 解析失败: {e}")
        return f"[PDF 解析失败: {str(e)}]"


def extract_docx_text(file_path: str) -> str:
    """
    从 Word 文档中提取文本。

    使用 python-docx 库。

    Args:
        file_path: .docx 文件路径

    Returns:
        str: 提取的文本内容
    """
    try:
        from docx import Document

        doc = Document(file_path)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n\n".join(paragraphs)

    except ImportError:
        logger.error("python-docx 未安装，请运行: pip install python-docx")
        return f"[无法解析 Word 文档: 缺少依赖]"
    except Exception as e:
        logger.error(f"Word 文档解析失败: {e}")
        return f"[Word 解析失败: {str(e)}]"