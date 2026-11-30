"""FastAPI application for the GeoTrip LangGraph Agent platform."""
from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager

import aiosqlite
from fastapi import FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, SecretStr
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent import repository
from app.agent.graph import build_geotrip_graph
from app.agent.service import AgentService
from app.agent.tools import TOOL_REGISTRY
from app.config import CHECKPOINT_DATABASE_PATH, DEFAULT_USER_ID
from app.schemas import AgentResumeRequest, AgentRunCreate
from app.services.llm import (
    DEEPSEEK_API_KEY,
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    LLM_BASE_URL,
    list_available_models,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    repository.init_agent_database()
    CHECKPOINT_DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = await aiosqlite.connect(CHECKPOINT_DATABASE_PATH)
    await connection.execute("PRAGMA journal_mode=WAL")
    await connection.execute("PRAGMA busy_timeout=30000")
    await connection.commit()
    checkpointer = AsyncSqliteSaver(connection)
    await checkpointer.setup()
    graph = build_geotrip_graph(checkpointer)
    service = AgentService(graph)
    app.state.agent_service = service
    app.state.checkpoint_connection = connection
    service.recover_pending_runs()
    yield
    await service.shutdown()
    await connection.close()


app = FastAPI(
    title="GeoTrip Agent",
    version="2.0.0",
    description="RAG + LangGraph + Tool Calling + Multi-Agent 旅行规划系统",
    lifespan=lifespan,
)


class AmapConfiguration(BaseModel):
    api_key: SecretStr


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.url.path == "/api/v1/agent/settings/amap":
        return JSONResponse(status_code=422, content={"detail": "请填写有效的高德 Web 服务 Key。"})
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(request, error)


@app.get("/api/v1/agent/settings/amap")
def amap_configuration_status(request: Request):
    from app.services import amap
    return {"configured": bool(amap.get_key()),
            "can_save": bool(request.client and request.client.host in {"127.0.0.1", "::1"}),
            "provider": "高德 Web 服务"}


@app.post("/api/v1/agent/settings/amap")
def save_amap_configuration(body: AmapConfiguration, request: Request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="配置入口仅支持本机访问；容器/远程部署请在服务端环境配置。")
    from app.services import amap
    try:
        amap.save_key(body.api_key.get_secret_value())
    except amap.AmapError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except OSError:
        raise HTTPException(status_code=500, detail="无法保存本地配置，请检查项目目录权限。")
    return {"configured": True}


def get_service(request: Request) -> AgentService:
    return request.app.state.agent_service


def normalize_user_id(x_user_id: str = DEFAULT_USER_ID) -> str:
    user_id = x_user_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9._@-]{1,120}", user_id):
        raise HTTPException(status_code=400, detail="X-User-ID 格式无效")
    return user_id


@app.get("/")
def root():
    return {
        "name": "GeoTrip Agent",
        "version": "2.0.0",
        "workflow": "LangGraph supervisor + specialist subgraphs",
    }


@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "database": str(repository.BUSINESS_DATABASE_PATH),
        "checkpoint": str(CHECKPOINT_DATABASE_PATH),
        "tools": len(TOOL_REGISTRY),
    }


@app.get("/api/v1/agent/models")
def read_models():
    try:
        models = list_available_models()
    except Exception:
        models = []
    return {
        "base_url": LLM_BASE_URL,
        "default_model": DEFAULT_MODEL,
        "default_provider": DEFAULT_PROVIDER,
        "deepseek_configured": bool(DEEPSEEK_API_KEY),
        "deepseek_models": ["deepseek-flash", "deepseek-v4-pro"],
        "ollama_models": models,
    }


@app.get("/api/v1/agent/tools")
def read_tools():
    return {
        "tools": [
            {"name": tool.name, "description": tool.description}
            for tool in TOOL_REGISTRY.values()
        ]
    }


@app.post("/api/v1/agent/runs", status_code=status.HTTP_202_ACCEPTED)
async def create_agent_run(
    body: AgentRunCreate,
    request: Request,
    user_id: str = Header(DEFAULT_USER_ID, alias="X-User-ID"),
):
    user_id = normalize_user_id(user_id)
    return get_service(request).create_run(user_id, body)


@app.get("/api/v1/agent/runs")
def list_agent_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: str = Header(DEFAULT_USER_ID, alias="X-User-ID"),
):
    user_id = normalize_user_id(user_id)
    return {"runs": get_service(request).list_runs(user_id, limit)}


@app.get("/api/v1/agent/runs/{thread_id}")
def read_agent_run(
    thread_id: str,
    request: Request,
    user_id: str = Header(DEFAULT_USER_ID, alias="X-User-ID"),
):
    user_id = normalize_user_id(user_id)
    result = get_service(request).get_run(thread_id, user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Agent 任务不存在")
    return result


@app.post(
    "/api/v1/agent/runs/{thread_id}/resume",
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_agent_run(
    thread_id: str,
    body: AgentResumeRequest,
    request: Request,
    user_id: str = Header(DEFAULT_USER_ID, alias="X-User-ID"),
):
    user_id = normalize_user_id(user_id)
    if body.action == "provide_info":
        run = get_service(request).get_run(thread_id, user_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Agent 任务不存在")
        from pydantic import ValidationError
        try:
            AgentRunCreate.model_validate({**run["input"], **(run.get("state") or {}), **body.updates})
        except ValidationError:
            raise HTTPException(status_code=422, detail="补充信息格式无效，请检查天数、金额、住宿和交通条件。")
    try:
        return get_service(request).resume_run(thread_id, user_id, body)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/v1/agent/runs/{thread_id}/events")
async def stream_agent_events(
    thread_id: str,
    request: Request,
    after_id: int = Query(default=0, ge=0),
    user_id: str = Header(DEFAULT_USER_ID, alias="X-User-ID"),
):
    user_id = normalize_user_id(user_id)
    if get_service(request).get_run(thread_id, user_id) is None:
        raise HTTPException(status_code=404, detail="Agent 任务不存在")

    async def event_generator():
        cursor = after_id
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            events = repository.list_events(thread_id, user_id, cursor)
            for event in events:
                cursor = event["id"]
                yield (
                    f"id: {event['id']}\n"
                    f"event: {event['event_type']}\n"
                    f"data: {repository.dumps(event)}\n\n"
                )
            run = repository.get_run(thread_id, user_id)
            if run and run["status"] in repository.TERMINAL_STATUSES | repository.WAITING_STATUSES:
                if not repository.list_events(thread_id, user_id, cursor):
                    break
            if not events:
                idle_ticks += 1
                if idle_ticks % 20 == 0:
                    yield ": keep-alive\n\n"
            else:
                idle_ticks = 0
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

