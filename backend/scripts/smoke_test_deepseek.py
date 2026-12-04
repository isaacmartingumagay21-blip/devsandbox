"""Smoke test for DeepSeek API capabilities:
1. deepseek-chat with response_format={'type': 'json_object'}
2. deepseek-reasoner parsing reasoning_content + content
3. Prefix caching verification across 2 consecutive calls with an identical static prefix
"""

import json
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

# Load .env from project root (devsandbox/.env)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", encoding="utf-8")


def main() -> None:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
    if not api_key:
        print("[SKIP] DEEPSEEK_API_KEY is not set in .env. Please fill it in to run live API smoke test.")
        return

    client = OpenAI(api_key=api_key, base_url=base_url)

    # Static prefix >= 64+ tokens to ensure DeepSeek disk cache block alignment
    static_prefix = (
        "你是企业级代码规范与安全评审系统，必须严格遵循以下企业研发红线规范并以 json 格式输出结果：\n"
        "1. [CWE-362] 禁止在存在并发写入的场景中使用先查询后更新的非原子操作，必须使用数据库行级锁、条件原子更新或事务锁。\n"
        "2. [CWE-89] 严禁使用字符串拼接构造 SQL 查询，必须全部使用参数化占位符查询。\n"
        "3. [CWE-532] 严禁在日志中明文输出手机号、身份证号、密钥等个人敏感信息。\n"
        "4. [CWE-798] 严禁在代码中硬编码 API Key、数据库密码或密钥字符串。\n"
        "5. [ENG-01] 关键业务必须包含异常处理与事务回滚兜底，禁止吞掉异常。\n"
        "6. [ENG-02] 对外接口必须实现限流保护与边界参数校验。\n"
        "7. [ENG-03] AI 或规则引擎输出必须严格基于既定业务规则，严禁幻觉编造例外条款。\n"
        "请只输出合法的 json 对象，示例：{\"status\": \"ok\", \"rule_count\": 7}。"
    )

    print("=== 1. Testing deepseek-chat (JSON Mode) + Prefix Caching (Call 1) ===")
    resp1 = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": static_prefix},
            {"role": "user", "content": "请检查这段代码问题并返回json: sql = f'SELECT * FROM users WHERE name={u}'"},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    print("Response 1 content:", resp1.choices[0].message.content)
    parsed1 = json.loads(resp1.choices[0].message.content)
    print("Parsed JSON keys:", list(parsed1.keys()))
    u1 = resp1.usage
    print(
        f"Usage 1 -> prompt_tokens={u1.prompt_tokens}, "
        f"prompt_cache_hit_tokens={getattr(u1, 'prompt_cache_hit_tokens', 0)}, "
        f"prompt_cache_miss_tokens={getattr(u1, 'prompt_cache_miss_tokens', 0)}, "
        f"completion_tokens={u1.completion_tokens}"
    )

    print("\n=== 2. Testing Prefix Caching (Call 2 with identical static prefix) ===")
    resp2 = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": static_prefix},
            {"role": "user", "content": "请检查这段代码问题并返回json: print('phone:', user_phone)"},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    print("Response 2 content:", resp2.choices[0].message.content)
    u2 = resp2.usage
    print(
        f"Usage 2 -> prompt_tokens={u2.prompt_tokens}, "
        f"prompt_cache_hit_tokens={getattr(u2, 'prompt_cache_hit_tokens', 0)}, "
        f"prompt_cache_miss_tokens={getattr(u2, 'prompt_cache_miss_tokens', 0)}, "
        f"completion_tokens={u2.completion_tokens}"
    )

    print("\n=== 3. Testing deepseek-reasoner (reasoning_content + content) ===")
    resp3 = client.chat.completions.create(
        model="deepseek-reasoner",
        messages=[
            {"role": "system", "content": static_prefix},
            {
                "role": "user",
                "content": (
                    "实习生在第12行写了一个 `UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0`。"
                    "请生成2个考察其底层理解的靶向追问，输出json格式：{\"questions\": [\"...\", \"...\"]}"
                ),
            },
        ],
        max_tokens=4096,
    )
    msg3 = resp3.choices[0].message
    reasoning = getattr(msg3, "reasoning_content", None) or ""
    print(f"Reasoning length: {len(reasoning)} chars")
    print("Reasoner content:", msg3.content)
    u3 = resp3.usage
    print(
        f"Usage 3 -> prompt_tokens={u3.prompt_tokens}, "
        f"prompt_cache_hit_tokens={getattr(u3, 'prompt_cache_hit_tokens', 0)}, "
        f"completion_tokens={u3.completion_tokens}"
    )
    print("\n[SUCCESS] DeepSeek API smoke test passed!")


if __name__ == "__main__":
    main()
