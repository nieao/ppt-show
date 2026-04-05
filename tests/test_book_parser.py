"""
book_parser.py 单元测试
"""
import os
import sys
import tempfile
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from book_parser import parse_file, _split_chapters, _split_by_size


class TestSplitChapters:
    """章节分割测试"""

    def test_chinese_chapter_pattern(self):
        text = """第一章 开始的故事
这是第一章的内容，说了很多很多关于开始的事情和背景介绍，包括了各种历史渊源和发展脉络的详细描述。

第二章 发展的道路
这是第二章的内容，讲述了发展中遇到的各种挑战和机遇，以及如何克服困难取得最终成功的完整过程。"""
        chapters = _split_chapters(text)
        assert len(chapters) == 2
        assert "开始" in chapters[0]["title"]
        assert "发展" in chapters[1]["title"]

    def test_markdown_heading_pattern(self):
        text = """# 引言
这是引言部分的内容，介绍了整体背景和目标，详细阐述了研究的动机和方法论框架。

## 第一节
这是第一节的详细内容，包含了核心论点和支撑证据，通过大量实例和数据分析得出了重要结论。

## 第二节
这是第二节的详细内容，进一步展开了讨论，探索了更深层次的理论问题和实践应用。"""
        chapters = _split_chapters(text)
        assert len(chapters) >= 2

    def test_numbered_pattern(self):
        text = """1. 基础概念
基础概念的详细解释内容，包含了定义和用法说明，以及在实际项目中如何正确运用这些基本原理。

2. 进阶应用
进阶应用的详细解释内容，展示了更复杂的使用场景，包含了多个真实案例和最佳实践指南。

3. 高级技巧
高级技巧的详细解释内容，面向有经验的用户，涵盖了性能优化和架构设计方面的深入分析。"""
        chapters = _split_chapters(text)
        assert len(chapters) >= 2

    def test_no_chapters_fallback_to_size_split(self):
        """没有章节标题时按字数分块"""
        text = "\n".join(["这是一段很长的文本，需要被自动分割成多个段落。"] * 300)  # ~6000 字，有换行
        chapters = _split_chapters(text)
        assert len(chapters) >= 2

    def test_short_text_single_chapter(self):
        """短文本不分割"""
        text = "这是一段简短的文字，不需要分章节。"
        chapters = _split_chapters(text)
        # 短文本可能返回 0（低于30字阈值）或 1 章
        assert len(chapters) <= 1


class TestSplitBySize:
    """按大小分块测试"""

    def test_basic_split(self):
        text = "段落一。\n" * 100 + "段落二。\n" * 100
        chapters = _split_by_size(text, chunk_size=200)
        assert len(chapters) >= 2
        for ch in chapters:
            assert "title" in ch
            assert "text" in ch

    def test_small_tail_merged(self):
        """尾部太短时合并到上一章"""
        text = "内容。\n" * 100 + "尾巴"
        chapters = _split_by_size(text, chunk_size=200)
        # 尾部应被合并（如果 < 50���）
        assert all(len(ch["text"]) > 0 for ch in chapters)


class TestParseFile:
    """文件解析集成测试"""

    def test_parse_txt_file(self):
        """解析 TXT 文件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
            f.write("第一章 测试章节\n")
            f.write("这是测试内容，内容需要足够长才能被正确解析。" * 5 + "\n")
            f.write("第二章 第二个章节\n")
            f.write("这是第二章的内容，也需要有足够的文字量才行。" * 5 + "\n")
            tmp_path = f.name

        try:
            result = parse_file(tmp_path)
            assert result["title"] is not None
            assert result["char_count"] > 0
            assert result["chapter_count"] >= 1
            assert len(result["chapters"]) >= 1
        finally:
            os.unlink(tmp_path)

    def test_parse_empty_file_raises(self):
        """空文件应抛出异常"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
            f.write("")
            tmp_path = f.name

        try:
            with pytest.raises(ValueError, match="为空或过短"):
                parse_file(tmp_path)
        finally:
            os.unlink(tmp_path)

    def test_unsupported_format_raises(self):
        """不支持的格式应抛出异常"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.xyz', delete=False) as f:
            f.write("test")
            tmp_path = f.name

        try:
            with pytest.raises(ValueError, match="不支持"):
                parse_file(tmp_path)
        finally:
            os.unlink(tmp_path)


class TestParseFileMd:
    """Markdown 文件解析"""

    def test_parse_md_file(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write("# 标题一\n")
            f.write("这是 Markdown 的第一段内容，需要足够的文本长度。" * 3 + "\n\n")
            f.write("## 标题二\n")
            f.write("这是第二段的详细内容，讨论了一些深层次的话题。" * 3 + "\n")
            tmp_path = f.name

        try:
            result = parse_file(tmp_path)
            assert result["char_count"] > 0
            assert result["chapter_count"] >= 1
        finally:
            os.unlink(tmp_path)
