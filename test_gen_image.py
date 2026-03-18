# 测试金句提取 + ComfyUI 生图流水线
import json
import time
import urllib.request

LLM_URL = "http://localhost:8098"

# OpenClaw 测试内容
TEST_TITLE = "OpenClaw 个人AI代理"
TEST_TRANSCRIPT = """OpenClaw是一个开源的个人AI代理平台，让每个人都能拥有自己的AI助手。
它的核心理念是本地优先，数据完全在你自己的设备上，不会泄露到云端。
你可以通过SOUL.md来定义代理的人格，就像给AI写一份性格说明书。
最有意思的是它的记忆系统，代理能记住你之前说过的话，越用越懂你。
安全方面做了很多设计，比如能力沙箱、授权边界，防止AI越权操作。
多渠道集成也很方便，Telegram、微信、Web都能接入，一个代理多个入口。"""

TEST_CONTENT = """OpenClaw 的架构体现了"AI民主化"的理念——不是每个人都需要一个通用大模型，
而是每个人都需要一个懂自己的专属代理。SOUL.md 机制让非技术用户也能通过自然语言定义AI人格，
这比传统的系统提示词更直观、更持久。记忆系统采用 sqlite-vec 向量数据库，
实现了低成本的语义检索，让代理能在对话中自然回忆起历史上下文。"""

print("=" * 50)
print("  测试金句提取 + ComfyUI 生图")
print("=" * 50)

# 第1步：提取金句
print("\n[1/3] 提取金句 + 生成图片描述...")
data = json.dumps({
    "transcript": TEST_TRANSCRIPT,
    "content": TEST_CONTENT,
    "title": TEST_TITLE,
}).encode("utf-8")

req = urllib.request.Request(
    f"{LLM_URL}/golden_quote",
    data=data,
    headers={"Content-Type": "application/json; charset=utf-8"}
)
resp = urllib.request.urlopen(req, timeout=60)
result = json.loads(resp.read().decode("utf-8"))
print(f"  金句: {result.get('quote', 'N/A')}")
print(f"  图片描述: {result.get('prompt', 'N/A')}")

if "error" in result:
    print(f"  错误: {result['error']}")
    exit(1)

image_prompt = result.get("prompt", "")
if not image_prompt:
    print("  没有生成图片描述，退出")
    exit(1)

# 第2步：调用 ComfyUI 生图
print(f"\n[2/3] 调用 ComfyUI Flux2-Klein 生图...")
data = json.dumps({"prompt": image_prompt}).encode("utf-8")
req = urllib.request.Request(
    f"{LLM_URL}/gen_image",
    data=data,
    headers={"Content-Type": "application/json"}
)
resp = urllib.request.urlopen(req, timeout=10)
result = json.loads(resp.read().decode("utf-8"))

if "error" in result:
    print(f"  错误: {result['error']}")
    exit(1)

prompt_id = result.get("prompt_id")
print(f"  队列成功, prompt_id: {prompt_id}")

# 第3步：轮询等待完成
print(f"\n[3/3] 等待生图完成...")
for i in range(120):
    time.sleep(1)
    try:
        req = urllib.request.Request(f"{LLM_URL}/gen_image_status/{prompt_id}")
        resp = urllib.request.urlopen(req, timeout=5)
        status = json.loads(resp.read().decode("utf-8"))

        if status["status"] == "done":
            image_url = f"{LLM_URL}{status['image_url']}"
            print(f"  完成! 耗时 {i+1}s")
            print(f"  图片地址: {image_url}")
            # 下载保存
            req = urllib.request.Request(image_url)
            resp = urllib.request.urlopen(req, timeout=10)
            img_data = resp.read()
            out_path = "test_meme_output.png"
            with open(out_path, "wb") as f:
                f.write(img_data)
            print(f"  已保存: {out_path} ({len(img_data)//1024}KB)")
            break
        elif status["status"] == "error":
            print(f"  生成失败: {status.get('detail', '')}")
            break
        else:
            print(f"  生成中... {i+1}s", end="\r")
    except Exception as e:
        print(f"  轮询异常: {e}")

print("\n" + "=" * 50)
print("  测试完成")
print("=" * 50)
