import json
from pathlib import Path

import httpx

from .config import settings

PANTRY_PATH = Path(__file__).resolve().parents[1] / "data" / "pantry.json"

# localhost 不走系统代理，复用连接；否则会被 HTTP_PROXY 拖到 3 秒以上
_CLIENT = httpx.Client(trust_env=False, timeout=1.5)


def _local_items(user_id: int) -> list[dict]:
    if not PANTRY_PATH.exists():
        return []
    data = json.loads(PANTRY_PATH.read_text(encoding="utf-8"))
    return data.get(str(user_id), [])


def get_items(user_id: int) -> list[dict]:
    """优先读 Java 的 pantry_item 表；Java 不在时退回本地 JSON，方便单独调试。"""
    try:
        url = (
            settings.java_internal_base_url.rstrip("/")
            + f"/internal/pantry/{user_id}"
        )
        response = _CLIENT.get(
            url,
            headers={"X-Internal-Token": settings.internal_token},
        )
        if response.status_code == 200:
            payload = response.json()
            if payload.get("code") == 200 and isinstance(payload.get("data"), list):
                return payload["data"]
    except Exception:
        pass
    return _local_items(user_id)
