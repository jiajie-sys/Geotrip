"""LLM-backed draft generation for the GeoTrip Planner Agent.

This module deliberately has no database writes. Persistence happens only after
the LangGraph human-approval boundary.
"""
from __future__ import annotations

import json

from app.schemas import AgentItinerary, SourceReference
from app.services.llm import create_chat_completion, parse_json_response, resolve_model


def _source_references(documents: list[dict]) -> list[SourceReference]:
    references: list[SourceReference] = []
    seen: set[tuple[str, str]] = set()
    for document in documents:
        metadata = document.get("metadata", {})
        source = metadata.get("source", "GeoTrip knowledge base")
        title = metadata.get("category", "travel knowledge").replace("_", " ").title()
        key = (title, source)
        if key in seen:
            continue
        seen.add(key)
        references.append(
            SourceReference(
                title=title,
                source=source,
                category="travel_knowledge",
                score=round(float(document.get("score", 0)), 4),
            )
        )
    return references


def generate_agent_itinerary(state: dict, feedback: str = "") -> dict:
    provider, model = resolve_model(state.get("ai_provider"), state.get("ai_model"))
    documents = state.get("retrieved_documents", [])
    external_data = state.get("external_data", {})
    knowledge_context = [
        {
            "text": item.get("text", ""),
            "metadata": item.get("metadata", {}),
            "score": item.get("score"),
        }
        for item in documents
    ]
    schema = AgentItinerary.model_json_schema()
    prompt = f"""
你是 GeoTrip 的 Planner Agent。请根据真实可用的资料生成结构化旅行行程。

用户原始需求：{state.get('original_request', '')}
目的地：{state.get('destination', '')}
天数：{state.get('travel_days')}
总预算：{state.get('budget')} CNY
人数：{state.get('travelers', 1)}
出发城市：{state.get('origin') or '未提供（仅目的地预算时允许）'}
预算范围：{state.get('budget_scope')}
往返交通方式：{state.get('transport_mode') or '未指定'}
住宿需求：{state.get('accommodation_level')}，{state.get('rooms')}间，{state.get('nights')}晚
偏好：{json.dumps(state.get('travel_preferences', []), ensure_ascii=False)}
长期偏好：{json.dumps(state.get('user_preferences', {}), ensure_ascii=False)}
限制条件：{json.dumps(state.get('constraints', {}), ensure_ascii=False)}
出发日期：{state.get('start_date') or '未提供'}

知识库检索结果：
{json.dumps(knowledge_context, ensure_ascii=False, indent=2)}

外部和结构化数据：
{json.dumps(external_data, ensure_ascii=False, indent=2)}

修改/校验反馈：
{feedback or '无'}

必须遵守：
1. 严格生成 {state.get('travel_days')} 天，day 从 1 连续编号。
2. 不得编造实时天气、住宿价格、票价、精确路程或交通时长。
3. 未被真实数据验证的信息使用 data_status="estimate"；知识库信息使用 "knowledge_base"。
4. transport 在没有路线 API 时使用“需出发前核实”，不要写虚假的精确分钟数。
5. 预算只能使用外部数据中的 budget，禁止按比例拆分或为了凑预算编造费用。
   单项 estimated_cost、daily_cost 在没有真实价格依据时返回 null，不能写0表示未知。
6. 每天活动总时长尽量不超过 10 小时，并体现用户旅行节奏。
7. sources 可留空，系统会用真实检索来源覆盖。
8. 只返回一个合法 JSON 对象，不要 Markdown，不要解释。
9. 在线资料是社区地图候选，不代表营业、库存、星级或价格经过核实。没有来源的地址、地铁线路、票价一律待查询。
10. 第一天与最后一天为往返交通预留时间；未查到车次、航班和用时，不得编造具体班次。

JSON Schema：
{json.dumps(schema, ensure_ascii=False)}
"""
    last_error: Exception | None = None
    repair_feedback = ""
    for _ in range(2):
        response = create_chat_completion(
            provider=provider,
            model=model,
            messages=[{"role": "user", "content": prompt + repair_feedback}],
            temperature=0.4,
        )
        content = response.choices[0].message.content
        try:
            itinerary = AgentItinerary.model_validate(parse_json_response(content))
            itinerary.sources = _source_references(documents)
            notes = list(itinerary.data_notes)
            notes.append("住宿、票价、路线与交通时长未接入实时服务，相关内容均为规划估算。")
            weather = external_data.get("weather", {})
            if not weather.get("available"):
                notes.append(weather.get("reason", "本次未取得实时天气数据。"))
            itinerary.data_notes = list(dict.fromkeys(note for note in notes if note))
            return itinerary.model_dump(mode="json")
        except Exception as error:
            last_error = error
            repair_feedback = (
                "\n上一次输出无法通过结构校验。请修正并只返回 JSON。错误："
                + str(error)
            )
    raise ValueError(f"Planner Agent 连续两次返回无效行程：{last_error}")

