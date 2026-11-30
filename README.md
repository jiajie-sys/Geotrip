# GeoTrip Agent

基于 **RAG + LangGraph + Tool Calling + Multi-Agent** 的智能旅行规划系统。

GeoTrip V2 使用 Supervisor 编排 Research、Planner、Reviewer 三个专业子图，能够发现缺失信息、检索知识、调用真实工具、生成并校验行程、暂停等待用户确认，再幂等保存结果。旧旅行接口不再暴露。

## 核心能力

- FastAPI Agent Runs API 与 SSE 事件流。
- LangGraph StateGraph、条件边、子图、Checkpoint。
- `interrupt()` + `Command(resume=...)` 人工确认。
- Async SQLite Checkpointer，重启后可恢复任务。
- Sentence Transformers + FAISS RAG，返回来源和相关度。
- LangChain StructuredTool 注册表与 Pydantic 参数校验。
- 高德 Web 服务（已配置时优先）查询酒店/景点与示意路线；逐日天气预报；结果带来源和时间，服务失败明确降级。
- 补齐出发地、预算范围、交通方式与住宿条件；按有依据的参考单价计算，缺价不生成总消费结论。
- Streamlit Agent 工作台：进度、事件、草稿、校验、确认、修改、历史。
- 用户任务所有权检查与 thread_id 幂等保存。

## 架构

```text
Streamlit Agent Workspace
          │
          ▼
FastAPI /api/v1/agent/*
          │
          ▼
LangGraph Supervisor
  ├── Research Agent ── RAG / Places / Weather / Budget
  ├── Planner Agent ─── Ollama or DeepSeek
  └── Reviewer Agent ── deterministic validation
          │
          ▼
Human Approval ──> Idempotent Save
          │
          ├── data/geotrip.db
          └── data/agent_checkpoints.sqlite
```

详细说明见 [架构文档](docs/ARCHITECTURE.md) 和 [LangGraph 学习指南](docs/LEARNING_GUIDE.md)。

## 环境

- Python 3.13（项目 `.venv` 与 Docker 基线）
- Ollama 本地模型或 DeepSeek
- Windows / Linux / Docker

依赖已经在 `requirements.txt` 固定版本。

## 配置

复制 `.env.example` 为 `.env`。本地 Ollama 示例：

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:8b
LLM_TIMEOUT=180
```

DeepSeek 需要显式配置 `DEEPSEEK_API_KEY`。不要提交 `.env`。

## 本地启动

```powershell
cd D:\AAAProject\Geotrip

.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m scripts.build_index

# 终端 1
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# 终端 2
.venv\Scripts\streamlit.exe run frontend/app.py --server.port 8501
```

- 前端：<http://127.0.0.1:8501>
- API 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/v1/health>

## Docker

```powershell
docker compose build
docker compose up
```

Compose 把 `data/` 挂载到后端容器，因此业务数据库、FAISS 和 Checkpoint 可以持久化。Docker Desktop 需要先正常运行。

## API

| 方法 | 路径 | 功能 |
|---|---|---|
| POST | `/api/v1/agent/runs` | 创建规划任务 |
| GET | `/api/v1/agent/runs` | 查询历史任务 |
| GET | `/api/v1/agent/runs/{thread_id}` | 查询状态与结果 |
| GET | `/api/v1/agent/runs/{thread_id}/events` | SSE 事件流 |
| POST | `/api/v1/agent/runs/{thread_id}/resume` | 补充信息、确认、修改 |
| GET | `/api/v1/agent/models` | 模型列表 |
| GET | `/api/v1/agent/tools` | 工具列表 |

本地默认用户为 `local-user`。API 可通过 `X-User-ID` 区分任务；生产环境必须使用真实认证替换客户端 Header。

## 测试

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

当前验证包含 Graph、所有权、恢复、确认、幂等、表单、文案，以及费用依据、未知金额、模型虚构拦截、来源缓存、天气覆盖和高德密钥脱敏，详见实施日志。

旅行需求文字可留空，直接填写目的地、天数、预算等条件即可；后端会生成需求摘要。出发日期可直接选择或留空，不需要勾选开关。

## 界面设置

在侧栏展开“自定义首页文案”，即可编辑首页主标题和副标题，点击“保存首页文案”立即生效，也可恢复默认。标题支持换行，设置保存在本地 data/ui_appearance.json，刷新或重启仍保留，且不会提交到 Git。

行程正文、每日安排、预算与确认区使用白字深色半透明卡片，保留雪山森林背景并保证阅读对比度。

## 数据真实性

- 天气只在 Open-Meteo 当前可预报范围内标记为实时。
- FAISS 内容是静态知识库，不代表实时信息。
- 预算是规划估算，不是报价。
- 已删除固定比例预算分配。用户提供参考单价时须填写依据，系统不把它标成供应商报价。
- 全程预算必须有出发地、交通方式；住宿需要明确档次偏好、房间数和晚数。
- 未知费用为 null，“待查询”不等于0元；只要有缺价项就不生成完整费用结论。
- 模型生成的价格、无来源地址和已验证标签由程序覆盖；规则分数不代表事实准确率。
- 高德酒店 POI 不是房型库存/入住日报价；地图路线用时不是车次班次或票价承诺。
- 地图路线、交通和住宿服务未配置时返回不可用原因。
- 当前知识库规模较小，新增目的地文档后需要重建索引。

配置高德：侧栏点击“配置高德地图”，通过密码弹窗保存Web服务Key；也可在项目.env设置AMAP_API_KEY。仅后端使用，不回显或发送给模型。本机已配置并完成真实地点/路线查询验收，设置文件不提交到Git。
未配置时可尝试公开 OSM 服务；公开服务可能拥堵，失败不补造结果。
详细输入、费用公式、来源和验收边界见 [数据可信度说明](docs/DATA_RELIABILITY.md)。

当前回归结果：41 passed。分别完成本地Qwen3:8b规划流程、北京三日天气和高德北京酒店/景点及上海到北京示意路线实测；这些验证不代表已取得实时报价或库存。

## 文档

- [升级盘点](docs/UPGRADE_AUDIT.md)
- [架构说明](docs/ARCHITECTURE.md)
- [实施日志](docs/IMPLEMENTATION_LOG.md)
- [学习指南](docs/LEARNING_GUIDE.md)
- [V1 历史说明](docs/LEGACY_README.md)
