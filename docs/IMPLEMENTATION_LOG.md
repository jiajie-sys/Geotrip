# GeoTrip Agent 实施日志

## 阶段 0：盘点

- 确认仓库、Git 远端和干净基线。
- 记录 Python、虚拟环境、依赖、API、数据库、RAG、前端和 Docker 状态。
- 基线测试：10 passed。
- 输出：`docs/UPGRADE_AUDIT.md`。

## 阶段 1：LangGraph 基础接入

- 固定 Python 3.13 兼容依赖。
- 安装 `langgraph 1.2.24`、`langgraph-checkpoint-sqlite 3.1.3`、`langchain-core 1.8.5`。
- 创建 `GeoTripState`、Supervisor Graph、节点和条件边。
- Graph 编译和 Mermaid 结构检查通过。

## 阶段 2：RAG 与 Tool Calling

- 保留 Sentence Transformer 和 FAISS。
- chunk 增加来源、目的地、分类、更新时间元数据。
- 重建 25 条向量索引成功。
- 建立 9 个 StructuredTool，全部有 Pydantic 输入模型。
- Open-Meteo 保持真实调用；未配置的路线、交通、住宿明确降级。

## 阶段 3：完整规划与 Multi-Agent

- Research、Planner、Reviewer 实现为专业子图。
- Supervisor 负责缺失信息、修正循环和确认路由。
- Planner 生成 AgentItinerary 结构，Reviewer 执行预算、天数、节奏和偏好校验。
- 最大自动修正 2 次。

## 阶段 4：Checkpoint 与 HITL

- 接入独立 AsyncSqliteSaver。
- 实现 `interrupt()` 和 `Command(resume=...)`。
- 实现缺失信息补充与最终确认。
- 最终保存使用 thread_id 唯一约束和 Upsert。
- 临时数据库烟雾测试完成：中断、恢复、确认、保存、用户隔离全部通过。

## 阶段 5：Agent API 与前端

- 旧旅行接口不再由 `app.main:app` 暴露。
- 新增 Agent Runs、状态、历史、SSE、恢复、工具和模型 API。
- Streamlit 改造成 Agent 工作台：自然语言入口、结构化条件、进度、事件、草稿、Reviewer 结果、补充信息、确认/修改和历史任务。
- UI 延续原项目雪山森林素材，采用全局沉浸背景、局部雪山 Hero、深青侧栏和高可读玻璃面板；主操作使用日照橙，保留清晰焦点、44px 主操作目标、响应式布局和 reduced-motion。

## 阶段 6：真实多 Agent 验证

2026-11-30 使用本机 Ollama `qwen3:8b` 完成：

- 输入：三天北京、预算 2000 元、历史文化偏好。
- Research Agent：真实运行 RAG 与本地工具。
- Planner Agent：本地模型生成结构化草稿。
- Reviewer Agent：92/100，通过。
- Human-in-the-loop：暂停并确认。
- 保存：状态 completed，行程已写入临时测试数据库。
- DeepSeek 调用：0；付费请求：0。

## 阶段 7：测试与工程化

- 自动化测试：15 passed。
- 覆盖：旧核心规则、模型路由、State/Graph 结构、预算、校验、缺失信息、权限、Checkpoint 恢复、人工确认和幂等保存。
- Docker Compose 配置解析通过。
- 当前 Docker Engine 不可用，因此未声称完成容器运行验证。

## 2026-11-30：表单提交与日期选择修复

- 复现结构化条件完整但旅行需求留空时的 422：原请求模型强制要求 original_request 至少两个字。
- 支持仅填结构化条件；后端生成可读的需求摘要，缺失字段仍交由 Graph 追问。全空与越界输入继续拒绝。
- 日期框改为直接选择、可留空，移除表单内复选框无法触发重新计算导致的禁用问题。
- 前端显示 API 的具体中文校验提示，保留已填写表单。
- 增加北京 7 天、2 人、预算 10000 的 API 回归，以及 Streamlit 真实表单测试（空需求、选日期、清空日期、错误提示）。
- 本次完整回归：28 passed；API 流程测试使用替身模型和工具、临时数据库，验证输入与状态流转，不代表重新验收了 Gemma 的行程生成质量。后端已重启，前后端健康检查通过。

## 2026-11-30：行程可读性与首页文案设置

- 修复行程正文直接落在雪山背景上的深色文字：使用稳定的 Streamlit keyed container，为行程、每日安排、预算、来源和确认区提供深色玻璃卡片与白色正文。
- 侧栏新增“自定义首页文案”，可编辑主标题和副标题，保存或恢复默认；本地 JSON 原子写入，刷新与重启仍保留。
- 自定义文案经 HTML 转义后展示，支持标题换行；缩小 Hero 标题并调整换行，避免最后一个字单独占行。
- Docker 前端挂载 data 目录以保留文案设置；个人设置文件由 Git 忽略。
- 完整回归 30 passed；浏览器验证用户已有北京行程的白色正文、预算、提示与按钮，以及文案保存、刷新读取和恢复默认。本次未调用行程生成模型。

## 已知限制

1. 本地 `X-User-ID` 只是所有权隔离演示，不是认证。
2. 知识库只有 Iceland/Japan/Norway/Universal，任意目的地检索质量有限。
3. 没有地图路线、交通搜索、住宿报价或预订服务。
4. 天气只在 Open-Meteo 可预报范围内获取。
5. SQLite 适合单机轻量部署；多实例生产部署应改用 PostgreSQL Checkpointer 和业务库。
6. Docker Engine 在交付环境中不可用，需在 Docker Desktop 正常运行后补做容器验收。

