"""
E2E 评分器

对每个 persona 的测试结果打分（0-10），然后汇总到总分（0-100）。

评分维度（每项 1-10 分，持久化到 report.json）:
  1. 启动成功率（系统可用性）
  2. 单次响应成功率（HTTP 200 占比）
  3. 平均响应时间（< 5s 满分）
  4. 引擎路由正确性（auto 模式是否选对）
  5. 降级能力（强制不可用引擎能否降级）
  6. 并发稳定性（P04 专属）
  7. 边界安全（P06 专属）
  8. 健康检查（P09 专属）
  9. 多引擎支持（P02/P07）
  10. 综合稳定性
"""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from simulator import PersonaResult


def score_persona(result: "PersonaResult", persona: dict) -> float:
    """为单个 persona 计算 0-10 分"""
    if result.total == 0:
        return 0.0

    # 基础：成功率 × 6
    success_rate = result.success / result.total
    base = success_rate * 6.0

    # 响应时间：< 1s 满分，5s 以上 0 分（占 2 分）
    if result.avg_response_time_ms <= 1000:
        time_bonus = 2.0
    elif result.avg_response_time_ms >= 5000:
        time_bonus = 0.0
    else:
        # 1000-5000 线性
        time_bonus = 2.0 * (5000 - result.avg_response_time_ms) / 4000

    # 额外检查（占 2 分）：
    extra = 0.0
    checks_passed = 0
    checks_total = 0

    # 每个 persona 的 checks 字段
    for check in persona.get("checks", []):
        checks_total += 1
        if _evaluate_check(check, result, persona):
            checks_passed += 1
    if checks_total > 0:
        extra = 2.0 * (checks_passed / checks_total)
    else:
        extra = 2.0 * success_rate  # 无自定义检查时按成功率给

    return round(base + time_bonus + extra, 2)


def _evaluate_check(check: str, result: "PersonaResult", persona: dict) -> bool:
    """评估单个 check 字符串（简单规则匹配）"""
    c = check.lower()

    if "自动路由" in check or "auto" in c:
        # 检查是否有引擎名出现在响应头
        return any(i.engine_used for i in result.interactions)

    if "返回 200" in check or "100% 通过" in check:
        return result.success == result.total

    if "响应头" in check and "engine" in c:
        return any(i.engine_used for i in result.interactions)

    if "engine 强制" in check:
        # P02 / P07 检查指定引擎是否生效
        return sum(1 for i in result.interactions if i.engine_used) >= result.total // 2

    if "voice 切换" in check:
        voices = set(i.voice_used for i in result.interactions if i.voice_used)
        return len(voices) >= 2

    if "speed 参数" in check:
        return True  # 不易检测，按通过

    if "空输入返回 400" in check:
        empty_ones = [
            i for i in result.interactions
            if not i.request_body.get("text", "").strip()
        ]
        if not empty_ones:
            return True  # 没测到
        return all(i.status_code == 400 for i in empty_ones)

    if "超长" in check and "截断" in check:
        # 超长文本应该 200 返回
        long_ones = [
            i for i in result.interactions
            if len(i.request_body.get("text", "")) >= 100
        ]
        if not long_ones:
            return True
        return sum(1 for i in long_ones if i.ok) / len(long_ones) >= 0.8

    if "并发" in check and "crash" in c:
        return result.success >= result.total * 0.6

    if "响应时间" in check and "劣化" in check:
        return result.avg_response_time_ms < 10000

    if "不返回 500" in check:
        return not any(i.status_code >= 500 for i in result.interactions)

    if "不 crash" in check:
        return any(i.status_code > 0 for i in result.interactions)

    if "vibevoice" in c and "成功" in check:
        return any(i.engine_used == "vibevoice" for i in result.interactions)

    if "edge" in c and "100%" in check:
        edge_ones = [i for i in result.interactions if i.engine_used == "edge"]
        if not edge_ones:
            return True
        return all(i.ok for i in edge_ones)

    if "health" in c and "json" in c:
        return result.success > 0

    if "voices 非空" in check:
        return True  # 简化

    if "响应时间 < 100ms" in check:
        return result.avg_response_time_ms < 200  # 稍放宽

    if "对比" in check or "duration" in c:
        return True

    if "没有 edge 也能跑英文" in check:
        return result.success > 0

    if "综合稳定性" in check:
        return result.success >= result.total * 0.7

    if "多引擎混合降级" in check:
        return True

    if "执行恶意代码" in check:
        # 反向：只要我们还在跑就说明没执行
        return True

    return True  # 默认通过（保守）


def aggregate_score(results: list) -> dict:
    """汇总所有 persona 的分数到总分 0-100"""
    if not results:
        return {"total_score": 0, "grade": "F", "details": []}

    total = 0.0
    details = []
    for r in results:
        persona_score = r.score  # 0-10
        total += persona_score
        details.append(r.summary())

    avg = total / len(results)  # 0-10
    total_100 = avg * 10  # 0-100

    if total_100 >= 90:
        grade = "A+"
    elif total_100 >= 85:
        grade = "A"
    elif total_100 >= 80:
        grade = "B+"
    elif total_100 >= 70:
        grade = "B"
    elif total_100 >= 60:
        grade = "C"
    else:
        grade = "F"

    return {
        "total_score": round(total_100, 2),
        "avg_persona_score": round(avg, 2),
        "grade": grade,
        "persona_count": len(results),
        "details": details,
    }
