"""
多模态解析节点。

职责：
1. 接收用户上传的语音/图片/PDF 文件
2. 根据文件类型构建对应的 content block
3. 调用 Qwen3.5-Omni 统一解析，提取结构化信息
4. 将解析结果写入 parsed_content

设计决策：
Qwen3.5-Omni 支持原生多模态输入，音频直接传入 base64 编码，
图片传入 image_url，无需额外的 ASR 或 OCR 服务。
这简化了架构，也降低了多服务拼接带来的错误率。
"""
"""
多模态解析节点（豆包驱动）。

关键变更：
将模型调用从 Qwen3.5-Omni 替换为豆包 Seed 2.0。
豆包原生支持文本 + 图片 + 语音 + 视频输入，
content block 格式与 Qwen 基本兼容，只需调整 audio 字段的格式。
"""
from prompts import load_prompt
import base64
import json
import os
from core.state import AgentState
from models.doubao_client import call_doubao_multimodal
from multimodal.audio_handler import preprocess_audio
from multimodal.image_handler import preprocess_image
from multimodal.document_handler import extract_pdf_text, extract_docx_text
from utils.logger import get_logger


logger = get_logger(__name__)

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
PDF_EXTENSIONS = {".pdf"}
DOCX_EXTENSIONS = {".docx", ".doc"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}

async def multimodal_parser_node(state: AgentState) -> dict:
    """多模态解析节点（异步版）。"""

    raw_files = state.get("raw_files", [])
    question = state.get("current_question", "")

    if not raw_files:
        return {
            "parsed_content": {},
            "completed_steps": state.get("completed_steps", []) + ["无文件需要解析"],
        }

    # --- 构建 content blocks（与原逻辑相同）---
    content_blocks = []
    for file_path in raw_files:
        if not os.path.exists(file_path):
            continue

        ext = os.path.splitext(file_path)[1].lower()

        if ext in AUDIO_EXTENSIONS:
            processed_path = preprocess_audio(file_path)
            audio_b64 = base64.b64encode(open(processed_path, "rb").read()).decode()
            content_blocks.append({
                "type": "input_audio",
                "input_audio": {"data": audio_b64, "format": "wav"},
            })

        elif ext in IMAGE_EXTENSIONS:
            processed_path = preprocess_image(file_path)
            image_b64 = base64.b64encode(open(processed_path, "rb").read()).decode()
            mime = "image/jpeg" if processed_path.endswith(".jpg") else "image/png"
            content_blocks.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{image_b64}"},
            })

        elif ext in PDF_EXTENSIONS:
            pdf_text = extract_pdf_text(file_path)
            content_blocks.append({
                "type": "text",
                "text": f"[PDF文档: {os.path.basename(file_path)}]\n{pdf_text}",
            })

        elif ext in DOCX_EXTENSIONS:
            docx_text = extract_docx_text(file_path)
            content_blocks.append({
                "type": "text",
                "text": f"[Word文档: {os.path.basename(file_path)}]\n{docx_text}",
            })

        elif ext in TEXT_EXTENSIONS:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                text_content = f.read()
            content_blocks.append({
                "type": "text",
                "text": f"[文本文件: {os.path.basename(file_path)}]\n{text_content[:5000]}",
            })

    if question:
        content_blocks.append({"type": "text", "text": f"\n用户问题：{question}"})

    if not content_blocks:
        return {
            "parsed_content": {},
            "completed_steps": state.get("completed_steps", []) + ["无有效文件"],
        }

    # --- 提示词从文件加载 ---
    parse_prompt = load_prompt("multimodal_parser")
    content_blocks.append({"type": "text", "text": parse_prompt})

    # --- 异步调用豆包 ---
    try:
        response = await call_doubao_multimodal(
            content_blocks=content_blocks,
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        parsed = json.loads(response)
    except Exception as e:
        logger.error(f"豆包多模态解析失败: {e}", exc_info=True)
        parsed = {"text_summary": "解析失败", "error": str(e)}

    return {
        "parsed_content": parsed,
        "completed_steps": state.get("completed_steps", []) + [
            f"豆包多模态解析完成: {len(raw_files)} 个文件"
        ],
    }