"""Application configuration, DeepSeek pricing table, and environment loader."""

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"

load_dotenv(PROJECT_ROOT / ".env", encoding="utf-8")

# Tests set DEVSANDBOX_DB_PATH to an isolated temp file so they never pollute the demo database
DB_PATH = Path(os.getenv("DEVSANDBOX_DB_PATH") or (DATA_DIR / "devsandbox.db"))

DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
PEOPLE_TOKEN_BASE_URL: str = os.getenv("PEOPLE_TOKEN_BASE_URL", "").strip()

DEFAULT_BUDGET_CNY: float = float(os.getenv("DEFAULT_BUDGET_CNY", "1.0"))
SANDBOX_TIMEOUT_SEC: float = 5.0

# DeepSeek official RMB pricing per 1M tokens (CNY)
# Reference: deepseek-chat (cache hit 0.2 RMB/1M, miss 2 RMB/1M, output 3 RMB/1M)
# deepseek-reasoner (cache hit 0.2 RMB/1M, miss 2 RMB/1M, output 3 RMB/1M)
# Keep explicit per-model dictionary for transparent accounting.
MODEL_PRICING_CNY_PER_1M = {
    "deepseek-chat": {
        "input_cache_hit": 0.20,
        "input_cache_miss": 2.00,
        "output": 3.00,
    },
    "deepseek-reasoner": {
        "input_cache_hit": 0.20,
        "input_cache_miss": 2.00,
        "output": 3.00,
    },
}

ISOLATION_LABEL = (
    "AST 静态预检 + 受限进程隔离 + 5 秒超时熔断 + 临时克隆库"
    "（原型级轻量隔离；生产规划基于 Docker / gVisor）"
)
BLOCKCHAIN_LABEL = "本地 SHA-256 存证指纹 · 预留“人民链”开放存证接入接口"


def get_api_key() -> str:
    """Re-read env in case .env was updated at runtime."""
    load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8")
    return os.getenv("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY).strip()


def has_live_api_key() -> bool:
    key = get_api_key()
    return bool(key) and not key.startswith("sk-your-")


def calculate_token_cost_cny(
    model: str,
    cache_hit_tokens: int,
    cache_miss_tokens: int,
    completion_tokens: int,
) -> float:
    pricing = MODEL_PRICING_CNY_PER_1M.get(model, MODEL_PRICING_CNY_PER_1M["deepseek-chat"])
    cost = (
        (cache_hit_tokens / 1_000_000.0) * pricing["input_cache_hit"]
        + (cache_miss_tokens / 1_000_000.0) * pricing["input_cache_miss"]
        + (completion_tokens / 1_000_000.0) * pricing["output"]
    )
    return round(cost, 6)
