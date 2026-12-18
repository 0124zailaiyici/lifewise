import json
from pathlib import Path

import httpx
from langchain_core.tools import tool
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from .config import settings
from .multi_agent import review_plan
from .pantry import get_items
from .plan_store import get_plan, mark_saved, save_draft
from .planner import build_week_plan
from .rag import search_knowledge as rag_search

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_JAVA_CLIENT = httpx.Client(trust_env=False, timeout=5)


def _load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


RECIPES = _load("recipes.json")
PRICES = _load("prices.json")


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False)


class ShoppingItem(BaseModel):
    name: str = Field(description="食材名称，如 鸡蛋")
    quantity: float = Field(description="数量")
    unit: str = Field(default="", description="单位，如 个 / g / ml")


def build_tools(user_id: int, profile: dict | None = None):
    """每次请求按用户构建工具，user_id 由服务端注入，模型无法伪造。"""
    profile = profile or {}
    profile_restrictions = list(
        dict.fromkeys(
            [*(profile.get("allergies") or []), *(profile.get("dislikes") or [])]
        )
    )
    profile_equipment = list(profile.get("equipment") or [])
    profile_budget = profile.get("budget")

    @tool
    def get_pantry() -> str:
        """查看当前用户冰箱里的食材和数量。只读。不要向用户索要 user_id。"""
        items = [
            {
                "name": item.get("name"),
                "quantity": item.get("quantity"),
                "unit": item.get("unit"),
            }
            for item in get_items(user_id)
        ]
        return _json(
            {
                "items": items,
                "count": len(items),
                "note": "数量是用户最近一次记录，可能和实际有出入" if items else "冰箱还没有记录，先请用户补充食材",
            }
        )

    @tool
    def search_recipes(
        query: str = "",
        restrictions: list[str] | None = None,
        equipment: list[str] | None = None,
        max_time_min: int = 0,
    ) -> str:
        """按关键词、忌口、厨具和烹饪时间搜索菜谱。

        query: 菜名 / 食材 / 标签关键词；多个词用空格分隔，命中任意一个即可，命中越多排序越靠前。
        restrictions: 不能出现的食材，例如 ["花生"]。
        equipment: 用户现有厨具，例如 ["炒锅", "电饭煲"]；为空表示不限制。
        max_time_min: 最长烹饪时间（分钟），0 表示不限制。
        """
        # 长期偏好是硬约束：即使模型没传，也要合并进来
        restrictions = list(dict.fromkeys([*(restrictions or []), *profile_restrictions]))
        equipment = equipment or profile_equipment
        results = []
        near_misses = []

        for recipe in RECIPES:
            ingredient_names = [item["name"] for item in recipe["ingredients"]]
            tags = recipe.get("tags", [])

            if restrictions:
                blocked = any(
                    restriction in text
                    for restriction in restrictions
                    for text in ingredient_names + tags
                )
                if blocked:
                    continue

            violations = []
            missing_equipment = sorted(
                set(recipe.get("equipment", [])) - set(equipment)
            ) if equipment else []
            if missing_equipment:
                violations.append("需要" + "、".join(missing_equipment))
            if max_time_min and recipe["time_min"] > max_time_min:
                violations.append(
                    f"需要{recipe['time_min']}分钟，超过{max_time_min}分钟限制"
                )
            matched_keywords = 0
            if query:
                haystack = " ".join([recipe["name"], *ingredient_names, *tags])
                tokens = [
                    token
                    for token in query.replace("，", " ").replace(",", " ").split()
                    if token
                ]
                matched_keywords = sum(1 for token in tokens if token in haystack)
                if tokens and matched_keywords == 0:
                    violations.append("关键词不匹配")

            if violations:
                near_misses.append(
                    {
                        "name": recipe["name"],
                        "time_min": recipe["time_min"],
                        "equipment": recipe.get("equipment", []),
                        "violations": violations,
                    }
                )
                continue

            item = dict(recipe)
            item["matched_keywords"] = matched_keywords
            results.append((matched_keywords, item))

        # 命中关键词越多越靠前；同分按时间从短到长
        results.sort(key=lambda pair: (-pair[0], pair[1]["time_min"]))
        payload = {
            "count": len(results),
            "recipes": [item for _, item in results[:5]],
        }
        if not results:
            payload["near_misses"] = near_misses[:3]
            payload["note"] = (
                "没有完全匹配。不要反复放宽条件重试；"
                "直接把 near_misses 里最接近的菜和缺失条件告诉用户，让用户决定是否放宽。"
            )
        return _json(payload)

    @tool
    def search_knowledge(query: str, top_k: int = 5) -> str:
        """从《如何活得更好》生活知识库检索健康、就医、用药、安全、法律、租房、省钱等常识。

        query: 用户的问题或关键词，越具体越好。
        top_k: 返回条数，默认 5。
        返回：章节、小节、页码和原文片段。回答时必须标注来源。
        """
        try:
            results = rag_search(query, top_k=top_k)
        except Exception as exc:  # noqa: BLE001
            return _json(
                {
                    "error": str(exc),
                    "next_step": "知识库索引可能还没建，先运行 agent/scripts/build_index.py",
                }
            )
        return _json(
            {
                "count": len(results),
                "results": [
                    {
                        "chapter": item["chapter_title"],
                        "section": item["section_title"],
                        "page": item["page"],
                        "text": item["text"][:1200],
                    }
                    for item in results
                ],
            }
        )

    @tool
    def plan_week_menu(
        days: int = 7,
        servings: int = 2,
        dishes_per_day: int = 2,
        budget: float | None = None,
        max_time_min: int = 0,
        equipment: list[str] | None = None,
        restrictions: list[str] | None = None,
    ) -> str:
        """生成多天（最多 7 天）菜单，并自动算购物清单、成本和约束校验。

        用户要求"一周菜单 / 七天晚餐 / 未来几天吃什么"时必须用这个工具，
        不要自己逐天编菜。days 默认 7，servings 默认 2；
        dishes_per_day 默认 2，会尽量按"主食/蛋白 + 蔬菜"配对，预算不足时自动退回一天一道；
        budget 为空时用用户画像里的预算；equipment / restrictions 为空时自动合并画像。
        内部会校验过敏原、厨具、时间、预算，不通过时自动重排，最多 3 次尝试。
        """
        merged_restrictions = list(
            dict.fromkeys([*(restrictions or []), *profile_restrictions])
        )
        merged_equipment = equipment or profile_equipment
        effective_budget = budget if budget is not None else profile_budget
        result = build_week_plan(
            days=days,
            servings=servings,
            budget=effective_budget,
            max_time_min=max_time_min,
            equipment=merged_equipment,
            restrictions=merged_restrictions,
            pantry_items=get_items(user_id),
            dishes_per_day=dishes_per_day,
        )
        if "error" not in result:
            result["plan_id"] = save_draft(user_id, result)
        return _json(result)

    @tool
    async def review_week_plan(plan_id: str) -> str:
        """让营养和预算两个审查器并行检查一份周菜单，再由主管汇总。

        用户问"这份菜单均衡吗 / 合理吗 / 有没有问题"时用这个工具；
        plan_id 必须来自 plan_week_menu 的返回，不要自己编。
        """
        found = get_plan(plan_id, user_id)
        if not found:
            return _json(
                {
                    "error": "找不到这份菜单",
                    "next_step": "先用 plan_week_menu 生成一份菜单，再审查",
                }
            )
        plan, _ = found
        return _json(await review_plan(plan))

    @tool
    def save_week_plan(plan_id: str) -> str:
        """保存一份已经生成好的周菜单。调用后会暂停，等待用户确认；用户拒绝则不保存。

        plan_id 必须来自 plan_week_menu 的返回结果，不要自己编。
        """
        found = get_plan(plan_id, user_id)
        if not found:
            return _json(
                {
                    "error": "找不到这份菜单",
                    "next_step": "先用 plan_week_menu 生成一份菜单，再保存",
                }
            )
        plan, saved = found
        if saved:
            return _json(
                {"saved": True, "plan_id": plan_id, "note": "这份计划之前已经保存过"}
            )

        decision = interrupt(
            {
                "type": "save_week_plan",
                "plan_id": plan_id,
                "summary": {
                    "days": plan.get("days"),
                    "dishes_per_day": plan.get("dishes_per_day"),
                    "estimated_shopping_cost": plan.get("estimated_shopping_cost"),
                    "budget": plan.get("budget"),
                    "first_day": (plan.get("plan") or [{}])[0],
                },
            }
        )

        if isinstance(decision, dict):
            approved = bool(decision.get("approved"))
        elif isinstance(decision, str):
            approved = decision.strip().lower() in {
                "approve", "approved", "yes", "确认", "同意", "保存",
            }
        else:
            approved = bool(decision)

        if not approved:
            return _json(
                {"saved": False, "plan_id": plan_id, "reason": "用户拒绝保存"}
            )

        try:
            response = _JAVA_CLIENT.post(
                settings.java_internal_base_url.rstrip("/") + "/internal/meal-plans",
                headers={"X-Internal-Token": settings.internal_token},
                json={"plan_id": plan_id, "user_id": user_id, "plan": plan},
            )
            if response.status_code != 200:
                return _json(
                    {
                        "error": f"保存失败 HTTP {response.status_code}",
                        "next_step": "稍后重试，或检查后端服务",
                    }
                )
            payload = response.json()
            if payload.get("code") != 200:
                return _json(
                    {"error": payload.get("message", "保存失败"), "next_step": "稍后重试"}
                )
        except Exception as exc:  # noqa: BLE001
            return _json(
                {
                    "error": str(exc),
                    "next_step": "检查后端服务是否在线，然后再试",
                }
            )

        mark_saved(plan_id)
        return _json(
            {"saved": True, "plan_id": plan_id, "note": "已保存到计划表"}
        )

    @tool
    def build_shopping_list(recipe_names: list[str], servings: int = 2) -> str:
        """根据菜名和人数，对比当前冰箱库存，生成需要购买的食材清单。"""
        by_name = {recipe["name"]: recipe for recipe in RECIPES}
        unknown = [name for name in recipe_names if name not in by_name]
        if unknown:
            return _json(
                {
                    "error": f"找不到菜谱：{'、'.join(unknown)}",
                    "next_step": "先用 search_recipes 查到确切菜名，再生成清单",
                    "available_names": list(by_name),
                }
            )

        required: dict[tuple[str, str], float] = {}
        for name in recipe_names:
            recipe = by_name[name]
            scale = servings / max(recipe.get("servings", 2), 1)
            for item in recipe["ingredients"]:
                key = (item["name"], item["unit"])
                required[key] = required.get(key, 0) + item["quantity"] * scale

        pantry = {
            (item["name"], item["unit"]): item["quantity"]
            for item in get_items(user_id)
        }

        shopping = []
        enough = []
        for (name, unit), needed in required.items():
            have = pantry.get((name, unit), 0)
            if needed - have > 1e-6:
                shopping.append(
                    {"name": name, "quantity": round(needed - have, 2), "unit": unit}
                )
            else:
                enough.append(
                    {"name": name, "need": round(needed, 2), "have": have, "unit": unit}
                )

        return _json(
            {
                "recipes": recipe_names,
                "servings": servings,
                "shopping_list": shopping,
                "already_enough": enough,
            }
        )

    @tool
    def estimate_cost(items: list[ShoppingItem]) -> str:
        """根据购物清单估算总价。使用内置参考价，不是实时价格，不要当成商家报价。"""
        total = 0.0
        rows = []
        unknown = []

        for item in items:
            info = PRICES.get(item.name)
            if not info:
                unknown.append(item.name)
                rows.append(
                    {
                        "name": item.name,
                        "quantity": item.quantity,
                        "unit": item.unit,
                        "line_total": None,
                    }
                )
                continue

            line_total = item.quantity * info["price"]
            total += line_total
            rows.append(
                {
                    "name": item.name,
                    "quantity": item.quantity,
                    "unit": item.unit or info["unit"],
                    "unit_price": info["price"],
                    "line_total": round(line_total, 2),
                }
            )

        payload = {
            "currency": "CNY",
            "total": round(total, 2),
            "items": rows,
            "unknown": unknown,
            "note": "参考价，不是实时价格；未知食材没有计入总价",
        }
        if profile_budget:
            payload["budget"] = profile_budget
            payload["over_budget"] = total > profile_budget
            if total > profile_budget:
                payload["note"] += f"；已超过预算 {profile_budget} 元"
        return _json(payload)

    return [
        get_pantry,
        search_recipes,
        search_knowledge,
        plan_week_menu,
        review_week_plan,
        save_week_plan,
        build_shopping_list,
        estimate_cost,
    ]
