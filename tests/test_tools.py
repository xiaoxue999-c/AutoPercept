"""工具函数测试。"""

from core.tools.rag_tool import _chunk_text


def test_chunk_text_basic():
    """测试文本分块。"""
    text = "A" * 2000
    chunks = _chunk_text(text, chunk_size=800, overlap=100)
    assert len(chunks) >= 2
    # 每块长度不超过 chunk_size
    for chunk in chunks:
        assert len(chunk) <= 800


def test_chunk_text_empty():
    """测试空文本。"""
    assert _chunk_text("", 800, 100) == []
    assert _chunk_text("   ", 800, 100) == []


def test_chunk_text_short():
    """测试短文本。"""
    chunks = _chunk_text("Hello", 800, 100)
    assert len(chunks) == 1
    assert chunks[0] == "Hello"