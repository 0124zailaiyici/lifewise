import json

from mcp.server.mcpserver import MCPServer

from app.pantry import get_items
from app.planner import build_week_plan
from app.rag import search_knowledge as rag_search
from app.tools import build_tools

server = MCPServer(
    "LifeWise Agent",
    instructions="生活助手能力：查冰箱、搜菜谱、检索生活知识库、生成周菜单。",
)

_tools = {item.name: item for item in build_tools(0)}


@server.tool(description="查看指定用户冰箱里的食材和数量")
def get_pantry(user_id: int) -> str:
    items = [
        {
            "name": item.get("name"),
            "quantity": item.get("quantity"),
            "unit": item.get("unit"),
        }
        for item in get_items(user_id)
    ]
    return json.dumps({"items": items, "count": len(items)}, ensure_ascii=False)


@server.tool(description="搜索菜谱。多个关键词用空格分隔，命中越多越靠前")
def search_recipes(
    query: str = "",
    restrictions: list[str] | None = None,
    equipment: list[str] | None = None,
    max_time_min: int = 0,
) -> str:
    return _tools["search_recipes"].invoke(
        {
            "query": query,
            "restrictions": restrictions or [],
            "equipment": equipment or [],
            "max_time_min": max_time_min,
        }
    )


@server.tool(description="检索《如何活得更好》生活知识库，回答带章节和页码")
def search_knowledge(query: str, top_k: int = 5) -> str:
    results = rag_search(query, top_k=top_k)
    return json.dumps(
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
        },
        ensure_ascii=False,
    )


@server.tool(description="生成多天菜单，自动算购物清单、成本并校验预算/过敏/厨具")
def plan_week_menu(
    user_id: int,
    days: int = 7,
    servings: int = 2,
    dishes_per_day: int = 2,
    budget: float | None = None,
    max_time_min: int = 0,
    equipment: list[str] | None = None,
    restrictions: list[str] | None = None,
) -> str:
    result = build_week_plan(
        days=days,
        servings=servings,
        budget=budget,
        max_time_min=max_time_min,
        equipment=equipment or [],
        restrictions=restrictions or [],
        pantry_items=get_items(user_id),
        dishes_per_day=dishes_per_day,
    )
    return json.dumps(result, ensure_ascii=False)


if __name__ == "__main__":
    server.run()
