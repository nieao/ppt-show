"""
书籍导入路由 — /api/book/upload, /api/book/generate
"""
import json
import os
import re
import tempfile
import time
import threading
from flask import Blueprint, request, jsonify, Response, stream_with_context

from services.llm_client import llm_call
from services.utils import parse_llm_json

bp_book = Blueprint("book", __name__)

# 书籍解析结果缓存
_book_cache = {}
_cache_lock = threading.Lock()


@bp_book.route("/api/book/upload", methods=["POST"])
def api_book_upload():
    """上传书籍文件，解析并返回章节结构"""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "缺少文件"}), 400

    filename = f.filename or "unknown.txt"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.pdf', '.docx', '.doc', '.txt', '.md', '.epub', '.mobi'):
        return jsonify({"error": f"不支持的格式: {ext}"}), 400

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    f.save(tmp.name)
    tmp.close()

    try:
        from book_parser import parse_file
        result = parse_file(tmp.name)
        result["title"] = os.path.splitext(filename)[0]

        book_id = f"book_{int(time.time())}"
        with _cache_lock:
            _book_cache[book_id] = result
            if len(_book_cache) > 5:
                oldest = list(_book_cache.keys())[0]
                del _book_cache[oldest]

        return jsonify({
            "book_id": book_id,
            "title": result["title"],
            "char_count": result["char_count"],
            "chapter_count": result["chapter_count"],
            "chapters": [
                {"title": ch["title"], "char_count": len(ch["text"])}
                for ch in result["chapters"]
            ],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@bp_book.route("/api/book/generate", methods=["POST"])
def api_book_generate():
    """将书籍章节转化为教学内容（SSE 流式返回进度）"""
    data = request.json or {}
    book_id = data.get("book_id")
    chapter_indices = data.get("chapters")
    level = data.get("level", 4)
    max_chapters = data.get("max_chapters", 8)

    with _cache_lock:
        book = _book_cache.get(book_id)
    if not book:
        return jsonify({"error": "无效的 book_id，请先上传文件"}), 400

    chapters = book["chapters"]
    if chapter_indices:
        selected = [chapters[i] for i in chapter_indices if i < len(chapters)]
    else:
        selected = chapters[:max_chapters]

    if not selected:
        return jsonify({"error": "没有可用的章节"}), 400

    def gen():
        outline = []
        knowledge_parts = []
        transcripts = []
        tones = []
        levels = []

        yield f'data: {json.dumps({"progress": "start", "total": len(selected)})}\n\n'

        for i, ch in enumerate(selected):
            yield f'data: {json.dumps({"progress": "chapter", "index": i, "title": ch["title"]})}\n\n'

            ch_text = ch["text"][:3000]
            sys_prompt = f"""你是教学内容设计专家。根据书籍章节内容，生成一段教学讲稿。
目标受众难度级别：{level}（1=幼儿园，4=初中，7=研究生）。
只输出 JSON，不要其他文字。"""

            user_prompt = f"""【章节标题】：{ch["title"]}
【章节内容摘要】：
{ch_text}

请生成教学内容，严格按 JSON 格式输出：
{{
  "title": "教学标题（简洁，8-20字）",
  "knowledge": "本章核心知识点摘要（100-200字，包含关键概念、定义、数据）",
  "transcript": ["讲解第1句话", "讲解第2句话", ...],
  "tone": "teach_example 或 teach_script 或 teach_quiz"
}}

要求：
- title：简洁有力的教学标题
- knowledge：提炼核心概念和关键信息
- transcript：8-12 句，每句 15-40 字，口语化，像优秀老师在课堂上讲课
- tone：根据内容自动选择最合适的教学风格"""

            try:
                result_text = llm_call(sys_prompt, user_prompt, max_tokens=1200, temperature=0.6)
                parsed, err = parse_llm_json(result_text)
                if parsed and isinstance(parsed, dict):
                    outline.append(parsed.get("title", ch["title"]))
                    knowledge_parts.append(parsed.get("knowledge", ""))
                    transcripts.append(parsed.get("transcript", []))
                    tones.append(parsed.get("tone", "teach_script"))
                    levels.append(level)
                    yield f'data: {json.dumps({"progress": "done", "index": i, "title": parsed.get("title", ch["title"])})}\n\n'
                else:
                    outline.append(ch["title"])
                    knowledge_parts.append(ch_text[:200])
                    transcripts.append([ch_text[j:j+40] for j in range(0, min(len(ch_text), 400), 40)])
                    tones.append("teach_script")
                    levels.append(level)
                    yield f'data: {json.dumps({"progress": "fallback", "index": i, "title": ch["title"]})}\n\n'
            except Exception as e:
                print(f"[书籍] 章节 {i} 生成失败: {e}")
                outline.append(ch["title"])
                knowledge_parts.append(ch_text[:200])
                transcripts.append([])
                tones.append("teach_script")
                levels.append(level)
                yield f'data: {json.dumps({"progress": "error", "index": i, "error": str(e)[:100]})}\n\n'

        result = {
            "outline": outline,
            "knowledge": "\n\n".join(knowledge_parts),
            "transcripts": transcripts,
            "tones": tones,
            "levels": levels,
        }
        yield f'data: {json.dumps({"progress": "complete", "result": result})}\n\n'

    return Response(stream_with_context(gen()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
