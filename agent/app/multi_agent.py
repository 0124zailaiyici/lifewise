import logging
import operator
from collections import Counter
from typing import Annotated, Literal, TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .config import settings
from .planner import RECIPES

logger = logging.getLogger(__name__)

RECIPE_MAP = {recipe["name"]: recipe for recipe in RECIPES}
PROTEIN_HINTS = ("鸡蛋", "肉", "鱼", "虾", "豆腐", "牛奶", "牛肉", "鸡胸")


class Finding(BaseModel):
    severity: Literal["high", "medium", "low"] = Field(
        description="high=可能影响健康或明显超预算；medium=需要调整；low=可选优化"
    )
    message: str = Field(description="一句中文结论，指出具体哪天、什么问题")
    day: int | None = Field(default=None, description="涉及第几天，整体问题留空")


class ReviewFindings(BaseModel):
    findings: list[Finding] = Field(default_factory=list)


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


def _nutrition_rules(plan: dict) -> list[dict]:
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

    return findings


def _budget_rules(plan: dict) -> list[dict]:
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

    return findings


def _plan_digest(plan: dict) -> str:
    lines = []
    for day in plan.get("plan", []):
        dishes = "、".join(
            f"{dish.get('recipe', '')}（{dish.get('role', '')}，约 {dish.get('recipe_cost', '?')} 元）"
            for dish in day.get("dishes", [])
        )
        lines.append(f"第 {day.get('day')} 天：{dishes}")
    tail = (
        f"预算：{plan.get('budget')} 元；预计采购：{plan.get('estimated_shopping_cost')} 元；"
        f"是否超预算：{'是' if plan.get('over_budget') else '否'}"
    )
    shopping = plan.get("shopping_list") or []
    if shopping:
        tail += "\n采购清单：" + "、".join(
            f"{item.get('name')} {item.get('quantity')}{item.get('unit', '')}"
            for item in shopping[:15]
        )
    notes = plan.get("notes") or []
    if notes:
        tail += "\n计划器备注：\n- " + "\n- ".join(notes)
    return "\n".join(lines) + "\n" + tail


def _known_block(findings: list[dict]) -> str:
    if not findings:
        return "无"
    return "\n".join(f"- {item['message']}" for item in findings)


_LLM = None


def _get_llm():
    global _LLM
    if _LLM is None:
        _LLM = ChatOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            temperature=0,
            timeout=25,
            max_retries=1,
        ).with_structured_output(ReviewFindings, method="json_mode")
    return _LLM


async def _llm_findings(agent: str, system_prompt: str, plan: dict, known: list[dict]) -> list[dict]:
    human = (
        f"菜单如下：\n{_plan_digest(plan)}\n\n"
        f"规则检查已经发现：\n{_known_block(known)}\n\n"
        "不要重复上面已经列出的问题；只补充规则没覆盖的问题。没有新问题就返回空数组。"
    )
    try:
        result = await _get_llm().ainvoke(
            [("system", system_prompt), ("human", human)]
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("%s LLM review failed: %s", agent, exc)
        return []

    return [
        {
            "agent": agent,
            "severity": finding.severity,
            "message": finding.message,
            "day": finding.day,
            "source": "llm",
        }
        for finding in result.findings
    ]


NUTRITION_PROMPT = """你是周菜单的营养审查器。检查 7 天晚餐的结构：
每天是否有蛋白质主菜、蔬菜；是否连续多天重复同一道菜；某天菜量是否明显偏少；烹饪方式是否过于单一。
只根据给出的菜名和角色判断，不要编造热量、克数或营养成分。
菜单可能是 3 天、5 天或 7 天，天数少是正常的，不要因为不足 7 天报问题。
严重度：high=可能影响健康；medium=明显不均衡需要调整；low=可选优化。
同一类问题只报一条，按天合并（例如"第 1-7 天都没有蛋白质主菜"），不要每天报一遍；总共最多 3 条。
只输出 JSON，格式：{"findings": [{"severity": "high", "message": "第 1-7 天都没有蛋白质主菜", "day": null}]}。"""

BUDGET_PROMPT = """你是周菜单的预算审查器。检查总成本是否超预算、是否接近上限，
以及是否能用更便宜的同类食材替换而不影响结构。
只使用给出的成本数字，不要自己编价格。recipe_cost 是整道菜的成本，不是单个食材的单价，不要把它说成某种蔬菜或肉的价格。
严重度：high=已经超预算；medium=接近上限且还有明显省钱空间；low=可选优化。
同类问题合并成一条，总共最多 2 条。
只输出 JSON，格式：{"findings": [{"severity": "high", "message": "预计 75 元，超过预算 60 元", "day": null}]}。"""


async def nutrition_review(state: ReviewState) -> dict:
    plan = state.get("plan", {})
    findings = _nutrition_rules(plan)
    findings += await _llm_findings("nutrition", NUTRITION_PROMPT, plan, findings)
    return {"findings": findings}


async def budget_review(state: ReviewState) -> dict:
    plan = state.get("plan", {})
    findings = _budget_rules(plan)
    findings += await _llm_findings("budget", BUDGET_PROMPT, plan, findings)
    return {"findings": findings}


def _merge(findings: list[dict]) -> list[dict]:
    merged = []
    seen = set()
    for item in findings:
        key = (item.get("agent"), item.get("message"))
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged


def supervisor_review(state: ReviewState) -> dict:
    findings = _merge(state.get("findings", []))
    has_high = any(item.get("severity") == "high" for item in findings)
    has_medium = any(item.get("severity") == "medium" for item in findings)
    verdict = "needs_revision" if has_high or has_medium or len(findings) >= 3 else "pass"
    rule_count = sum(1 for item in findings if item.get("source") != "llm")
    llm_count = sum(1 for item in findings if item.get("source") == "llm")
    return {
        "verdict": verdict,
        "summary": (
            f"营养/预算两个审查器共发现 {len(findings)} 个问题"
            f"（规则 {rule_count} 条，LLM {llm_count} 条）"
        ),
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


async def review_plan(plan: dict) -> dict:
    result = await REVIEW_GRAPH.ainvoke({"plan": plan, "findings": []})
    findings = _merge(result.get("findings", []))
    return {
        "verdict": result.get("verdict", "pass"),
        "summary": result.get("summary", ""),
        "findings": findings,
        "single_planner_notes": plan.get("notes", []),
    }
