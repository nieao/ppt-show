"""
PPT Show 内容生成服务 — App Factory
- 注册所有 Blueprint 路由模块
- 创建共享服务实例（SSE 广播、会话管理、弹幕引擎）
- 端口 8098
"""
from flask import Flask, send_from_directory
from flask_cors import CORS

from services.utils import SSEBroadcaster
from services.session_manager import SessionManager
from services.danmaku_engine import DanmakuEngine
from services.llm_client import MODEL
from services import comfyui_client

from blueprints.bp_generate import bp_generate
from blueprints.bp_comfyui import bp_comfyui
from blueprints.bp_remote import bp_remote, init_remote
from blueprints.bp_danmaku import bp_danmaku, init_danmaku
from blueprints.bp_book import bp_book
from blueprints.bp_misc import bp_misc, TTS_URL


def create_app():
    """Flask 应用工厂"""
    app = Flask(__name__)
    CORS(app)

    # ─── 创建共享服务实例 ───
    broadcaster = SSEBroadcaster()
    session_mgr = SessionManager()
    danmaku_eng = DanmakuEngine(broadcaster=broadcaster)

    # ─── 注入依赖到 Blueprints ───
    init_remote(session_mgr, broadcaster)
    init_danmaku(danmaku_eng, session_mgr, broadcaster)

    # ─── 注册所有 Blueprints ───
    app.register_blueprint(bp_generate)
    app.register_blueprint(bp_comfyui)
    app.register_blueprint(bp_remote)
    app.register_blueprint(bp_danmaku)
    app.register_blueprint(bp_book)
    app.register_blueprint(bp_misc)

    # ─── 静态文件路由（ASR 服务端也有，这里做备用）───
    @app.route("/full")
    def full():
        return send_from_directory(".", "test_full.html")

    @app.route("/teleprompter")
    def teleprompter():
        return send_from_directory(".", "teleprompter.html")

    return app


# ─── 主入口 ───
app = create_app()

if __name__ == "__main__":
    print("PPT Show 内容生成服务启动: http://localhost:8098")
    print(f"使用模型: {MODEL}")
    print(f"ComfyUI: {comfyui_client.COMFYUI_URL}")
    print(f"TTS: {TTS_URL}")
    print("远控 API: /api/commands (SSE) | /api/status | /api/outline/set")
    print("B站弹幕: /api/bilibili/start {{room_id}} | /api/bilibili/stop\n")
    app.run(host="0.0.0.0", port=8098, debug=False, threaded=True)
