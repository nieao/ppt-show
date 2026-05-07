"""
书籍解析模块 — 支持 PDF / DOCX / TXT / MOBI / EPUB
提取纯文本，按章节初步分割
"""
import os
import re
import chardet


def parse_file(filepath):
    """解析文件，返回 { title, chapters: [{title, text}], raw_text }"""
    ext = os.path.splitext(filepath)[1].lower()
    filename = os.path.splitext(os.path.basename(filepath))[0]

    parsers = {
        '.pdf': _parse_pdf,
        '.docx': _parse_docx,
        '.doc': _parse_docx,
        '.txt': _parse_txt,
        '.md': _parse_txt,
        '.epub': _parse_epub,
        '.mobi': _parse_mobi,
    }

    parser = parsers.get(ext)
    if not parser:
        raise ValueError(f"不支持的文件格式: {ext}（支持 PDF/DOCX/TXT/EPUB/MOBI）")

    raw_text = parser(filepath)
    if not raw_text or len(raw_text.strip()) < 50:
        raise ValueError("文件内容为空或过短")

    # 按章节标题分割
    chapters = _split_chapters(raw_text)

    return {
        "title": filename,
        "chapters": chapters,
        "raw_text": raw_text,
        "char_count": len(raw_text),
        "chapter_count": len(chapters),
    }


def _parse_pdf(filepath):
    """PDF 解析"""
    import pdfplumber
    texts = []
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                texts.append(text)
    return "\n\n".join(texts)


def _parse_docx(filepath):
    """DOCX 解析"""
    import docx
    doc = docx.Document(filepath)
    texts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            # 保留标题层级信息
            if para.style and para.style.name.startswith('Heading'):
                level = para.style.name.replace('Heading ', '').strip()
                texts.append(f"\n{'#' * min(int(level) if level.isdigit() else 1, 3)} {text}\n")
            else:
                texts.append(text)
    return "\n".join(texts)


def _parse_txt(filepath):
    """TXT/MD 解析（自动检测编码）"""
    with open(filepath, 'rb') as f:
        raw = f.read()
    detected = chardet.detect(raw)
    encoding = detected.get('encoding', 'utf-8') or 'utf-8'
    try:
        return raw.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        return raw.decode('utf-8', errors='replace')


def _parse_epub(filepath):
    """EPUB 解析"""
    from ebooklib import epub
    from html.parser import HTMLParser

    book = epub.read_epub(filepath)
    texts = []

    class _HTMLStripper(HTMLParser):
        def __init__(self):
            super().__init__()
            self.result = []
        def handle_data(self, data):
            self.result.append(data)
        def get_text(self):
            return ''.join(self.result)

    for item in book.get_items():
        if item.get_type() == 9:  # ITEM_DOCUMENT
            content = item.get_content().decode('utf-8', errors='replace')
            stripper = _HTMLStripper()
            stripper.feed(content)
            text = stripper.get_text().strip()
            if text and len(text) > 20:
                texts.append(text)

    return "\n\n".join(texts)


def _parse_mobi(filepath):
    """MOBI 解析 — 尝试 mobi 库，降级为当 EPUB 处理"""
    try:
        import mobi
        tempdir, _ = mobi.extract(filepath)
        # mobi 库提取后生成 epub/html 文件
        for root, dirs, files in os.walk(tempdir):
            for f in files:
                if f.endswith('.html') or f.endswith('.htm'):
                    return _parse_txt(os.path.join(root, f))
                if f.endswith('.epub'):
                    return _parse_epub(os.path.join(root, f))
        raise ValueError("MOBI 提取后未找到可读内容")
    except ImportError:
        raise ValueError("MOBI 格式需要安装 mobi 库: pip install mobi")


def _split_chapters(text):
    """按章节标题分割文本"""
    # 匹配常见章节模式
    patterns = [
        # 中文章节：第X章、第X节、第X部分
        r'^(第[一二三四五六七八九十百千\d]+[章节部分篇回]\s*.{0,40})',
        # Markdown 标题
        r'^(#{1,3}\s+.{2,40})',
        # 数字编号：1. 2. 或 1、2、
        r'^(\d{1,3}[.、]\s*.{2,40})',
        # Chapter X
        r'^(Chapter\s+\d+.{0,40})',
        # PART / SECTION
        r'^((?:PART|Part|SECTION|Section)\s+\w+.{0,40})',
    ]

    combined = '|'.join(f'(?:{p})' for p in patterns)
    splits = re.split(f'({combined})', text, flags=re.MULTILINE)

    chapters = []
    current_title = "前言"
    current_text = []

    for part in splits:
        if not part:
            continue
        # 检查是否是章节标题
        is_title = bool(re.match(combined, part.strip(), re.MULTILINE))
        if is_title:
            # 保存之前的章节
            if current_text:
                joined = "\n".join(current_text).strip()
                if len(joined) > 30:
                    chapters.append({"title": current_title.strip(), "text": joined})
            current_title = part.strip().lstrip('#').strip()
            current_text = []
        else:
            current_text.append(part)

    # 最后一章
    if current_text:
        joined = "\n".join(current_text).strip()
        if len(joined) > 30:
            chapters.append({"title": current_title.strip(), "text": joined})

    # 如果没检测到章节，按字数均匀分块（每块约 2000 字）
    if len(chapters) <= 1 and len(text) > 3000:
        chapters = _split_by_size(text, chunk_size=2000)

    return chapters


def _split_by_size(text, chunk_size=2000):
    """按段落边界分块，每块约 chunk_size 字"""
    paragraphs = text.split('\n')
    chapters = []
    current = []
    current_len = 0
    idx = 1

    for para in paragraphs:
        current.append(para)
        current_len += len(para)
        if current_len >= chunk_size:
            chapters.append({
                "title": f"第 {idx} 节",
                "text": "\n".join(current).strip(),
            })
            current = []
            current_len = 0
            idx += 1

    if current:
        joined = "\n".join(current).strip()
        if len(joined) > 50:
            chapters.append({"title": f"第 {idx} 节", "text": joined})
        elif chapters:
            # 尾巴太短，合并到上一章
            chapters[-1]["text"] += "\n" + joined

    return chapters


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python book_parser.py <文件路径>")
        sys.exit(1)
    result = parse_file(sys.argv[1])
    print(f"标题: {result['title']}")
    print(f"总字数: {result['char_count']}")
    print(f"章节数: {result['chapter_count']}")
    for i, ch in enumerate(result['chapters']):
        print(f"  [{i+1}] {ch['title']} ({len(ch['text'])}字)")
