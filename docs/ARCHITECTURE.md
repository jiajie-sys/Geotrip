# GeoTrip Agent 架构说明

> 当前费用/来源约束以 DATA_RELIABILITY.md 为准：已删除比例预算，新增出发住宿条件，
> 全行程天气与在线地点工具（共11个工具），配置AMAP_API_KEY时优先高德。
> RAG文件时间仅表示file_modified_at；未知内容时间不标实时。模型金额和无证地址在Reviewer前被覆盖。

## 1. 系统架构

```mermaid
flowchart TD
    UI[Streamlit Agent Workspace] --> API[FastAPI Agent API]
    API --> SVC[AgentService]
    SVC --> SUP[LangGraph Supervisor]
    SUP --> RES[Research Agent Subgraph]
    SUP --> PLN[Planner Agent Subgraph]
    SUP --> REV[Reviewer Agent Subgraph]
    RES --> RAG[FAISS + Sentence Transformers]
    RES --> TOOLS[Structured Tool Registry]
    PLN --> LLM[Ollama / DeepSeek]
    REV --> RULES[Deterministic Validation]
    SUP --> HITL[interrupt / Command resume]
    HITL --> CP[(agent_checkpoints.sqlite)]
    SUP --> BIZ[(geotrip.db)]
    API --> SSE[SSE Event Stream]
    SSE --> UI
```

这是模块化单体，不使用微服务。业务数据库与 LangGraph Checkpoint 物理分离。

## 2. Graph 节点与边

```mermaid
flowchart TD
    START --> parse_request
    parse_request --> check_requirements
    check_requirements -->|缺少信息| request_user_input
    request_user_input --> check_requirements
    check_requirements -->|信息完整| load_preferences
    load_preferences --> research_agent
    research_agent --> planner_agent
    planner_agent --> reviewer_agent
    reviewer_agent -->|不通过且未达上限| revise_itinerary
    revise_itinerary --> reviewer_agent
    reviewer_agent -->|通过或达到自动修正上限| human_approval
    human_approval -->|修改| revise_itinerary
    human_approval -->|确认| save_itinerary
    save_itinerary --> final_response
    final_response --> END
```

专业模块：

- Supervisor：主 Graph，负责路由、缺失信息、修正循环、确认和保存。
- Research Agent：`retrieve_knowledge` 与 `gather_external_data` 子图。
- Planner Agent：`generate_itinerary` 子图，只生成草稿，不写数据库。
- Reviewer Agent：`validate_itinerary` 子图，运行确定性校验。

最大自动修正次数为 2。用户主动提出修改会先经过人工中断，不会形成无人控制的无限循环。

## 3. State 结构

`app/agent/state.py` 中的 `GeoTripState` 只保存节点间需要共享的结构化数据：

- 标识：`thread_id`、`user_id`、`request_id`。
- 需求：原始文本、目的地、天数、预算、人数、偏好、限制、日期、模型。
- Research：长期偏好、检索文档、外部数据、研究摘要。
- Planning：草稿、校验结果、修正次数。
- HITL：确认状态、用户反馈。
- Result：最终行程、保存 ID、最终响应。
- Runtime：当前阶段、错误。

Prompt 在 Planner 节点内部构建，不进入 Checkpoint；大文件和数据库连接不会放入 State。

## 4. Tool Registry

`app/agent/tools.py` 使用 `langchain-core` 的 `StructuredTool` 与 Pydantic 参数模型注册：

| 工具 | 数据来源 | 是否实时 |
|---|---|---|
| `search_destination` | 本地 attractions JSON | 否 |
| `search_attractions` | 本地 attractions JSON | 否 |
| `retrieve_travel_knowledge` | FAISS 知识库 | 否 |
| `get_user_preferences` | SQLite | 否 |
| `calculate_trip_budget` | 用户参考单价 × 人数/天数/间夜 | 否，缺价为 null |
| `validate_itinerary` | Pydantic + 确定性规则 | 否 |
| `get_trip_detail` | SQLite | 否 |
| `save_trip` | SQLite 幂等 Upsert | 否 |
| `get_weather` | Open-Meteo | 是，仅 16 天范围内 |
| `research_destination_online` | 高德优先，未配置时 OSM | 查询快照；非营业/库存/价格保证 |
| `get_trip_weather` | Open-Meteo 全行程逐日预报 | 明确覆盖日期和缺失日期 |

配置高德时，Research Agent 可查询酒店/景点 POI 和城市定位点之间的示意路线。未获得库存、房型报价或车票服务时保持不可用。模型草稿进入 Reviewer 前，ground_itinerary 用程序控制的预算、地点来源和未知状态覆盖模型金额与核验标签。

## 5. RAG 适配

保留原 `paraphrase-multilingual-MiniLM-L12-v2` 和 FAISS `IndexFlatIP`。升级后：

1. 每个 Markdown 文件按二级标题拆分。
2. 文档记录 `destination/country/province/category/season/source`；`file_modified_at` 与未知的 `content_updated_at` 分开，文件时间不证明内容实时。
3. 384 维向量 L2 归一化后写入 FAISS。
4. 检索返回文本、分数和元数据，而不是只返回拼接字符串。
5. Research Agent 将真实来源交给 Planner，系统在模型输出后确定性覆盖 `sources`。

当前知识库只有 4 个文件和 25 个 chunk，覆盖范围有限；这在前端资料来源和数据限制中明确展示。

## 6. Checkpoint 与恢复

- Checkpointer：`AsyncSqliteSaver`。
- 文件：`data/agent_checkpoints.sqlite`。
- FastAPI 生命周期中创建一条异步连接并编译 Graph。
- 每次调用使用 `configurable.thread_id` 和 `durability="sync"`。
- `interrupt()` 暂停缺失信息或最终确认。
- `Command(resume=payload)` 用相同 `thread_id` 恢复。
- 启动时会扫描 `queued/running` 任务并使用 `ainvoke(None, config)` 尝试继续。

Checkpoint 数据库与 `geotrip.db` 分离。环境变量 `LANGGRAPH_STRICT_MSGPACK=true` 限制反序列化类型。

## 7. Human-in-the-loop 与幂等

两个中断点：

1. `request_user_input`：目的地、天数或预算缺失。
2. `human_approval`：Reviewer 完成后展示草稿与校验结果。

Graph 恢复会从中断节点开头重跑。因此：

- 中断前事件使用 dedupe key。
- Planner 不保存业务数据。
- `save_itinerary` 严格位于确认之后。
- `agent_itineraries.thread_id` 有唯一约束。
- `save_trip` 使用 `ON CONFLICT(thread_id) DO UPDATE`，重复恢复不会创建第二条行程。

## 8. 数据库变更

旧 `trips/trip_versions` 表与 34 条原行程保留，V2 API 不再暴露旧接口。新增：

- `agent_runs`：任务和所属用户。
- `agent_events`：SSE 可消费的节点/工具事件。
- `agent_itineraries`：确认后的最终行程，`thread_id` 唯一。
- `user_preferences`：显式长期偏好。

业务库启用 WAL、foreign keys 和 30 秒 busy timeout。回滚方式是停止服务后删除新增四张表与独立 Checkpoint 文件；旧表不受影响。

## 9. API

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/v1/health` | 健康检查 |
| GET | `/api/v1/agent/models` | 可用模型 |
| GET | `/api/v1/agent/tools` | 工具清单 |
| POST | `/api/v1/agent/runs` | 创建任务 |
| GET | `/api/v1/agent/runs` | 当前用户历史 |
| GET | `/api/v1/agent/runs/{thread_id}` | 任务状态、State 摘要、事件、行程 |
| GET | `/api/v1/agent/runs/{thread_id}/events` | SSE 事件流 |
| POST | `/api/v1/agent/runs/{thread_id}/resume` | 补充信息、确认或修改 |

本地版以 `X-User-ID` 做任务所有权隔离；这不是生产级认证。生产部署必须由认证中间件生成可信用户 ID，而不能直接信任客户端 Header。

## 10. 事件

统一事件包括：`run_started`、`node_started`、`node_completed`、`tool_started`、`tool_completed`、`tool_failed`、`approval_required`、`run_resumed`、`run_completed`、`run_failed`。

前端只展示节点、工具、状态和摘要，不展示模型隐藏推理。

