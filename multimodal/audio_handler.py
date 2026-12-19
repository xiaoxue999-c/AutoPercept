"""
音频文件预处理。

职责：
将各种格式的音频统一转换为 Qwen3.5-Omni 支持的格式。
当前策略：统一转为 WAV，16kHz 采样率，单声道。
"""

import os
import subprocess
from utils.logger import get_logger

logger = get_logger(__name__)

# Qwen3.5-Omni 推荐的音频参数
TARGET_SAMPLE_RATE = 16000
TARGET_CHANNELS = 1


def preprocess_audio(input_path: str, output_dir: str = None) -> str:
    """
    预处理音频文件：转换格式、统一采样率和声道数。

    使用 ffmpeg 进行转换（需要系统安装 ffmpeg）。

    Args:
        input_path: 输入音频文件路径
        output_dir: 输出目录，默认为输入文件所在目录

    Returns:
        str: 处理后的文件路径（WAV 格式）
    """
    if output_dir is None:
        output_dir = os.path.dirname(input_path)

    # 生成输出路径：原文件名 + _processed.wav
    base_name = os.path.splitext(os.path.basename(input_path))[0]
    output_path = os.path.join(output_dir, f"{base_name}_processed.wav")

    # 如果输入已经是目标格式且采样率正确，直接返回
    if input_path.endswith(".wav"):
        # 简单检查：如果文件不大且已经是 wav，可以跳过转换
        # 这里为了安全起见仍然执行转换
        pass

    try:
        # 使用 ffmpeg 转换：-ar 采样率，-ac 声道数，-f 格式
        cmd = [
            "ffmpeg", "-y",                    # -y 覆盖输出文件
            "-i", input_path,                  # 输入文件
            "-ar", str(TARGET_SAMPLE_RATE),    # 采样率
            "-ac", str(TARGET_CHANNELS),       # 声道数
            "-f", "wav",                       # 输出格式
            output_path,
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60
        )

        if result.returncode != 0:
            logger.warning(f"ffmpeg 转换失败，使用原始文件: {result.stderr[:200]}")
            return input_path

        logger.info(f"音频预处理完成: {output_path}")
        return output_path

    except FileNotFoundError:
        # ffmpeg 未安装，返回原始文件
        logger.warning("ffmpeg 未安装，跳过音频预处理")
        return input_path
    except Exception as e:
        logger.error(f"音频预处理失败: {e}")
        return input_path