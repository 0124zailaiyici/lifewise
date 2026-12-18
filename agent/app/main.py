import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from .config import settings
from .graph import build_graph, llm_ready
from .profile import extract_profile, load_profile, profile_prompt
from .schemas import AgentChatRequest, AgentResumeRequest
from .tools import build_tools

STATE_DB = Path(__file__).resolve().parents[1] / "data" / "agent_state.sqlite"
STATE_DB.parent.mkdir(parents=True, exist_ok=True)

CHECKPOINTER = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global CHECKPOINTER
    async with AsyncSqliteSaver.from_conn_string(str(STATE_DB)) as saver:
        CHECKPOINTER = saver
        yield


app = FastAPI(title="LifeWise Agent", version="0.4.0", lifespan=lifespan)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def chunk_text(text: str, size: int = 8):
    for index in range(0, len(text), size):
        yield text[index : index + size]


def _extract_interrupt(chunk) -> dict | None:
    if isinstance(chunk, dict):
        interrupts = chunk.get("__interrupt__")
    elif isinstance(chunk, (list, tuple)):
        interrupts = None
        for item in chunk:
            if isinstance(item, dict) and "__interrupt__" in item:
                interrupts = item["__interrupt__"]
                break
    else:
        interrupts = None

    if not interrupts:
        return None
    first = interrupts[0]
    value = getattr(first, "value", first)
    if isinstance(value, dict):
        return value
    return {"payload": value}


async def stream_graph(graph, graph_input, config, run_id: str, started: float):
    tool_count = 0
    usage_in = 0
    usage_out = 0
    pending_interrupt = None

    async for event in graph.astream_events(graph_input, config=config, version="v2"):
        kind = event.get("event")

        if kind == "on_chat_model_end":
            output = event.get("data", {}).get("output")
            usage = getattr(output, "usage_metadata", None)
            if not usage:
                usage = (getattr(output, "response_metadata", {}) or {}).get("token_usage")
            if isinstance(usage, dict):
                usage_in += int(
                    usage.get("input_tokens")
                    or usage.get("prompt_tokens")
                    or 0
                )
                usage_out += int(
                    usage.get("output_tokens")
                    or usage.get("completion_tokens")
                    or 0
                )
            continue

        if kind == "on_chain_stream":
            interrupt = _extract_interrupt(event.get("data", {}).get("chunk"))
            if interrupt is not None:
                pending_interrupt = interrupt
            continue

        if kind == "on_chain_error":
            # interrupt 会先产生一个 GraphInterrupt 的 on_chain_error，
            # 真正的审批信息在后面的 __interrupt__ 里，这里不当作失败
            error = event.get("data", {}).get("error")
            if error is not None and error.__class__.__name__ == "GraphInterrupt":
                continue
            continue

        if kind == "on_tool_start":
            tool_count += 1
            yield sse(
                "tool_start",
                {
                    "call_id": event.get("run_id"),
                    "name": event.get("name"),
                    "input": event.get("data", {}).get("input"),
                },
            )
        elif kind == "on_tool_end":
            output = event.get("data", {}).get("output")
            content = getattr(output, "content", output)
            yield sse(
                "tool_end",
                {
                    "call_id": event.get("run_id"),
                    "name": event.get("name"),
                    "output": str(content)[:1000],
                },
            )
        elif kind == "on_chat_model_stream":
            # 工具内部也会调用 LLM（如营养/预算审查器），它们的 token 不能混进主回答
            if (event.get("metadata") or {}).get("langgraph_node") != "agent":
                continue
            chunk = event.get("data", {}).get("chunk")
            text = getattr(chunk, "content", "")
            if isinstance(text, list):
                text = "".join(
                    part.get("text", "")
                    for part in text
                    if isinstance(part, dict)
                )
            if text:
                yield sse("token", {"delta": text})

    yield sse(
        "usage",
        {"input_tokens": usage_in, "output_tokens": usage_out},
    )

    if pending_interrupt is not None:
        yield sse(
            "approval_required",
            {"run_id": run_id, **pending_interrupt},
        )
        yield sse(
            "done",
            {
                "run_id": run_id,
                "status": "waiting_approval",
                "tool_count": tool_count,
                "latency_ms": int((time.time() - started) * 1000),
            },
        )
    else:
        yield sse(
            "done",
            {
                "run_id": run_id,
                "status": "ok",
                "tool_count": tool_count,
                "latency_ms": int((time.time() - started) * 1000),
            },
        )


@app.get("/healthz")
async def healthz():
    return {
        "ok": True,
        "llm_configured": llm_ready(),
        "model": settings.llm_model,
        "memory_db": STATE_DB.name,
    }


@app.post("/v1/agent/chat")
async def chat(req: AgentChatRequest, x_internal_token: str | None = Header(default=None)):
    if settings.internal_token and x_internal_token != settings.internal_token:
        raise HTTPException(status_code=401, detail="bad internal token")

    run_id = req.run_id or uuid.uuid4().hex

    async def event_stream():
        started = time.time()
        profile = extract_profile(req.user_id, req.message)
        yield sse(
            "meta",
            {
                "run_id": run_id,
                "conversation_id": req.conversation_id,
                "mode": req.mode,
                "profile": profile_prompt(profile),
            },
        )

        try:
            if not llm_ready():
                tools = {item.name: item for item in build_tools(req.user_id, profile)}
                yield sse("route", {"mode": "chat", "scene": req.scene})
                yield sse("tool_start", {"call_id": "mock-1", "name": "get_pantry", "input": {}})
                pantry_raw = tools["get_pantry"].invoke({})
                yield sse("tool_end", {"call_id": "mock-1", "name": "get_pantry", "output": pantry_raw[:800]})
                pantry = json.loads(pantry_raw)
                names = "、".join(item["name"] for item in pantry.get("items", [])) or "还没有记录"
                reply = (
                    f"（mock 模式）我查了冰箱，现在有：{names}。"
                    f"记住的偏好：{profile_prompt(profile)}。"
                    "配置 agent/.env 里的模型后，我会继续搜索菜谱并给出做法。"
                )
                for piece in chunk_text(reply):
                    yield sse("token", {"delta": piece})
                    await asyncio.sleep(0.02)
                yield sse(
                    "done",
                    {
                        "run_id": run_id,
                        "status": "ok",
                        "tool_count": 1,
                        "latency_ms": int((time.time() - started) * 1000),
                    },
                )
                return

            yield sse("route", {"mode": "auto", "scene": req.scene})
            graph = build_graph(req.user_id, profile, CHECKPOINTER)
            config = {
                "configurable": {"thread_id": str(req.conversation_id or run_id)}
            }
            async for item in stream_graph(
                graph,
                {"messages": [HumanMessage(content=req.message)]},
                config,
                run_id,
                started,
            ):
                yield item
        except Exception as exc:  # noqa: BLE001
            yield sse(
                "error",
                {"code": "agent_error", "message": str(exc), "retryable": False},
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/v1/agent/resume")
async def resume(req: AgentResumeRequest, x_internal_token: str | None = Header(default=None)):
    if settings.internal_token and x_internal_token != settings.internal_token:
        raise HTTPException(status_code=401, detail="bad internal token")

    async def event_stream():
        started = time.time()
        yield sse(
            "meta",
            {
                "run_id": req.run_id,
                "conversation_id": req.conversation_id,
                "mode": "resume",
            },
        )
        try:
            profile = load_profile(req.user_id)
            graph = build_graph(req.user_id, profile, CHECKPOINTER)
            config = {
                "configurable": {
                    "thread_id": str(req.conversation_id or req.run_id),
                }
            }
            async for item in stream_graph(
                graph,
                Command(resume=req.decision),
                config,
                req.run_id,
                started,
            ):
                yield item
        except Exception as exc:  # noqa: BLE001
            yield sse(
                "error",
                {"code": "agent_resume_error", "message": str(exc), "retryable": False},
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
