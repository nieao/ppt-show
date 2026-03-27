"""
LLM客户端 — Claude CLI subprocess调用
灵感来源: agent-auto-pipeline-auto/packages/core/llm-client.ts
"""
from __future__ import annotations
import asyncio
import os
import platform
import shutil
import time
import json


class LLMClient:
    """Claude CLI 调用封装"""

    def __init__(self, model: str = "", timeout: int = 120):
        self.model = model
        self.timeout = timeout
        self._call_count = 0
        self._last_call_time = 0.0
        # Windows 上需要用 claude.cmd
        self._claude_cmd = self._find_claude()

    @staticmethod
    def _find_claude() -> str:
        """找到 claude 可执行文件路径"""
        if platform.system() == "Windows":
            # 优先找 .cmd 版本
            cmd_path = shutil.which("claude.cmd")
            if cmd_path:
                return cmd_path
            # npm global 路径
            npm_global = os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd")
            if os.path.exists(npm_global):
                return npm_global
        return shutil.which("claude") or "claude"

    async def call(self, system_prompt: str, user_prompt: str, model: str | None = None) -> dict:
        """
        调用 Claude CLI，返回 {text, duration_ms, success, error}
        """
        # 简单限速：至少间隔1秒
        now = time.time()
        if now - self._last_call_time < 1.0:
            await asyncio.sleep(1.0 - (now - self._last_call_time))
        self._last_call_time = time.time()

        use_model = model or self.model
        cmd = [self._claude_cmd, "-p", "--output-format", "text"]
        if use_model:
            cmd.extend(["--model", use_model])
        if system_prompt:
            cmd.extend(["--system-prompt", system_prompt])

        start = time.time()
        try:
            if platform.system() == "Windows":
                # Windows 下 .cmd 文件需要通过 shell 执行
                # 用 subprocess 模块替代 asyncio（避免 shell 限制）
                import subprocess
                result_proc = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: subprocess.run(
                        cmd,
                        input=user_prompt.encode("utf-8"),
                        capture_output=True,
                        timeout=self.timeout,
                        shell=True,
                    )
                )
                duration_ms = int((time.time() - start) * 1000)
                self._call_count += 1
                if result_proc.returncode != 0:
                    return {
                        "text": "",
                        "duration_ms": duration_ms,
                        "success": False,
                        "error": result_proc.stderr.decode("utf-8", errors="replace"),
                    }
                return {
                    "text": result_proc.stdout.decode("utf-8").strip(),
                    "duration_ms": duration_ms,
                    "success": True,
                    "error": None,
                }

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=user_prompt.encode("utf-8")),
                timeout=self.timeout,
            )
            duration_ms = int((time.time() - start) * 1000)
            self._call_count += 1

            if proc.returncode != 0:
                return {
                    "text": "",
                    "duration_ms": duration_ms,
                    "success": False,
                    "error": stderr.decode("utf-8", errors="replace"),
                }
            return {
                "text": stdout.decode("utf-8").strip(),
                "duration_ms": duration_ms,
                "success": True,
                "error": None,
            }
        except asyncio.TimeoutError:
            duration_ms = int((time.time() - start) * 1000)
            return {
                "text": "",
                "duration_ms": duration_ms,
                "success": False,
                "error": f"超时 ({self.timeout}s)",
            }
        except Exception as e:
            duration_ms = int((time.time() - start) * 1000)
            return {
                "text": "",
                "duration_ms": duration_ms,
                "success": False,
                "error": str(e),
            }

    async def call_json(self, system_prompt: str, user_prompt: str) -> dict:
        """调用LLM并解析JSON返回"""
        result = await self.call(
            system_prompt + "\n\n请严格以JSON格式回复，不要包含其他文本。",
            user_prompt,
        )
        if not result["success"]:
            return {"data": None, "error": result["error"]}
        try:
            # 尝试提取JSON块
            text = result["text"]
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0]
            elif "```" in text:
                text = text.split("```")[1].split("```")[0]
            data = json.loads(text.strip())
            return {"data": data, "error": None}
        except json.JSONDecodeError as e:
            return {"data": None, "error": f"JSON解析失败: {e}"}

    @property
    def stats(self) -> dict:
        return {"call_count": self._call_count, "model": self.model}
