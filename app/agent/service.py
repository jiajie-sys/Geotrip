"""Application service that owns LangGraph execution and task lifecycle."""
from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import uuid4

from langgraph.types import Command

from app.agent import repository
from app.config import MAX_GRAPH_REVISIONS
from app.schemas import AgentResumeRequest, AgentRunCreate


logger = logging.getLogger(__name__)


class AgentService:
    def __init__(self, graph):
        self.graph = graph
        self._tasks: set[asyncio.Task] = set()

    @staticmethod
    def config(thread_id: str) -> dict[str, Any]:
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": 40,
        }

    def create_run(self, user_id: str, request: AgentRunCreate) -> dict[str, Any]:
        thread_id = str(uuid4())
        payload = request.model_dump(mode="json")
        repository.create_run(thread_id, user_id, payload)
        repository.append_event(
            thread_id,
            "run_started",
            "queued",
            {"message": "GeoTrip Agent 任务已创建"},
            dedupe_key="run_started",
        )
        initial_state = {
            **payload,
            "thread_id": thread_id,
            "request_id": thread_id,
            "user_id": user_id,
            "revision_count": 0,
            "max_revisions": MAX_GRAPH_REVISIONS,
            "errors": [],
            "approval_status": "pending",
            "current_stage": "queued",
        }
        self._schedule(self._invoke(initial_state, thread_id))
        return {"thread_id": thread_id, "status": "queued"}

    def resume_run(
        self,
        thread_id: str,
        user_id: str,
        request: AgentResumeRequest,
    ) -> dict[str, Any]:
        run = repository.get_run(thread_id, user_id)
        if run is None:
            raise KeyError("Agent 任务不存在")
        if run["status"] not in repository.WAITING_STATUSES:
            raise ValueError("当前任务不在可恢复状态")
        if run["status"] == "waiting_input" and request.action != "provide_info":
            raise ValueError("当前任务需要补充信息")
        if run["status"] == "waiting_approval" and request.action == "provide_info":
            raise ValueError("当前任务需要确认或提出修改")
        repository.update_run(thread_id, status="running", current_stage="resuming")
        self._schedule(
            self._invoke(
                Command(resume=request.model_dump(mode="json")),
                thread_id,
            )
        )
        return {"thread_id": thread_id, "status": "running"}

    def get_run(self, thread_id: str, user_id: str) -> dict[str, Any] | None:
        run = repository.get_run(thread_id, user_id)
        if run is None:
            return None
        run["itinerary"] = repository.get_itinerary(thread_id, user_id)
        run["events"] = repository.list_events(thread_id, user_id)
        return run

    def list_runs(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return repository.list_runs(user_id, limit)

    def recover_pending_runs(self) -> None:
        for run in repository.list_recoverable_runs():
            self._schedule(self._invoke(None, run["thread_id"]))

    async def execute_for_test(self, value: Any, thread_id: str) -> dict[str, Any]:
        """Run synchronously from tests while retaining production behavior."""
        return await self._invoke(value, thread_id)

    async def _invoke(self, value: Any, thread_id: str) -> dict[str, Any]:
        try:
            result = await self.graph.ainvoke(
                value,
                self.config(thread_id),
                durability="sync",
            )
            state = {key: val for key, val in result.items() if key != "__interrupt__"}
            interrupts = self._extract_interrupts(result)
            if interrupts:
                interrupt_type = interrupts[0].get("type") if isinstance(interrupts[0], dict) else None
                status = "waiting_input" if interrupt_type == "requirements" else "waiting_approval"
                repository.update_run(
                    thread_id,
                    status=status,
                    current_stage="request_user_input" if status == "waiting_input" else "human_approval",
                    state=state,
                    interrupt=interrupts,
                )
            else:
                run = repository.get_run(thread_id)
                repository.update_run(
                    thread_id,
                    status=run["status"] if run and run["status"] == "completed" else "completed",
                    current_stage=state.get("current_stage", "final_response"),
                    state=state,
                )
            return result
        except Exception as error:
            logger.exception("GeoTrip graph failed for thread %s", thread_id)
            repository.update_run(
                thread_id,
                status="failed",
                current_stage="failed",
                error={"type": type(error).__name__, "message": str(error)},
            )
            repository.append_event(
                thread_id,
                "run_failed",
                "failed",
                {"error": str(error)},
            )
            return {"error": str(error)}

    @staticmethod
    def _extract_interrupts(result: dict[str, Any]) -> list[Any]:
        values = []
        for item in result.get("__interrupt__", ()):
            values.append(getattr(item, "value", item))
        return values

    def _schedule(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def shutdown(self) -> None:
        if not self._tasks:
            return
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

