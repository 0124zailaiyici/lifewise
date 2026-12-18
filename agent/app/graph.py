from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .config import settings
from .profile import profile_prompt
from .tools import build_tools


SYSTEM_PROMPT = """你是 LifeWise 生活助手，服务对象是缺乏生活经验的新手。

你可以调用这些工具：查冰箱、搜菜谱、生成购物清单、估算成本。

工具使用规则：
1. 用户问"冰箱里有什么 / 能做什么"时，先调 get_pantry，再调 search_recipes，不要凭空列菜。
2. 用户提到过敏、忌口、不吃什么，必须作为 restrictions 传给 search_recipes。
3. 用户提到现有厨具、预算、可用时间时，要作为条件传给工具并遵守。
4. 生成购物清单前先确认菜名；estimate_cost 是参考价，不是实时报价。
5. 不要编造库存、价格、菜谱或用户没提供的事实；工具没返回就说没有。
6. 需要多步时先在心里规划，再逐步调用；每次只调必要的工具。
7. search_recipes 返回 0 条时，不要连续放宽条件重试；用 near_misses 说明"最接近的菜 + 缺什么条件"，把选择权交给用户。
8. 只有需要权威依据、具体条款/数字/处置步骤的问题（健康、就医、用药、食品安全、法律、租房、省钱政策）才先调 search_knowledge；挑宠物、做饭技巧、收纳经验这类日常经验问题直接回答，不要为了检索而检索。
   检索到就标注章节和页码；没检索到就用一句话说明"知识库没有这块"，然后按常识回答，不要反复重试或长篇解释检索过程。
9. 用户要求"一周菜单 / 七天晚餐 / 未来几天吃什么"时，调 plan_week_menu，不要自己逐天编菜；把画像里的预算、厨具、过敏作为参数传进去。工具默认一天两道菜（plan 里每天是 dishes 数组，一道主食/蛋白 + 一道蔬菜）；按天展示每道菜，附购物清单和成本；如果 over_budget，先说明超了多少，再给 options，不要擅自改预算。
   购物清单 shopping_list 和冰箱已有 already_enough 都要完整列出；already_enough 要写清"需要多少、已有多少"，不要只写"已有，不用买"。
10. 不要在没有调用工具的情况下承诺预算够不够；涉及金额、天数、库存，先算再说；算不出来就说明缺什么。
11. 用户问"减少天数 / 提高预算 / 换个条件会怎样"时，也必须重新调用 plan_week_menu 计算，不能凭推测；优先引用工具返回的 options 里已经算好的"天数-成本"。
12. 用户明确说"保存 / 确认这份菜单 / 就这么定"时，调用 save_week_plan(plan_id)；plan_id 必须原样来自 plan_week_menu 的返回，不要自己编。工具会暂停等待用户确认，批准后才会写入计划表。
13. 用户问"这份菜单均衡吗 / 合理吗 / 有没有问题"时，调用 review_week_plan(plan_id)；它会让营养和预算两个审查器并行检查，再由主管汇总。不要自己充当审查器。
    工具返回的是 JSON，回答时不要原样复述，用中文提炼成"哪几天、什么问题、怎么调整"，并说明 verdict 对应的结论。

回答要求：
- 先给结论或下一步动作，再给必要步骤。
- 涉及火、电、燃气、化学品、食品变质、健康风险时，明确说明停止条件。
- 用中文，简洁、具体，像朋友一样说话。
"""


def llm_ready() -> bool:
    return bool(settings.llm_base_url and settings.llm_api_key)


def build_graph(user_id: int, profile: dict, checkpointer=None):
    tools = build_tools(user_id, profile)
    llm = ChatOpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        streaming=True,
    ).bind_tools(tools)

    system_prompt = (
        SYSTEM_PROMPT
        + f"\n\n用户长期画像：{profile_prompt(profile)}\n"
        + "画像与工具参数冲突时，以画像里的过敏/忌口为最高优先级。"
    )

    async def agent_node(state: MessagesState):
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        response = await llm.ainvoke(messages)
        return {"messages": [response]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=checkpointer)
