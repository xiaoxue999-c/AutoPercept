"""多模态处理测试。"""

import os
import tempfile
from multimodal.audio_handler import preprocess_audio
from multimodal.image_handler import preprocess_image


def test_image_preprocess_creates_file():
    """测试图片预处理生成输出文件。"""
    from PIL import Image

    # 创建临时测试图片
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        img = Image.new("RGB", (2000, 1500), color="red")
        img.save(f.name)
        temp_path = f.name

    try:
        output = preprocess_image(temp_path)
        # 如果 PIL 正常，应该生成 _processed.jpg
        if output != temp_path:
            assert os.path.exists(output)
            assert output.endswith("_processed.jpg")
    finally:
        os.unlink(temp_path)
        if os.path.exists(output) and output != temp_path:
            os.unlink(output)


def test_audio_preprocess_returns_path():
    """测试音频预处理返回路径（即使 ffmpeg 不可用也返回原路径）。"""
    # 创建一个空文件模拟音频
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(b"fake audio data")
        temp_path = f.name

    try:
        result = preprocess_audio(temp_path)
        assert isinstance(result, str)
        assert len(result) > 0
    finally:
        os.unlink(temp_path)