import operator
from collections import Counter
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .planner import RECIPES

RECIPE_MAP = {recipe["name"]: recipe for recipe in RECIPES}
PROTEIN_HINTS = ("鸡蛋", "肉", "鱼", "虾", "豆腐", "牛奶", "牛肉", "鸡胸")


class ReviewState(TypedDict, total=False):
    plan: dict
    findings: Annotated[list[dict], operator.add]
    verdict: str
    summary: str


def _dish_names(day: dict) -> list[str]:
    return [dish.get("recipe", "") for dish in day.get("dishes", [])]


def _has_protein(day: dict) -> bool:
    for dish in day.get("dishes", []):
        if dish.get("role") == "main":
            return True
        recipe = RECIPE_MAP.get(dish.get("recipe", ""), {})
        for item in recipe.get("ingredients", []):
            if any(hint in item.get("name", "") for hint in PROTEIN_HINTS):
                return True
    return False


def nutrition_review(state: ReviewState) -> dict:
    plan = state.get("plan", {})
    days = plan.get("plan", [])
    findings = []

    one_dish_days = [day["day"] for day in days if len(day.get("dishes", [])) <= 1]
    if one_dish_days:
        findings.append(
            {
                "agent": "nutrition",
                "severity": "medium",
                "message": f"第 {one_dish_days} 天只有一道菜，晚餐可能偏少",
            }
        )

    protein_free_days = [day["day"] for day in days if not _has_protein(day)]
    if protein_free_days:
        findings.append(
            {
                "agent": "nutrition",
                "severity": "medium",
                "message": f"第 {protein_free_days} 天没有明确的蛋白质来源",
            }
        )

    protein_days = sum(1 for day in days if _has_protein(day))
    if days and protein_days < max(2, len(days) // 2):
        findings.append(
            {
                "agent": "nutrition",
                "severity": "medium",
                "message": f"只有 {protein_days}/{len(days)} 天有明确的蛋白质主菜",
            }
        )

    names = [name for day in days for name in _dish_names(day) if name]
    repeated = [name for name, count in Counter(names).items() if count >= 3]
    if repeated:
        findings.append(
            {
                "agent": "nutrition",
                "severity": "low",
                "message": "重复三次以上的菜：" + "、".join(repeated),
            }
        )

    return {"findings": findings}


def budget_review(state: ReviewState) -> dict:
    plan = state.get("plan", {})
    findings = []
    budget = plan.get("budget")
    cost = plan.get("estimated_shopping_cost")

    if plan.get("over_budget"):
        findings.append(
            {
                "agent": "budget",
                "severity": "high",
                "message": f"预计采购 {cost} 元，超过预算 {budget} 元",
            }
        )
    elif budget is not None and cost is not None and cost > budget * 0.9:
        findings.append(
            {
                "agent": "budget",
                "severity": "low",
                "message": f"预计采购 {cost} 元，已用掉预算的 90% 以上",
            }
        )

    return {"findings": findings}


def supervisor_review(state: ReviewState) -> dict:
    findings = state.get("findings", [])
    has_high = any(item.get("severity") == "high" for item in findings)
    has_medium = any(item.get("severity") == "medium" for item in findings)
    verdict = "needs_revision" if has_high or has_medium or len(findings) >= 3 else "pass"
    return {
        "verdict": verdict,
        "summary": f"营养/预算两个审查器共发现 {len(findings)} 个问题",
    }


def _build_graph():
    graph = StateGraph(ReviewState)
    graph.add_node("nutrition", nutrition_review)
    graph.add_node("budget", budget_review)
    graph.add_node("supervisor", supervisor_review)
    graph.add_edge(START, "nutrition")
    graph.add_edge(START, "budget")
    graph.add_edge("nutrition", "supervisor")
    graph.add_edge("budget", "supervisor")
    graph.add_edge("supervisor", END)
    return graph.compile()


REVIEW_GRAPH = _build_graph()


def review_plan(plan: dict) -> dict:
    result = REVIEW_GRAPH.invoke({"plan": plan, "findings": []})
    return {
        "verdict": result.get("verdict", "pass"),
        "summary": result.get("summary", ""),
        "findings": result.get("findings", []),
        "single_planner_notes": plan.get("notes", []),
    }
