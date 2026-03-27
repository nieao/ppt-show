"""
契约层 — 零依赖类型定义
灵感来源: agent-auto-pipeline-auto/packages/contracts
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum
import time
import uuid


# ─── 人格五因素 ───
@dataclass
class BigFive:
    """Big Five 人格模型分数 (0.0 ~ 1.0)"""
    openness: float = 0.5        # 开放性
    conscientiousness: float = 0.5  # 尽责性
    extraversion: float = 0.5    # 外向性
    agreeableness: float = 0.5   # 宜人性
    neuroticism: float = 0.5     # 神经质


# ─── 记忆条目 ───
class MemoryType(str, Enum):
    IDENTITY = "identity"      # 身份信息（姓名、职业、背景）
    PERSONALITY = "personality" # 性格特征、沟通风格
    KNOWLEDGE = "knowledge"    # 认知、观点、价值观
    EPISODE = "episode"        # 经历、事件
    SOCIAL = "social"          # 社交关系、对他人的记忆
    PREFERENCE = "preference"  # 偏好、习惯


@dataclass
class Memory:
    """单条记忆"""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    type: MemoryType = MemoryType.KNOWLEDGE
    content: str = ""
    importance: float = 0.5    # 0.0 ~ 1.0
    timestamp: float = field(default_factory=time.time)
    source: str = ""           # 记忆来源（数据集/对话/用户输入）
    embedding: Optional[list[float]] = None


# ─── 人设档案 ───
@dataclass
class PersonaProfile:
    """Agent人设档案"""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str = ""
    age: int = 0
    gender: str = ""
    occupation: str = ""
    background: str = ""       # 一段话描述背景
    big_five: BigFive = field(default_factory=BigFive)
    communication_style: str = ""  # 沟通风格描述
    values: list[str] = field(default_factory=list)  # 核心价值观
    interests: list[str] = field(default_factory=list)


# ─── 对话消息 ───
class MessageRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    AGENT = "agent"
    NARRATOR = "narrator"      # 旁白/场景描述


@dataclass
class Message:
    """单条对话消息"""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    role: MessageRole = MessageRole.AGENT
    speaker: str = ""          # Agent名字或"human"
    content: str = ""
    timestamp: float = field(default_factory=time.time)
    memories_used: list[str] = field(default_factory=list)  # 命中的记忆ID


# ─── 对话会话 ───
class ConversationMode(str, Enum):
    AGENT_TO_AGENT = "agent_to_agent"
    HUMAN_TO_AGENT = "human_to_agent"
    GROUP_CHAT = "group_chat"


@dataclass
class Conversation:
    """一场对话"""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    mode: ConversationMode = ConversationMode.AGENT_TO_AGENT
    topic: str = ""
    participants: list[str] = field(default_factory=list)  # Agent ID列表
    messages: list[Message] = field(default_factory=list)
    max_turns: int = 10
    created_at: float = field(default_factory=time.time)


# ─── 实验场景 ───
class ScenarioType(str, Enum):
    SAME_QUESTION = "same_question"        # 同题异答
    FREE_DIALOGUE = "free_dialogue"        # 自由对话
    MEMORY_INCREMENT = "memory_increment"  # 记忆增量
    TURING_TEST = "turing_test"            # 图灵测试
    SOCIAL_MATCHING = "social_matching"    # 代理社交匹配


@dataclass
class Scenario:
    """实验场景"""
    type: ScenarioType = ScenarioType.FREE_DIALOGUE
    title: str = ""
    description: str = ""
    prompt: str = ""           # 场景引导语/问题
    agent_ids: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)  # 场景特定配置


# ─── Agent结果 ───
@dataclass
class AgentResult:
    """Agent单次执行结果（对齐框架的AgentResult）"""
    status: str = "success"    # success / failed / skipped
    summary: str = ""
    duration_ms: int = 0
    data: dict = field(default_factory=dict)
