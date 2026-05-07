"""
B站直播弹幕监听服务
- 连接B站直播间 WebSocket，实时接收弹幕
- 将弹幕推送到 llm_server 的 /api/danmaku 缓冲区
- 支持命令行独立运行 或 被 llm_server 导入启动
"""
import asyncio
import time
import json
import threading
import urllib.request
from blivedm import BLiveClient, BaseHandler, models


class DanmakuHandler(BaseHandler):
    """弹幕处理器：收到弹幕后推送到 llm_server"""

    def __init__(self, api_url="http://localhost:8098", callback=None):
        self.api_url = api_url
        self.callback = callback  # 可选的直接回调（同进程模式）
        self.stats = {
            "total": 0,
            "gift": 0,
            "sc": 0,
            "start_time": time.time(),
        }

    async def _on_danmaku(self, client, msg: models.DanmakuMessage):
        """收到弹幕"""
        self.stats["total"] += 1
        dm = {
            "platform": "bilibili",
            "roomId": str(client.room_id),
            "user": msg.uname,
            "uid": msg.uid,
            "text": msg.msg,
            "ts": msg.timestamp / 1000 if msg.timestamp else time.time(),
            "extra": {
                "user_level": msg.user_level,
                "admin": msg.admin,
                "guard_level": msg.privilege_type,
                "medal_name": msg.medal_name,
                "medal_level": msg.medal_level,
            },
        }

        if self.callback:
            # 同进程模式：直接调用回调
            self.callback(dm)
        else:
            # 跨进程模式：HTTP 推送
            await self._post_danmaku(dm)

        print(f"[弹幕] {msg.uname}: {msg.msg}")

    async def _on_gift(self, client, msg: models.GiftMessage):
        """收到礼物"""
        self.stats["gift"] += 1
        dm = {
            "platform": "bilibili",
            "roomId": str(client.room_id),
            "user": msg.uname,
            "text": f"[礼物] {msg.gift_name} x{msg.num}",
            "ts": time.time(),
        }
        if self.callback:
            self.callback(dm)
        else:
            await self._post_danmaku(dm)

    async def _on_super_chat(self, client, msg: models.SuperChatMessage):
        """收到醒目留言"""
        self.stats["sc"] += 1
        dm = {
            "platform": "bilibili",
            "roomId": str(client.room_id),
            "user": msg.uname,
            "text": f"[SC ¥{msg.price}] {msg.message}",
            "ts": time.time(),
            "extra": {"price": msg.price, "type": "super_chat"},
        }
        if self.callback:
            self.callback(dm)
        else:
            await self._post_danmaku(dm)

    async def _on_heartbeat(self, client, msg: models.HeartbeatMessage):
        """心跳回调 — 更新人气值"""
        pass  # 静默处理，避免刷屏

    async def _post_danmaku(self, dm):
        """通过 HTTP 推送弹幕到 llm_server"""
        try:
            payload = json.dumps(dm, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                f"{self.api_url}/api/danmaku",
                data=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception as e:
            # 推送失败不阻断弹幕接收
            print(f"[弹幕推送失败] {e}")


class BilibiliDanmakuService:
    """B站弹幕服务：管理连接生命周期"""

    def __init__(self, room_id, api_url="http://localhost:8098", callback=None):
        self.room_id = room_id
        self.api_url = api_url
        self.callback = callback
        self.client = None
        self.handler = None
        self._thread = None
        self._loop = None
        self._running = False

    def start_in_thread(self):
        """在后台线程中启动弹幕监听（供 Flask 主线程调用）"""
        if self._running:
            print(f"[B站弹幕] 已在运行中，房间 {self.room_id}")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        print(f"[B站弹幕] 后台线程已启动，房间 {self.room_id}")

    def stop(self):
        """停止弹幕监听"""
        self._running = False
        if self._loop and self.client:
            asyncio.run_coroutine_threadsafe(self._stop_client(), self._loop)
        print(f"[B站弹幕] 已停止")

    def _run_loop(self):
        """后台线程的事件循环"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._connect_and_listen())
        except Exception as e:
            print(f"[B站弹幕] 事件循环异常: {e}")
        finally:
            self._loop.close()
            self._running = False

    async def _connect_and_listen(self):
        """连接并持续监听"""
        self.handler = DanmakuHandler(
            api_url=self.api_url, callback=self.callback
        )

        while self._running:
            try:
                self.client = BLiveClient(room_id=self.room_id, uid=0)
                self.client.add_handler(self.handler)
                await self.client.init_room()
                print(f"[B站弹幕] 已连接房间 {self.client.room_id}")

                self.client.start()
                await self.client.join()
            except Exception as e:
                print(f"[B站弹幕] 连接异常: {e}")
            finally:
                if self.client:
                    await self.client.stop_and_close()
                    self.client = None

            if self._running:
                print("[B站弹幕] 5秒后重连...")
                await asyncio.sleep(5)

    async def _stop_client(self):
        if self.client:
            self.client.stop()

    @property
    def stats(self):
        if self.handler:
            return self.handler.stats
        return {}

    @property
    def is_running(self):
        return self._running


# ===== 命令行独立运行 =====
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python bilibili_danmaku.py <房间号> [llm_server地址]")
        print("示例: python bilibili_danmaku.py 12345")
        print("      python bilibili_danmaku.py 12345 http://localhost:8098")
        sys.exit(1)

    room_id = int(sys.argv[1])
    api_url = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8098"

    print(f"[B站弹幕] 准备连接房间 {room_id}")
    print(f"[B站弹幕] 推送目标 {api_url}/api/danmaku")
    print("[B站弹幕] Ctrl+C 停止\n")

    service = BilibiliDanmakuService(room_id=room_id, api_url=api_url)

    async def main():
        service.handler = DanmakuHandler(api_url=api_url)
        service.client = BLiveClient(room_id=room_id, uid=0)
        service.client.add_handler(service.handler)
        await service.client.init_room()
        print(f"[B站弹幕] 已连接房间 {service.client.room_id}\n")
        service.client.start()
        try:
            await service.client.join()
        except KeyboardInterrupt:
            pass
        finally:
            await service.client.stop_and_close()
            s = service.handler.stats
            print(f"\n[统计] 弹幕: {s['total']} | 礼物: {s['gift']} | SC: {s['sc']}")

    asyncio.run(main())
