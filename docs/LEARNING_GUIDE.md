# GeoTrip LangGraph 学习指南

## 第一部分：基础概念

### 1. Agent

Agent 是一个根据状态决定下一步动作、能够调用工具并根据结果继续处理的程序。GeoTrip 的 Agent 不是一个聊天框：它会检索、查询、生成、校验、暂停、接收反馈和保存。

### 2. Workflow

Workflow 是可观察、可测试的执行路径。GeoTrip 把复杂规划拆成节点和边，使“为什么下一步是修改而不是保存”能够由状态和条件边解释。

### 3. LangChain 与 LangGraph

- LangChain Core：提供 `StructuredTool`、工具输入 Schema 等组件。
- LangGraph：提供 StateGraph、节点、条件边、Checkpoint、中断、恢复和子图。

GeoTrip 保留原来的 OpenAI 兼容模型路由，不为了套框架而更换稳定组件。

### 4. 为什么需要 LangGraph

普通函数串联适合一次性流程，但很难处理：服务重启、等待数小时的确认、从中间恢复、修正循环、事件可视化和多个专业模块。LangGraph 将每个节点变成 Checkpoint/重试边界。

## 第二部分：LangGraph 核心

### StateGraph 与 State

`app/agent/state.py` 定义 `GeoTripState`；`app/agent/graph.py` 用 `StateGraph(GeoTripState)` 创建图。

State 是跨节点共享的结构化字典。节点只返回需要更新的字段：

```python
def check_requirements(state):
    missing = ...
    return {"missing_requirements": missing}
```

### Node

Node 是一段单一职责工作。比如 `retrieve_knowledge` 只负责检索，`validate_itinerary` 只负责校验。

独立测试：直接调用纯函数或用 fake tool/model 替换外部依赖。参考 `tests/test_agent_tools.py`。

### Edge 与 Conditional Edge

普通边无条件进入下一节点。条件边调用路由函数：

```python
graph.add_conditional_edges(
    "check_requirements",
    route_requirements,
    {"request_user_input": "request_user_input", "load_preferences": "load_preferences"},
)
```

### START、END、Compile、Invoke

- START：虚拟入口。
- END：虚拟终点。
- `compile(checkpointer=...)`：把定义变成可执行 Graph。
- `ainvoke(input, config)`：异步执行。

独立检查：

```powershell
.venv\Scripts\python.exe -c "from app.agent.graph import build_geotrip_graph; print(build_geotrip_graph().get_graph().draw_mermaid())"
```

## 第三部分：状态与记忆

### thread_id

每个规划任务有唯一 thread_id。它同时关联业务任务、事件、最终行程和 LangGraph Checkpoint。

### Checkpointer 与 Checkpoint

Checkpointer 是存储器；Checkpoint 是某一步之后保存的状态快照。GeoTrip 使用 AsyncSqliteSaver，文件为 `data/agent_checkpoints.sqlite`。

### 短期记忆与长期记忆

- 短期：当前任务 State 和 Checkpoint。
- 长期：用户明确保存的偏好，位于 `user_preferences`。

一次性约束不会自动写入长期偏好。

### 恢复

同一个 thread_id：

```python
await graph.ainvoke(Command(resume={"action": "approve"}), config)
```

服务重启后 Checkpoint 仍存在。`AgentService.recover_pending_runs()` 会尝试恢复 queued/running 任务；等待用户的任务保持暂停。

## 第四部分：高级能力

### Tool Calling

`app/agent/tools.py` 中每个工具包含名称、描述、Pydantic 输入、执行函数、返回结构和错误传播。节点通过统一 Registry 调用并记录工具事件。

### Human-in-the-loop

`interrupt(payload)` 保存状态并暂停。前端提交确认或修改后，API 用 `Command(resume=payload)` 恢复。

注意：恢复会从中断节点开头重跑，所以中断前副作用必须可重复。GeoTrip 使用事件去重和确认后幂等保存。

### Subgraph 与 Multi-Agent

Research/Planner/Reviewer 都是子图；Supervisor 是主图。专业模块不随意互调，数据全部通过 GeoTripState 传递。

### Retry

Planner 对无效 JSON/Schema 进行一次修复重试。Graph 的自动行程修正最多 2 次。外部失败不会被伪装成成功。

### Streaming

节点和工具把事件写入 `agent_events`。SSE API 增量读取并发送；前端展示状态摘要，不展示隐藏推理。

## 第五部分：GeoTrip 完整数据流

```mermaid
flowchart LR
    A[用户输入] --> B[FastAPI]
    B --> C[AgentService]
    C --> D[LangGraph Supervisor]
    D --> E[RAG]
    D --> F[Tools]
    E --> G[Planner]
    F --> G
    G --> H[Reviewer]
    H --> I[用户确认]
    I --> J[SQLite 保存]
    J --> K[前端展示]
```

| 步骤 | 输入 | 输出 | 代码 | 为什么 | 独立测试 |
|---|---|---|---|---|---|
| 用户输入 | 文本/约束 | AgentRunCreate | `frontend/agent_app.py` | 保留自然语言并允许结构化增强 | API 422/202 |
| FastAPI | 请求/Header | thread_id | `app/agent_api.py` | 参数校验和所有权边界 | `test_agent_api.py` |
| AgentService | State/Command | Graph 结果 | `app/agent/service.py` | 执行、恢复、错误归档 | 临时 SQLite |
| Supervisor | GeoTripState | 路由 | `app/agent/graph.py` | 明确条件与循环 | 图节点断言 |
| RAG | query | 文档/分数/来源 | `app/rag/*` | 给模型可追溯资料 | `scripts/test_rag.py` |
| Tools | 结构化参数 | 结构化结果 | `app/agent/tools.py` | 复用真实服务和确定性逻辑 | 工具单元测试 |
| Planner | Research 结果 | 草稿 | `app/services/agent_planner.py` | 与保存解耦 | fake model |
| Reviewer | 草稿/约束 | 校验报告 | `validate_itinerary` | 不把所有判断交给模型 | 预算/天数测试 |
| 用户确认 | 草稿/反馈 | approve/revise | `human_approval` | 关键写操作前控制权 | interrupt/resume 测试 |
| 保存 | 已确认草稿 | itinerary_id | `repository.py` | thread_id 幂等 | 重复保存 ID 不变 |
| 前端展示 | 事件/行程 | 工作台 | `frontend/agent_app.py` | 可观察但不暴露隐藏推理 | 浏览器验收 |

## 常用命令

```powershell
# 构建知识索引
.venv\Scripts\python.exe -m scripts.build_index

# 运行测试
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

# 后端
.venv\Scripts\uvicorn.exe app.main:app --reload

# 前端
.venv\Scripts\streamlit.exe run frontend/app.py
```

