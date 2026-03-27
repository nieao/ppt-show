"""
对话编排引擎 — 控制Agent之间/人与Agent之间的对话流程
灵感来源: agent-auto-pipeline-auto/packages/orchestrator/orchestrator.ts
"""
from __future__ import annotations
import asyncio
import time
import json
from contracts import (
    Conversation, ConversationMode, Message, MessageRole,
    Scenario, ScenarioType,
)
from memory_store import MemoryStore
from llm_client import LLMClient
from agents.persona_agent import PersonaAgent
import random
from persona_loader import load_sample_persona, SAMPLE_PERSONAS, random_topic_with_scenario, random_topic, random_scenario


class ConversationEngine:
    """对话编排器"""

    def __init__(self, data_dir: str = "data/personas", model: str = ""):
        self.data_dir = data_dir
        self.llm = LLMClient(model=model)
        self.agents: dict[str, PersonaAgent] = {}
        self.conversations: dict[str, Conversation] = {}
        self._event_callbacks: list = []
        # 长对话后台任务管理
        self._running_dialogues: dict[str, bool] = {}  # conv_id -> running

    def on_event(self, callback):
        """注册事件回调（用于SSE推送）"""
        self._event_callbacks.append(callback)

    def _emit(self, event_type: str, data: dict):
        for cb in self._event_callbacks:
            cb(event_type, data)

    # ─── Agent管理 ───

    def load_agent(self, persona_key: str) -> PersonaAgent:
        """加载一个Agent"""
        if persona_key in self.agents:
            return self.agents[persona_key]

        store = load_sample_persona(persona_key, data_dir=self.data_dir)
        agent = PersonaAgent(persona_key, store, self.llm)
        self.agents[persona_key] = agent
        self._emit("agent_loaded", {
            "id": persona_key,
            "name": agent.display_name,
            "memory_count": store.count(),
            "types": store.get_all_types_count(),
        })
        return agent

    def load_all_sample_agents(self) -> list[PersonaAgent]:
        """加载所有内置Agent"""
        agents = []
        for key in SAMPLE_PERSONAS:
            agents.append(self.load_agent(key))
        return agents

    def get_agent_info(self, persona_key: str) -> dict:
        """获取Agent信息"""
        agent = self.agents.get(persona_key)
        if not agent:
            return {}
        profile = agent.profile
        store = agent.memory
        return {
            "id": persona_key,
            "name": agent.display_name,
            "age": profile.age if profile else 0,
            "gender": profile.gender if profile else "",
            "occupation": profile.occupation if profile else "",
            "background": profile.background if profile else "",
            "communication_style": profile.communication_style if profile else "",
            "big_five": {
                "openness": profile.big_five.openness,
                "conscientiousness": profile.big_five.conscientiousness,
                "extraversion": profile.big_five.extraversion,
                "agreeableness": profile.big_five.agreeableness,
                "neuroticism": profile.big_five.neuroticism,
            } if profile else {},
            "values": profile.values if profile else [],
            "interests": profile.interests if profile else [],
            "memory_count": store.count(),
            "memory_types": store.get_all_types_count(),
        }

    # ─── 场景1：同题异答 ───

    async def same_question(self, question: str, agent_keys: list[str] | None = None) -> dict:
        """
        同一个问题，多个Agent分别回答。
        返回: {question, answers: [{agent, name, answer, memories_used}]}
        """
        if not agent_keys:
            agent_keys = list(SAMPLE_PERSONAS.keys())

        self._emit("scenario_start", {"type": "same_question", "question": question})
        answers = []

        for key in agent_keys:
            agent = self.load_agent(key)
            self._emit("agent_thinking", {"agent": key, "name": agent.display_name})

            msg = await agent.answer_question(question)
            answer = {
                "agent": key,
                "name": agent.display_name,
                "answer": msg.content,
                "memories_used": msg.memories_used,
            }
            answers.append(answer)
            self._emit("agent_answered", answer)

        result = {"question": question, "answers": answers}
        self._emit("scenario_end", result)
        return result

    # ─── 场景2：Agent-to-Agent 长时对话（随机匹配人选+话题+场合） ───

    def _random_pair(self, exclude: list[str] | None = None) -> tuple[str, str]:
        """从所有已加载Agent中随机选2个不同的人"""
        pool = [k for k in self.agents if k not in (exclude or [])]
        if len(pool) < 2:
            pool = list(self.agents.keys())
        pair = random.sample(pool, 2)
        return pair[0], pair[1]

    async def agent_dialogue(
        self,
        agent_a_key: str = "",
        agent_b_key: str = "",
        topic: str = "",
        duration_hours: float = 8.0,
        turn_interval: int = 30,
        scenario_name: str = "",
        shuffle_people: bool = True,
    ) -> Conversation:
        """
        长时对话（后台运行）。
        agent_a_key/agent_b_key: 留空=随机匹配
        topic: 留空=随机话题
        shuffle_people: 每20轮是否换人（默认开启）
        """
        # 随机匹配对话人
        if not agent_a_key or not agent_b_key:
            agent_a_key, agent_b_key = self._random_pair()
        elif agent_a_key == agent_b_key:
            all_keys = [k for k in self.agents if k != agent_a_key]
            agent_b_key = random.choice(all_keys) if all_keys else agent_a_key

        agent_a = self.load_agent(agent_a_key)
        agent_b = self.load_agent(agent_b_key)

        # 随机话题/场合
        if not topic:
            topic = random_topic()
        if not scenario_name:
            scenario = random_scenario()
        else:
            from persona_loader import SCENARIOS
            scenario = next((s for s in SCENARIOS if s["name"] == scenario_name), random_scenario())

        duration_sec = int(duration_hours * 3600)

        conv = Conversation(
            mode=ConversationMode.AGENT_TO_AGENT,
            topic=topic,
            participants=[agent_a_key, agent_b_key],
            max_turns=999999,
        )
        self.conversations[conv.id] = conv
        self._running_dialogues[conv.id] = True

        # 当前轮的对话双方（会被换人逻辑更新）
        cur_a_key, cur_b_key = agent_a_key, agent_b_key
        cur_a, cur_b = agent_a, agent_b
        cur_topic = topic
        cur_scenario = scenario

        self._emit("conversation_start", {
            "id": conv.id,
            "topic": cur_topic,
            "scenario": cur_scenario["name"],
            "scenario_prompt": cur_scenario["prompt"],
            "participants": [cur_a.display_name, cur_b.display_name],
            "duration_hours": duration_hours,
            "turn_interval": turn_interval,
            "shuffle_people": shuffle_people,
        })

        start_time = time.time()
        turn = 0

        # 第一轮
        turn += 1
        opening = f"【场景】{cur_scenario['prompt']}\n【话题】{cur_topic}\n\n请在这个场景中，自然地就这个话题分享你的看法。"
        self._emit("agent_thinking", {"agent": cur_a_key, "name": cur_a.display_name})
        first_msg = await cur_a.respond(opening)
        conv.messages.append(first_msg)
        elapsed = time.time() - start_time
        self._emit("message", {
            "conversation_id": conv.id,
            "turn": turn,
            "speaker": first_msg.speaker,
            "content": first_msg.content,
            "memories_used": first_msg.memories_used,
            "elapsed_sec": int(elapsed),
            "elapsed_display": self._format_elapsed(elapsed),
        })

        # 持续对话
        while self._running_dialogues.get(conv.id, False):
            elapsed = time.time() - start_time
            if elapsed >= duration_sec:
                break

            # 轮间等待
            for _ in range(turn_interval):
                if not self._running_dialogues.get(conv.id, False):
                    break
                await asyncio.sleep(1)
            if not self._running_dialogues.get(conv.id, False):
                break

            turn += 1

            # ─── 每20轮：随机换话题+场合+对话人 ───
            if turn % 20 == 0:
                new_topic, new_scenario = random_topic_with_scenario()
                cur_topic = new_topic
                cur_scenario = new_scenario

                # 换人：从7人中随机抽2个新人
                if shuffle_people:
                    new_a_key, new_b_key = self._random_pair()
                    cur_a_key, cur_b_key = new_a_key, new_b_key
                    cur_a = self.load_agent(cur_a_key)
                    cur_b = self.load_agent(cur_b_key)
                    # 更新参与者记录
                    for k in [cur_a_key, cur_b_key]:
                        if k not in conv.participants:
                            conv.participants.append(k)

                elapsed = time.time() - start_time
                self._emit("topic_shift", {
                    "conversation_id": conv.id,
                    "turn": turn,
                    "new_topic": cur_topic,
                    "new_scenario": cur_scenario["name"],
                    "new_participants": [cur_a.display_name, cur_b.display_name],
                    "elapsed_display": self._format_elapsed(elapsed),
                })

                # 新一轮的开场
                opening = f"【场景切换】{cur_scenario['prompt']}\n【新话题】{cur_topic}\n\n请在这个新场景中，自然地聊聊这个话题。"
                self._emit("agent_thinking", {"agent": cur_a_key, "name": cur_a.display_name})
                try:
                    msg = await cur_a.respond(opening)
                    conv.messages.append(msg)
                    elapsed = time.time() - start_time
                    self._emit("message", {
                        "conversation_id": conv.id,
                        "turn": turn,
                        "speaker": msg.speaker,
                        "content": msg.content,
                        "memories_used": msg.memories_used,
                        "elapsed_sec": int(elapsed),
                        "elapsed_display": self._format_elapsed(elapsed),
                    })
                except Exception as e:
                    self._emit("dialogue_error", {"conversation_id": conv.id, "turn": turn, "error": str(e)})
                    await asyncio.sleep(10)
                continue

            # 正常交替发言
            if turn % 2 == 0:
                current, current_key = cur_b, cur_b_key
            else:
                current, current_key = cur_a, cur_a_key

            last_content = conv.messages[-1].content
            self._emit("agent_thinking", {"agent": current_key, "name": current.display_name})

            try:
                msg = await current.respond(last_content, context=conv.messages[-10:])
                conv.messages.append(msg)
                elapsed = time.time() - start_time
                self._emit("message", {
                    "conversation_id": conv.id,
                    "turn": turn,
                    "speaker": msg.speaker,
                    "content": msg.content,
                    "memories_used": msg.memories_used,
                    "elapsed_sec": int(elapsed),
                    "elapsed_display": self._format_elapsed(elapsed),
                })
            except Exception as e:
                self._emit("dialogue_error", {"conversation_id": conv.id, "turn": turn, "error": str(e)})
                await asyncio.sleep(10)
                continue

            # 每50轮状态汇总
            if turn % 50 == 0:
                elapsed = time.time() - start_time
                remaining = duration_sec - elapsed
                self._emit("dialogue_status", {
                    "conversation_id": conv.id,
                    "turn": turn,
                    "elapsed_display": self._format_elapsed(elapsed),
                    "remaining_display": self._format_elapsed(remaining),
                    "total_messages": len(conv.messages),
                    "current_pair": [cur_a.display_name, cur_b.display_name],
                })

        # 结束
        self._running_dialogues.pop(conv.id, None)
        elapsed = time.time() - start_time
        self._emit("conversation_end", {
            "id": conv.id,
            "total_turns": len(conv.messages),
            "total_duration": self._format_elapsed(elapsed),
            "all_participants": conv.participants,
        })
        return conv

    def stop_dialogue(self, conversation_id: str) -> bool:
        """停止正在运行的长对话"""
        if conversation_id in self._running_dialogues:
            self._running_dialogues[conversation_id] = False
            self._emit("dialogue_stopped", {"conversation_id": conversation_id})
            return True
        return False

    def get_running_dialogues(self) -> list[dict]:
        """获取所有正在运行的对话"""
        result = []
        for conv_id, running in self._running_dialogues.items():
            if running and conv_id in self.conversations:
                conv = self.conversations[conv_id]
                result.append({
                    "id": conv_id,
                    "topic": conv.topic,
                    "participants": conv.participants,
                    "turns": len(conv.messages),
                    "running": True,
                })
        return result

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        """格式化经过时间"""
        s = int(max(0, seconds))
        h = s // 3600
        m = (s % 3600) // 60
        sec = s % 60
        if h > 0:
            return f"{h}小时{m}分{sec}秒"
        elif m > 0:
            return f"{m}分{sec}秒"
        return f"{sec}秒"

    # ─── 场景3：人-Agent对话 ───

    async def human_to_agent(self, agent_key: str, human_message: str, conversation_id: str | None = None) -> Message:
        """人与Agent对话"""
        agent = self.load_agent(agent_key)

        # 获取或创建会话
        if conversation_id and conversation_id in self.conversations:
            conv = self.conversations[conversation_id]
        else:
            conv = Conversation(
                mode=ConversationMode.HUMAN_TO_AGENT,
                participants=[agent_key, "human"],
            )
            self.conversations[conv.id] = conv
            conversation_id = conv.id

        # 记录人类消息
        human_msg = Message(role=MessageRole.USER, speaker="你", content=human_message)
        conv.messages.append(human_msg)

        # Agent回应
        msg = await agent.respond(human_message, context=conv.messages)
        conv.messages.append(msg)

        self._emit("message", {
            "conversation_id": conversation_id,
            "turn": len(conv.messages),
            "speaker": msg.speaker,
            "content": msg.content,
            "memories_used": msg.memories_used,
        })
        return msg

    # ─── 场景5：Agent代理社交匹配 ───

    async def social_matching(self, agent_a_key: str, agent_b_key: str) -> dict:
        """两个Agent互相评估匹配度"""
        agent_a = self.load_agent(agent_a_key)
        agent_b = self.load_agent(agent_b_key)

        # 生成对方的画像摘要
        summary_a, _ = agent_a.memory.build_memory_context(max_tokens=500)
        summary_b, _ = agent_b.memory.build_memory_context(max_tokens=500)

        self._emit("matching_start", {
            "agent_a": agent_a.display_name,
            "agent_b": agent_b.display_name,
        })

        # 双向评估
        eval_a, eval_b = await asyncio.gather(
            agent_a.evaluate_match(summary_b),
            agent_b.evaluate_match(summary_a),
        )

        result = {
            "agent_a": {
                "name": agent_a.display_name,
                "eval_of_b": eval_a,
            },
            "agent_b": {
                "name": agent_b.display_name,
                "eval_of_a": eval_b,
            },
            "mutual_score": (eval_a.get("score", 50) + eval_b.get("score", 50)) / 2,
        }
        self._emit("matching_result", result)
        return result

    # ─── 会话查询 ───

    def get_conversation(self, conversation_id: str) -> dict | None:
        conv = self.conversations.get(conversation_id)
        if not conv:
            return None
        return {
            "id": conv.id,
            "mode": conv.mode.value,
            "topic": conv.topic,
            "participants": conv.participants,
            "messages": [
                {
                    "speaker": m.speaker,
                    "content": m.content,
                    "memories_used": m.memories_used,
                    "role": m.role.value,
                }
                for m in conv.messages
            ],
        }
