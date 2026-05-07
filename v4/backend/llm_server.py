"""
PPT Show 内容生成服务 — App Factory
- 注册所有 Blueprint 路由模块
- 创建共享服务实例（SSE 广播、会话管理、弹幕引擎）
- 端口 8198
"""
from flask import Flask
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
from blueprints.bp_steward import bp_steward, start_scheduler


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
    app.register_blueprint(bp_steward)

    # V4 主动管家：启动 APScheduler 后台线程（默认 09:00 早安 + 用户自定义 cron）
    start_scheduler()

    # ─── 静态文件路由已移除，前端已迁移到 v2/frontend/ ───
    @app.route("/full")
    def full():
        return "前端已迁移到 v2/frontend/，请通过前端开发服务器访问", 302

    @app.route("/teleprompter")
    def teleprompter():
        return "前端已迁移到 v2/frontend/，请通过前端开发服务器访问", 302

    return app


# ─── 主入口 ───
app = create_app()

if __name__ == "__main__":
    print("PPT Show V4 内容生成服务启动: http://localhost:8198")
    print(f"使用模型: {MODEL}")
    print(f"ComfyUI: {comfyui_client.COMFYUI_URL}")
    print(f"TTS: {TTS_URL}")
    print("远控 API: /api/commands (SSE) | /api/status | /api/outline/set")
    print("B站弹幕: /api/bilibili/start {{room_id}} | /api/bilibili/stop")
    print("管家 API: /steward/projects | /steward/triggers | /steward/events (SSE) | /steward/poke\n")
    app.run(host="0.0.0.0", port=8198, debug=False, threaded=True)
