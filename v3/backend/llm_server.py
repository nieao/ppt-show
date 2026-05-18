"""
PPT Show 内容生成服务 — App Factory
- 注册所有 Blueprint 路由模块
- 创建共享服务实例（SSE 广播、会话管理、弹幕引擎）
- 端口 8098
"""
from flask import Flask, redirect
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

FRONTEND_URL = "http://localhost:5173"


def create_app():
    """Flask 应用工厂"""
    app = Flask(__name__)
    CORS(app)

    broadcaster = SSEBroadcaster()
    session_mgr = SessionManager()
    danmaku_eng = DanmakuEngine(broadcaster=broadcaster)

    init_remote(session_mgr, broadcaster)
    init_danmaku(danmaku_eng, session_mgr, broadcaster)

    app.register_blueprint(bp_generate)
    app.register_blueprint(bp_comfyui)
    app.register_blueprint(bp_remote)
    app.register_blueprint(bp_danmaku)
    app.register_blueprint(bp_book)
    app.register_blueprint(bp_misc)

    @app.route("/")
    def index():
        return {
            "service": "PPT Show V3 LLM Server",
            "status": "ok",
            "frontend": FRONTEND_URL,
        }

    @app.route("/full")
    def full():
        return redirect(FRONTEND_URL, code=302)

    @app.route("/teleprompter")
    def teleprompter():
        return redirect(FRONTEND_URL, code=302)

    return app


app = create_app()

if __name__ == "__main__":
    print("PPT Show V3 内容生成服务启动: http://localhost:8098")
    print(f"前端入口: {FRONTEND_URL}")
    print(f"使用模型: {MODEL}")
    print(f"ComfyUI: {comfyui_client.COMFYUI_URL}")
    print(f"TTS: {TTS_URL}")
    print("远控 API: /api/commands (SSE) | /api/status | /api/outline/set")
    print("B站弹幕: /api/bilibili/start {room_id} | /api/bilibili/stop\n")
    app.run(host="0.0.0.0", port=8098, debug=False, threaded=True)
