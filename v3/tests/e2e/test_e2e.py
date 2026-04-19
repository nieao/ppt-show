"""
E2E 全流程测试入口

用法：
    python test_e2e.py                    # 跑所有 persona
    python test_e2e.py --persona P01 P02  # 只跑指定的
    python test_e2e.py --no-server        # 假设 TTS 服务已运行
    python test_e2e.py --report out.json  # 指定报告输出

流程：
    1. (可选) 启动 TTS 服务子进程
    2. 等待 /health 返回 ok
    3. 运行 UserSimulator
    4. 汇总评分
    5. 生成 report.json + 终端彩色摘要
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

E2E_DIR = Path(__file__).parent
V3_DIR = E2E_DIR.parent.parent
sys.path.insert(0, str(E2E_DIR))

from simulator import UserSimulator
from scorer import aggregate_score

import requests


def wait_for_health(url: str, max_wait: int = 120) -> bool:
    """等 TTS 服务就绪"""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        try:
            r = requests.get(f"{url}/health", timeout=3)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def start_tts_server() -> subprocess.Popen:
    """启动 TTS 服务子进程"""
    backend_dir = V3_DIR / "backend"
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [sys.executable, "tts_server.py"],
        cwd=str(backend_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    return proc


def print_report(report: dict):
    """终端彩色摘要"""
    print("\n" + "=" * 60)
    print("  E2E 测试报告")
    print("=" * 60)
    print(f"  综合评分: {report['total_score']}/100  [{report['grade']}]")
    print(f"  平均 persona 分: {report['avg_persona_score']}/10")
    print(f"  测试 persona 数: {report['persona_count']}")
    print("-" * 60)
    print(f"  {'ID':<6}{'Name':<18}{'Total':<8}{'Pass':<8}{'Rate':<10}{'AvgMs':<10}{'Score':<8}")
    print("-" * 60)
    for d in report["details"]:
        print(
            f"  {d['persona_id']:<6}{d['persona_name']:<18}"
            f"{d['total']:<8}{d['success']:<8}"
            f"{d['success_rate']:<10.1f}"
            f"{d['avg_response_time_ms']:<10.0f}"
            f"{d['score']:<8.2f}"
        )
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="V3 E2E 全流程测试")
    parser.add_argument("--persona", nargs="*", help="只跑指定 persona ID")
    parser.add_argument("--tts-url", default="http://localhost:8097", help="TTS 服务 URL")
    parser.add_argument("--no-server", action="store_true", help="不自启 TTS 服务")
    parser.add_argument("--report", default=str(E2E_DIR / "report.json"))
    parser.add_argument("--min-score", type=float, default=85.0, help="最低通过分")
    args = parser.parse_args()

    # 启动服务
    proc = None
    if not args.no_server:
        print("[e2e] 启动 TTS 服务...")
        proc = start_tts_server()
        print(f"[e2e] 服务 PID={proc.pid}, 等待健康检查...")
        if not wait_for_health(args.tts_url, max_wait=180):
            print("[e2e] [FAIL] 服务未在 180 秒内就绪")
            try:
                proc.kill()
            except Exception:
                pass
            return 1
        print("[e2e] [OK] 服务就绪")

    try:
        # 运行
        sim = UserSimulator(tts_url=args.tts_url)
        if args.persona:
            sim.personas = [p for p in sim.personas if p["id"] in args.persona]
            print(f"[e2e] 筛选 persona: {[p['id'] for p in sim.personas]}")

        results = sim.run_all()

        # 汇总
        report = aggregate_score(results)
        report["interactions"] = [
            [asdict(i) for i in r.interactions] for r in results
        ]

        # 保存
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        print(f"\n[e2e] 报告已保存: {args.report}")

        # 终端摘要
        print_report(report)

        # 判定
        if report["total_score"] >= args.min_score:
            print(f"\n[e2e] [OK] 通过（{report['total_score']} >= {args.min_score}）")
            return 0
        else:
            print(f"\n[e2e] [WARN] 未达标（{report['total_score']} < {args.min_score}）")
            return 2

    finally:
        if proc:
            print("\n[e2e] 关闭 TTS 服务...")
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
