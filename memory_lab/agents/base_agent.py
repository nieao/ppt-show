"""
基础Agent — 所有Agent的父类
灵感来源: agent-auto-pipeline-auto/packages/agents/base-agent.ts
"""
from __future__ import annotations
import time
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from contracts import AgentResult, Message, MessageRole
from memory_store import MemoryStore
from llm_client import LLMClient


class BaseAgent:
    """所有Agent的基类"""

    name: str = "base"
    description: str = ""

    def __init__(self, agent_id: str, memory: MemoryStore, llm: LLMClient):
        self.agent_id = agent_id
        self.memory = memory
        self.llm = llm

    async def execute(self, **kwargs) -> AgentResult:
        """执行生命周期管理"""
        start = time.time()
        try:
            result = await self.run(**kwargs)
            result.duration_ms = int((time.time() - start) * 1000)
            return result
        except Exception as e:
            return AgentResult(
                status="failed",
                summary=f"{self.name} 执行失败: {e}",
                duration_ms=int((time.time() - start) * 1000),
            )

    async def run(self, **kwargs) -> AgentResult:
        """子类实现"""
        raise NotImplementedError
