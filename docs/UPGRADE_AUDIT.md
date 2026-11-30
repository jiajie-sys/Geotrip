# GeoTrip Agent 升级盘点

> 盘点日期：2026-11-30  
> 盘点基线：`main` / `2b9eb2afcadc76aefa3740ae6effa251349ae75e`  
> 仓库：<https://github.com/jiajie-sys/Geotrip.git>

## 1. 结论

当前工作区确认是 GeoTrip。项目是一个可运行的 FastAPI + Streamlit 单体应用，已经具备 SQLite 行程存储、FAISS 语义检索、结构化景点查询、Open-Meteo 天气查询、确定性天气风险评估、LLM 规划和版本化重规划。当前没有安装或使用 LangChain/LangGraph，也没有 Agent 状态机、Checkpoint、人工确认、任务事件流、用户偏好或多 Agent 协作。

用户在盘点期间确认：本次升级不保留旧旅行接口兼容入口，允许前后端整体升级为新的 Agent API；已有知识文档与数据库文件仍保留，不做破坏性删除。

## 2. 当前架构

```text
Streamlit frontend/app.py
        │ HTTP
        ▼
FastAPI app/main.py
        ├── app/services/planner.py ── LLM 生成并立即保存
        ├── app/services/replanner.py ─ 天气风险触发版本化重规划
        ├── app/rag/* ──────────────── SentenceTransformer + FAISS
        ├── app/tools/places.py ────── attractions.json
        ├── app/tools/weather.py ───── Open-Meteo
        └── app/database.py ────────── SQLite
```

启动方式：

- 本地后端：`uvicorn app.main:app --reload`
- 本地前端：`streamlit run frontend/app.py`
- Docker：两个服务共用一个镜像，端口 8000/8501；Compose 配置可解析。
- 当前 Docker Engine 不可用，因此盘点阶段没有执行容器运行验证。

## 3. 当前环境与依赖

- 系统 `python`：3.11.15。
- 项目 `.venv`：Python 3.13.2。
- Docker 基础镜像：Python 3.13 slim。
- 关键已安装版本：FastAPI 0.141.1、Pydantic 2.13.5、OpenAI 3.8.0、Streamlit 1.63.0、Sentence Transformers 6.0.1、FAISS CPU 1.15.0、Pytest 9.1.1。
- `requirements.txt` 目前没有版本锁定。
- `langchain`、`langgraph` 均未安装。
- `.env` 存在且 DeepSeek Key 已配置；密钥未读取或写入文档。
- `.env.example` 默认指向本地 Ollama。

风险：未锁定依赖会导致重建环境时产生漂移；LangGraph 与 SQLite Checkpointer 必须按当前 Python 3.13 环境固定兼容版本。

## 4. 当前 API 与功能

现有路由全部位于 `/api/v1`：

- `GET /models`
- `POST /trips/plan`
- `GET /trips/{trip_id}`
- `DELETE /trips/{trip_id}`
- `PATCH /trips/{trip_id}/budget`
- `POST /trips/{trip_id}/replan`
- `GET /trips/{trip_id}/versions`
- `GET /trips/{trip_id}/versions/{version}`
- `GET /trips/{trip_id}/versions/compare`

`/trips/plan` 当前同步完成检索、LLM 生成、Pydantic 校验和数据库写入。它没有草稿态或人工确认边界。新架构将以 `/agent/runs` 为入口替换旧接口。

## 5. SQLite 现状

数据库：`data/geotrip.db`，约 168 KiB。

- `trips`：34 行。
- `trip_versions`：35 行。
- journal mode：`DELETE`。
- 外键检查默认未开启。

旧表保留只读兼容数据，不删除、不清空。升级采用增量迁移新增 Agent 业务表，并使用单独的 `data/agent_checkpoints.sqlite` 保存 LangGraph Checkpoint，避免业务表和执行状态耦合。新表需要 WAL、外键、唯一约束和幂等键。

## 6. RAG 工作流程

```text
data/knowledge/*.md
  → 合并全文
  → 按 Markdown 二级标题切分
  → paraphrase-multilingual-MiniLM-L12-v2
  → 384 维向量并 L2 归一化
  → FAISS IndexFlatIP
  → Top-K 文本拼接
  → 注入规划 Prompt
```

当前索引包含 25 个向量和 25 个纯字符串 chunk。知识文件为 Iceland、Japan、Norway 与通用旅行知识。结构化景点仅 4 条。

局限：

- chunk 没有来源、目的地、分类、季节或更新时间元数据。
- 检索函数只返回拼接文本，丢失分数与来源。
- 路径依赖进程工作目录。
- 模型在模块导入时立即加载，启动和测试成本较高。
- 索引文件是生成物且被 Git 忽略，部署时必须有可重复构建或启动检查。

升级位置：保留模型和 FAISS，在 `app/rag` 中增加结构化文档与元数据索引；通过 `retrieve_travel_knowledge` 工具向 Research Agent 暴露结果。

## 7. 模型与 LangChain 现状

模型调用集中在 `app/services/llm.py`，直接使用 OpenAI Python SDK 的兼容接口，可路由 DeepSeek 或 Ollama。当前没有 LangChain Prompt、Retriever、Tool 或 ChatModel。

升级位置：

- 保留现有模型路由与 JSON 清洗能力。
- 使用 `langchain-core` 的 StructuredTool 统一工具定义与参数校验。
- 使用 LangGraph StateGraph 负责编排，不为展示技术而替换已经稳定的 OpenAI 兼容调用层。

## 8. 前端现状

前端是一个定制视觉的 Streamlit 单页，包含表单、模型选择、V1 行程、天气模拟、V2 重规划与版本对比。没有任务历史、节点进度、事件流、缺失信息补充或人工确认。

升级将改造成 Agent 工作台：任务输入、工作流阶段、工具/节点事件、行程草稿、校验报告、确认/修改、历史任务。设计遵循可见标签、提交反馈、输入保留、清晰进度、键盘焦点和移动端无横向滚动原则。

## 9. 测试基线

盘点命令：`.venv\\Scripts\\python.exe -m pytest -q -p no:cacheprovider`

结果：`10 passed in 28.06s`。

现有测试覆盖模型路由、JSON 清洗、SQLite 模型字段、天气风险和版本对比；未覆盖 API、RAG 索引、外部服务失败、持久化恢复或并发。

## 10. 主要改造风险

1. `interrupt()` 恢复时会从被中断节点开头重跑，保存节点必须放在确认之后并实现幂等。
2. FastAPI 异步执行必须使用 AsyncSqliteSaver，避免在事件循环中调用同步 Checkpointer。
3. 旧数据库未启用 WAL/外键；新 Agent 表和 Checkpoint 应分离。
4. 天气只在 Open-Meteo 可预报范围内有效，超范围必须明确标记为不可用。
5. 现有 RAG 数据量很小，不能声称覆盖任意目的地。
6. 当前没有认证系统；本地版使用 `X-User-ID` 做最小所有权隔离，但不等同于生产认证。
7. Docker Engine 当前不可用，最终只能验证 Compose 配置，不能声称容器已实际启动。

## 11. 实施文件与依赖

计划新增：

- `app/agent/state.py`
- `app/agent/nodes.py`
- `app/agent/graph.py`
- `app/agent/service.py`
- `app/agent/tools.py`
- `app/agent/repository.py`
- Agent API schemas 与测试文件
- `docs/IMPLEMENTATION_LOG.md`
- `docs/ARCHITECTURE.md`
- `docs/LEARNING_GUIDE.md`

计划固定：

- `langgraph==1.2.24`
- `langgraph-checkpoint-sqlite==3.1.3`
- 与解析结果一致的 `langchain-core` / `aiosqlite` 版本

## 12. 执行顺序

1. 固定依赖并建立 StateGraph、State、节点和条件边。
2. 结构化现有 RAG 和工具注册表。
3. 完成 Research / Planner / Reviewer / Supervisor 工作流和最大修正次数。
4. 接入独立 SQLite Checkpoint、`interrupt`、`Command(resume=...)` 与幂等保存。
5. 新建 Agent Runs API、SSE 事件与所有权检查。
6. 重构 Streamlit Agent 工作台。
7. 增加单元、集成、恢复、权限、失败降级和多 Agent 测试。
8. 更新架构、实现日志、学习和启动文档并完成回归验证。
