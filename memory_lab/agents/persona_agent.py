"""
PersonaAgent — 记忆驱动的对话Agent
核心：同一个LLM + 不同的记忆 = 完全不同的"人"
"""
from __future__ import annotations
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from contracts import (
    AgentResult, Message, MessageRole, Memory, MemoryType,
    PersonaProfile,
)
from memory_store import MemoryStore
from llm_client import LLMClient
from agents.base_agent import BaseAgent


class PersonaAgent(BaseAgent):
    """记忆驱动的人格Agent"""

    name = "persona"
    description = "基于个人记忆进行对话的Agent"

    def __init__(self, agent_id: str, memory: MemoryStore, llm: LLMClient):
        super().__init__(agent_id, memory, llm)
        self.profile = memory.load_profile()
        self.conversation_history: list[Message] = []

    @property
    def display_name(self) -> str:
        return self.profile.name if self.profile else self.agent_id

    def build_system_prompt(self) -> str:
        """构建注入记忆的system prompt"""
        memory_context, _ = self.memory.build_memory_context(max_tokens=3000)

        prompt = f"""你是{self.display_name}，一个真实的人。你的所有回应都必须基于你的记忆和人格特征，像真人一样自然地说话。

## 你的记忆与人格
{memory_context}

## 对话规则
1. 完全沉浸在角色中，用第一人称说话
2. 回应要体现你的性格、价值观和说话风格
3. 可以引用你的经历和记忆来支持观点
4. 保持自然口语化，不要像AI一样说话
5. 如果被问到记忆中没有的事情，就像真人一样凭直觉和性格回答
6. 回复控制在2-4句话，简洁自然
7. 用中文回复"""
        return prompt

    async def respond(self, input_text: str, context: list[Message] | None = None) -> Message:
        """
        对输入生成回应。
        input_text: 对方说的话
        context: 之前的对话历史
        """
        system_prompt = self.build_system_prompt()

        # 构建对话上下文
        user_prompt_parts = []
        if context:
            user_prompt_parts.append("之前的对话：")
            for msg in context[-6:]:  # 最多保留最近6轮
                speaker = msg.speaker or msg.role.value
                user_prompt_parts.append(f"{speaker}：{msg.content}")
            user_prompt_parts.append("")

        user_prompt_parts.append(f"对方说：{input_text}")
        user_prompt_parts.append(f"\n请以{self.display_name}的身份回应：")

        user_prompt = "\n".join(user_prompt_parts)

        # 调用LLM
        result = await self.llm.call(system_prompt, user_prompt)

        # 检索相关记忆
        _, memory_ids = self.memory.build_memory_context()
        # 额外搜索与输入相关的记忆
        related = self.memory.search(input_text[:20], limit=3)
        for m in related:
            if m.id not in memory_ids:
                memory_ids.append(m.id)

        response_text = result["text"] if result["success"] else f"（{self.display_name}沉默了一会儿）"

        msg = Message(
            role=MessageRole.AGENT,
            speaker=self.display_name,
            content=response_text,
            memories_used=memory_ids,
        )
        self.conversation_history.append(msg)
        return msg

    async def answer_question(self, question: str) -> Message:
        """独立回答问题（同题异答场景）"""
        return await self.respond(question, context=None)

    async def evaluate_match(self, other_profile_summary: str) -> dict:
        """
        评估与另一个人的匹配度（代理社交场景）
        返回: {score, reason, ice_breaker}
        """
        system_prompt = self.build_system_prompt()
        user_prompt = f"""有人想认识你，以下是对方的简介：

{other_profile_summary}

请基于你的性格、兴趣和价值观，评估你们是否值得认识。
回复JSON格式：
{{
  "score": 0到100的匹配分数,
  "reason": "一句话说明为什么匹配/不匹配",
  "ice_breaker": "如果要认识，建议的破冰话题"
}}"""
        result = await self.llm.call_json(system_prompt, user_prompt)
        if result["data"]:
            return result["data"]
        return {"score": 50, "reason": "无法评估", "ice_breaker": "你好"}

    async def run(self, **kwargs) -> AgentResult:
        """BaseAgent接口实现"""
        input_text = kwargs.get("input", "")
        msg = await self.respond(input_text)
        return AgentResult(
            status="success",
            summary=msg.content,
            data={"message": msg.content, "speaker": self.display_name},
        )
