"""Demo status, platform disclosures, and clearly labeled historical snapshots."""

from typing import Dict

from fastapi import APIRouter

from app.config import BLOCKCHAIN_LABEL, ISOLATION_LABEL, has_live_api_key
from app.data.snapshots import HISTORICAL_SNAPSHOTS, SNAPSHOT_NOTICE

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/status")
def get_demo_status() -> Dict:
    live = has_live_api_key()
    return {
        "app_name": "职境工坊 DevSandbox",
        "release": "verified-training-v2",
        "education_flow": ["真实企业工单", "个性化辅导", "独立验证", "交付验收"],
        "live_api_enabled": live,
        "engine_mode_label": "DeepSeek 实时多智能体引擎" if live else "离线演示降级模式（未配置 DEEPSEEK_API_KEY）",
        "isolation_label": ISOLATION_LABEL,
        "blockchain_label": BLOCKCHAIN_LABEL,
        "text_qa_limit_note": "防代写追问结合限时闭卷与粘贴监测抬高作弊门槛；纯文本远程核验仍受物理拍屏等外部因素限制，企业终审需结合主管 3 分钟抽查。",
    }


@router.get("/snapshots")
def get_historical_snapshots() -> Dict:
    return {
        "notice": SNAPSHOT_NOTICE,
        "snapshots": list(HISTORICAL_SNAPSHOTS.values()),
    }
