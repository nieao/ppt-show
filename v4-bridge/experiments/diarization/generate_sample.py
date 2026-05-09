"""
生成 60 秒静音 wav 让 mock pipeline 跑得起来
用纯 stdlib，零依赖
"""
import sys
import wave
from pathlib import Path

# Windows 默认 GBK 输出，强制 UTF-8 防中文乱码
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample.wav")
    duration = 60  # 秒
    sample_rate = 16000

    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * (sample_rate * duration))

    print(f"[✓] 生成 {duration}s 静音 wav: {out}")
    print(f"    跑 mock: python diarize_mock.py {out}")


if __name__ == "__main__":
    main()
