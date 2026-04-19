"""
API 集成测试 — 验证路由注册和基本请求
"""
import os
import sys
import json
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestAppFactory:
    """应用工厂测试"""

    def test_app_creates_successfully(self, app):
        assert app is not None
        assert app.config["TESTING"] is True

    def test_all_blueprints_registered(self, app):
        bp_names = list(app.blueprints.keys())
        assert "generate" in bp_names
        assert "comfyui" in bp_names
        assert "remote" in bp_names
        assert "danmaku" in bp_names
        assert "book" in bp_names
        assert "misc" in bp_names


class TestGenerateRoutes:
    """内容生成路由测试"""

    def test_generate_requires_input(self, client):
        resp = client.post("/generate", json={})
        assert resp.status_code == 400

    def test_summarize_requires_input(self, client):
        resp = client.post("/summarize", json={})
        assert resp.status_code == 400

    def test_golden_quote_requires_input(self, client):
        resp = client.post("/golden_quote", json={})
        assert resp.status_code == 400

    def test_gen_chat_insight_requires_input(self, client):
        resp = client.post("/gen_chat_insight", json={})
        assert resp.status_code == 400

    def test_gen_topology_requires_input(self, client):
        resp = client.post("/gen_topology", json={})
        assert resp.status_code == 400

    def test_expand_topic_requires_input(self, client):
        resp = client.post("/expand_topic", json={})
        assert resp.status_code == 400


class TestComfyUIRoutes:
    """ComfyUI 路由测试"""

    def test_gen_image_requires_prompt(self, client):
        resp = client.post("/gen_image", json={})
        assert resp.status_code == 400

    def test_comfyui_image_requires_filename(self, client):
        resp = client.get("/comfyui_image")
        assert resp.status_code == 400


class TestRemoteRoutes:
    """远控路由测试"""

    def test_session_start(self, client):
        resp = client.post("/api/session/start", json={"mode": "manual"})
        data = json.loads(resp.data)
        assert data["ok"] is True
        assert data["session"]["active"] is True

    def test_mode_set_validates(self, client):
        resp = client.post("/api/mode/set", json={"mode": "invalid"})
        assert resp.status_code == 400

    def test_mode_set_valid(self, client):
        resp = client.post("/api/mode/set", json={"mode": "assist"})
        data = json.loads(resp.data)
        assert data["ok"] is True

    def test_status_endpoint(self, client):
        resp = client.get("/api/status")
        data = json.loads(resp.data)
        assert "session" in data

    def test_teleprompter_state(self, client):
        resp = client.get("/api/teleprompter/state")
        data = json.loads(resp.data)
        assert "outline" in data
        assert "current_index" in data

    def test_outline_set_requires_data(self, client):
        resp = client.post("/api/outline/set", json={})
        assert resp.status_code == 400

    def test_speak_requires_text(self, client):
        resp = client.post("/api/speak/start", json={})
        assert resp.status_code == 400

    def test_interrupt(self, client):
        resp = client.post("/api/interrupt")
        data = json.loads(resp.data)
        assert data["ok"] is True


class TestDanmakuRoutes:
    """弹幕路由测试"""

    def test_danmaku_requires_text(self, client):
        resp = client.post("/api/danmaku", json={"user": "test"})
        assert resp.status_code == 400

    def test_danmaku_submit(self, client):
        resp = client.post("/api/danmaku", json={"text": "测试��幕", "user": "测试用户"})
        data = json.loads(resp.data)
        assert data["ok"] is True
        assert data["buffer_count"] >= 1

    def test_danmaku_buffer(self, client):
        # 先提交一条
        client.post("/api/danmaku", json={"text": "弹幕1", "user": "用户A"})
        resp = client.get("/api/danmaku/buffer")
        data = json.loads(resp.data)
        assert data["count"] >= 1

    def test_topics_endpoint(self, client):
        resp = client.get("/api/topics")
        data = json.loads(resp.data)
        assert "topics" in data
        assert "history" in data

    def test_bilibili_start_requires_room_id(self, client):
        resp = client.post("/api/bilibili/start", json={})
        assert resp.status_code == 400

    def test_bilibili_status(self, client):
        resp = client.get("/api/bilibili/status")
        data = json.loads(resp.data)
        assert "running" in data


class TestBookRoutes:
    """��籍导入路由测试"""

    def test_book_upload_requires_file(self, client):
        resp = client.post("/api/book/upload")
        assert resp.status_code == 400

    def test_book_generate_requires_book_id(self, client):
        resp = client.post("/api/book/generate", json={})
        assert resp.status_code == 400


class TestMiscRoutes:
    """杂项路由测试"""

    def test_filter_sensitive(self, client):
        resp = client.post("/filter_sensitive", json={"text": "这是 ollama 的测试"})
        data = json.loads(resp.data)
        assert "ollama" not in data["text"]

    def test_speak_requires_text(self, client):
        resp = client.post("/speak", json={})
        assert resp.status_code == 400
