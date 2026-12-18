import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PROFILE_PATH = DATA_DIR / "profiles.json"
RUNTIME_PATH = DATA_DIR / "profiles.runtime.json"

DEFAULT_PROFILE = {
    "allergies": [],
    "dislikes": [],
    "budget": None,
    "equipment": [],
    "family_size": 2,
    "city": "",
}


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _read_all() -> dict:
    # 种子画像随仓库分发，运行时抽取的画像单独落盘，避免污染种子文件
    return {**_read_json(PROFILE_PATH), **_read_json(RUNTIME_PATH)}


def load_profile(user_id: int) -> dict:
    raw = _read_all().get(str(user_id), {})
    profile = {**DEFAULT_PROFILE, **raw}
    profile["allergies"] = list(dict.fromkeys(profile.get("allergies") or []))
    profile["dislikes"] = list(dict.fromkeys(profile.get("dislikes") or []))
    profile["equipment"] = list(dict.fromkeys(profile.get("equipment") or []))
    return profile


def save_profile(user_id: int, profile: dict) -> None:
    data = _read_json(RUNTIME_PATH)
    data[str(user_id)] = profile
    temp = RUNTIME_PATH.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp.replace(RUNTIME_PATH)


def _split_items(text: str) -> list[str]:
    return [
        item.strip()
        for item in re.split(r"[、,，和/]", text)
        if item.strip()
    ]


def extract_profile(user_id: int, message: str) -> dict:
    """从用户原话里抽取稳定偏好。宁可少抽，也不要误抽。"""
    profile = load_profile(user_id)
    changed = False

    for match in re.finditer(r"我对([^，。,.!！?？\s]{1,8})过敏", message):
        item = match.group(1)
        if item not in profile["allergies"]:
            profile["allergies"].append(item)
            changed = True

    for pattern in (r"不吃([^，。,.!！?？\s]{1,8})", r"不要([^，。,.!！?？\s]{1,8})"):
        for match in re.finditer(pattern, message):
            item = match.group(1)
            if item not in profile["dislikes"]:
                profile["dislikes"].append(item)
                changed = True

    match = re.search(r"(?:我只有|家里只有|只有)([^，。,.!！?？]{1,30})", message)
    if match:
        items = _split_items(match.group(1))
        if items and items != profile["equipment"]:
            profile["equipment"] = items
            changed = True

    match = re.search(r"预算(?:是|为)?\s*(\d{1,5})", message)
    if match:
        budget = int(match.group(1))
        if profile["budget"] != budget:
            profile["budget"] = budget
            changed = True

    if changed:
        save_profile(user_id, profile)
    return profile


def profile_prompt(profile: dict) -> str:
    parts = []
    if profile.get("allergies"):
        parts.append("过敏（必须排除）：" + "、".join(profile["allergies"]))
    if profile.get("dislikes"):
        parts.append("不吃：" + "、".join(profile["dislikes"]))
    if profile.get("equipment"):
        parts.append("现有厨具：" + "、".join(profile["equipment"]))
    if profile.get("budget"):
        parts.append(f"预算：{profile['budget']} 元")
    if profile.get("family_size"):
        parts.append(f"家庭人数：{profile['family_size']}")
    return "；".join(parts) if parts else "暂无"
