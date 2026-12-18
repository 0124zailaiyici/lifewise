"""Java 网关 SSE 压测：并发 5/10/20，记录首 token、P50/P95 和错误率。

每个并发用户单独注册登录，避免触发按 userId 的 20 次/分钟限流。
用法：python scripts/load_test.py
"""

import argparse
import json
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8080"
MESSAGE = "冰箱里有什么？"
PASSWORD = secrets.token_hex(8)
RUN_TAG = f"{int(time.time()) % 10000:04d}"
LEVELS = [5, 10, 20]
REPORT_PATH = Path(__file__).resolve().parents[1] / "data" / "load_test_report.json"


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((p / 100) * (len(ordered) - 1))))
    return round(ordered[index], 2)


def ensure_token(level: int, index: int) -> str:
    phone = f"139{level:02d}{RUN_TAG}{index:02d}"
    username = f"压测{level}-{index}-{RUN_TAG}"
    with httpx.Client(base_url=BASE, timeout=20, trust_env=False) as client:
        client.post(
            "/api/users/register",
            json={"username": username, "phone": phone, "password": PASSWORD},
        )
        response = client.post(
            "/api/users/login",
            json={"phone": phone, "password": PASSWORD},
        )
        result = response.json()
        token = (result.get("data") or {}).get("token")
        if result.get("code") != 200 or not token:
            raise RuntimeError(f"login failed: {result.get('message')}")
        return token


def one_request(token: str, barrier: threading.Barrier, message: str = MESSAGE) -> dict:
    started = time.time()
    first_token = None
    first_event = None
    events = []
    status = None
    error = None
    done = False
    barrier.wait(timeout=30)
    try:
        with httpx.Client(timeout=120, trust_env=False) as client:
            with client.stream(
                "POST",
                BASE + "/api/chat/stream",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "text/event-stream",
                },
                json={"message": message, "scene": "cooking"},
            ) as response:
                status = response.status_code
                if status != 200:
                    error = f"HTTP {status}"
                event = None
                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        if event and len(events) < 12:
                            events.append(event)
                        if first_event is None:
                            first_event = time.time() - started
                        if event == "token" and first_token is None:
                            first_token = time.time() - started
                        elif event == "error":
                            error = line[:200]
                        elif event == "done":
                            done = True
                            break
    except Exception as exc:  # noqa: BLE001
        error = str(exc)[:200]

    return {
        "status": status,
        "first_event": round(first_event, 3) if first_event is not None else None,
        "first_token": round(first_token, 3) if first_token is not None else None,
        "events": events,
        "total": round(time.time() - started, 3),
        "done": done,
        "error": error,
    }


def run_level(level: int, message: str = MESSAGE) -> dict:
    print(f"[level {level}] preparing users...", flush=True)
    tokens = [ensure_token(level, index) for index in range(level)]
    barrier = threading.Barrier(level)
    with ThreadPoolExecutor(max_workers=level) as pool:
        results = list(
            pool.map(lambda token: one_request(token, barrier, message), tokens)
        )

    ok = [item for item in results if item["done"] and not item["error"]]
    firsts = [item["first_token"] for item in ok if item["first_token"] is not None]
    first_events = [item["first_event"] for item in ok if item["first_event"] is not None]
    totals = [item["total"] for item in ok]
    errors = [item["error"] for item in results if item["error"]]

    summary = {
        "level": level,
        "success": len(ok),
        "total": len(results),
        "error_rate": round(1 - len(ok) / len(results), 3),
        "first_event_p50": percentile(first_events, 50),
        "first_event_p95": percentile(first_events, 95),
        "first_token_p50": percentile(firsts, 50),
        "first_token_p95": percentile(firsts, 95),
        "total_p50": percentile(totals, 50),
        "total_p95": percentile(totals, 95),
        "errors": errors[:5],
        "details": results,
    }
    print(
        f"[level {level}] ok={summary['success']}/{summary['total']} "
        f"first_p50={summary['first_token_p50']}s first_p95={summary['first_token_p95']}s "
        f"total_p50={summary['total_p50']}s total_p95={summary['total_p95']}s",
        flush=True,
    )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", default=",".join(str(item) for item in LEVELS))
    parser.add_argument("--message", default=MESSAGE)
    args = parser.parse_args()
    selected = [int(item) for item in args.levels.split(",") if item.strip()]

    started = time.time()
    levels = [run_level(level, args.message) for level in selected]
    report = {
        "message": args.message,
        "levels": levels,
        "elapsed_seconds": round(time.time() - started, 1),
    }
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nlevel  ok    error_rate  first_p50  first_p95  total_p50  total_p95")
    print("-" * 70)
    for item in levels:
        print(
            f"{item['level']:<6} {item['success']}/{item['total']:<4} "
            f"{item['error_rate']:<11} {str(item['first_token_p50']):<10} "
            f"{str(item['first_token_p95']):<10} {str(item['total_p50']):<10} "
            f"{str(item['total_p95'])}"
        )
    print(f"\nelapsed {report['elapsed_seconds']}s, report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
