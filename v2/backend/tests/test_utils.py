"""
services/utils.py 单元测试
"""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services.utils import parse_llm_json, SSEBroadcaster


class TestParseLlmJson:
    """LLM JSON 解析测试"""

    def test_extract_json_object(self):
        text = '好的，这是结果：{"quote": "金句", "prompt": "description"} 完毕'
        parsed, err = parse_llm_json(text)
        assert err is None
        assert parsed["quote"] == "金句"
        assert parsed["prompt"] == "description"

    def test_extract_json_array(self):
        text = '结果如下：["苹果", "香蕉", "橘子"] 完毕'
        parsed, err = parse_llm_json(text)
        assert err is None
        assert isinstance(parsed, list)
        assert "苹果" in parsed

    def test_no_json_returns_error(self):
        text = "这是一段没有JSON的纯文本"
        parsed, err = parse_llm_json(text)
        assert parsed is None
        assert "未找到" in err

    def test_invalid_json_returns_error(self):
        text = '结果：{invalid json} 完毕'
        parsed, err = parse_llm_json(text)
        # 如果只有无效 JSON，应该返回错误
        assert parsed is None

    def test_multiline_json(self):
        text = """结果如下：
{
  "nodes": [{"id": "n1", "label": "概念"}],
  "edges": [{"from": "n1", "to": "n2"}]
}"""
        parsed, err = parse_llm_json(text)
        assert err is None
        assert "nodes" in parsed
        assert "edges" in parsed

    def test_json_object_preferred_over_array(self):
        """同时有对象和数组时，优先提取对象"""
        text = '{"data": [1,2,3]}'
        parsed, err = parse_llm_json(text)
        assert err is None
        assert isinstance(parsed, dict)


class TestSSEBroadcaster:
    """SSE 广播器测试"""

    def test_subscribe_and_push(self):
        bc = SSEBroadcaster()
        q = bc.subscribe()
        bc.push("test_event", {"key": "value"})
        msg = q.get_nowait()
        assert msg["type"] == "test_event"
        assert msg["data"]["key"] == "value"
        assert "ts" in msg

    def test_multiple_subscribers(self):
        bc = SSEBroadcaster()
        q1 = bc.subscribe()
        q2 = bc.subscribe()
        bc.push("broadcast", {"msg": "hello"})
        assert q1.get_nowait()["type"] == "broadcast"
        assert q2.get_nowait()["type"] == "broadcast"

    def test_unsubscribe(self):
        bc = SSEBroadcaster()
        q = bc.subscribe()
        assert bc.subscriber_count == 1
        bc.unsubscribe(q)
        assert bc.subscriber_count == 0

    def test_full_queue_drops_message(self):
        bc = SSEBroadcaster(maxsize=1)
        q = bc.subscribe()
        bc.push("msg1")
        bc.push("msg2")  # 队列满，应该被丢弃
        assert q.qsize() == 1

    def test_push_without_data(self):
        bc = SSEBroadcaster()
        q = bc.subscribe()
        bc.push("heartbeat")
        msg = q.get_nowait()
        assert msg["type"] == "heartbeat"
        assert "data" not in msg
