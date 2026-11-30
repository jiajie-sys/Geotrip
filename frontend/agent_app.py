"""Streamlit Agent workspace for GeoTrip V2."""
from __future__ import annotations

import base64
import json
import os
from datetime import date
from pathlib import Path

import requests
import streamlit as st


API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
USER_ID = os.getenv("GEOTRIP_USER_ID", "local-user")
HEADERS = {"X-User-ID": USER_ID}
MOUNTAIN_IMAGE_PATH = Path(__file__).resolve().parent / "assets" / "geotrip-mountain-hero.webp"

STAGES = [
    ("parse_request", "理解需求"),
    ("check_requirements", "检查信息"),
    ("load_preferences", "读取偏好"),
    ("retrieve_knowledge", "资料研究"),
    ("gather_external_data", "工具查询"),
    ("generate_itinerary", "生成行程"),
    ("validate_itinerary", "审查行程"),
    ("human_approval", "等待确认"),
    ("save_itinerary", "保存结果"),
    ("final_response", "完成"),
]


def api_get(path: str, timeout: float = 10):
    response = requests.get(f"{API_BASE_URL}{path}", headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    return response.json()


def api_post(path: str, payload: dict, timeout: float = 15):
    response = requests.post(
        f"{API_BASE_URL}{path}", headers=HEADERS, json=payload, timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def request_error_message(error: requests.RequestException) -> str:
    """Turn API validation responses into actionable form feedback."""
    response = error.response
    if response is None:
        return "暂时无法连接服务，请检查后端是否运行后重试。"
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        labels = {
            "original_request": "旅行需求", "destination": "目的地",
            "travel_days": "旅行天数", "budget": "总预算",
            "travelers": "旅行人数", "travel_preferences": "旅行偏好",
            "start_date": "出发日期", "ai_model": "模型", "ai_provider": "模型服务",
        }
        messages = []
        for issue in detail:
            if not isinstance(issue, dict):
                continue
            location = issue.get("loc") or []
            label = next((labels[key] for key in location if key in labels), "旅行条件")
            kind = issue.get("type", "")
            context = issue.get("ctx") or {}
            if kind == "string_too_short":
                message = f"{label}至少需要 {context.get('min_length', 2)} 个字"
            elif kind == "string_too_long":
                message = f"{label}不能超过 {context.get('max_length', '')} 个字"
            elif kind == "greater_than":
                message = f"{label}必须大于 {context.get('gt', 0)}"
            elif kind == "greater_than_equal":
                message = f"{label}不能小于 {context.get('ge', '')}"
            elif kind == "less_than_equal":
                message = f"{label}不能大于 {context.get('le', '')}"
            elif kind == "value_error":
                message = issue.get("msg", "").removeprefix("Value error, ")
            else:
                message = f"请检查{label}的填写格式"
            if message and message not in messages:
                messages.append(message)
        if messages:
            return "；".join(messages)
    return f"服务暂时无法处理请求（HTTP {response.status_code}），请稍后重试。"


@st.cache_data(ttl=15)
def get_models():
    return api_get("/agent/models", timeout=5)


@st.cache_data
def get_mountain_image_data() -> str:
    return base64.b64encode(MOUNTAIN_IMAGE_PATH.read_bytes()).decode("ascii")


def get_run(thread_id: str):
    return api_get(f"/agent/runs/{thread_id}")


def get_runs():
    return api_get("/agent/runs?limit=30").get("runs", [])


def follow_events(thread_id: str, placeholder) -> None:
    url = f"{API_BASE_URL}/agent/runs/{thread_id}/events"
    with requests.get(url, headers=HEADERS, stream=True, timeout=(5, 300)) as response:
        response.raise_for_status()
        live_events = []
        for raw_line in response.iter_lines(decode_unicode=True):
            if not raw_line or not raw_line.startswith("data: "):
                continue
            event = json.loads(raw_line[6:])
            live_events.append(event)
            with placeholder.container():
                render_event_feed(live_events[-6:])


def render_event_feed(events: list[dict]) -> None:
    if not events:
        st.caption("任务事件将在这里实时出现。")
        return
    for event in events:
        event_type = event.get("event_type", "event")
        payload = event.get("payload", {})
        message = payload.get("message") or payload.get("result_summary") or event.get("stage")
        st.markdown(
            f"<div class='gt-event'><span class='gt-event-type'>{event_type.replace('_', ' ')}</span>"
            f"<span>{message}</span></div>",
            unsafe_allow_html=True,
        )


def render_progress(run: dict) -> None:
    current = run.get("current_stage", "queued")
    state = run.get("state") or {}
    reached = {event.get("stage") for event in run.get("events", []) if event.get("event_type") == "node_completed"}
    st.markdown("<div class='gt-section-label'>WORKFLOW</div>", unsafe_allow_html=True)
    columns = st.columns(2)
    for index, (key, label) in enumerate(STAGES):
        if key in reached or run.get("status") == "completed":
            status_label, css = "已完成", "done"
        elif key == current or (key == state.get("current_stage")):
            status_label, css = "进行中", "active"
        else:
            status_label, css = "待执行", "pending"
        columns[index % 2].markdown(
            f"<div class='gt-step {css}'><span>{index + 1:02d}</span>"
            f"<div><strong>{label}</strong><small>{status_label}</small></div></div>",
            unsafe_allow_html=True,
        )


def render_itinerary(itinerary: dict | None) -> None:
    if not itinerary:
        st.info("行程草稿尚未生成。")
        return
    st.markdown(
        f"<div class='gt-itinerary-head'><div><small>ITINERARY DRAFT</small>"
        f"<h2>{itinerary.get('destination', '旅行行程')}</h2></div>"
        f"<p>{itinerary.get('summary', '')}</p></div>",
        unsafe_allow_html=True,
    )
    for day in itinerary.get("days", []):
        with st.container(border=True):
            top = st.columns([0.18, 0.82])
            top[0].markdown(f"<div class='gt-day-number'>D{day.get('day')}</div>", unsafe_allow_html=True)
            top[1].subheader(day.get("title", "当日安排"))
            top[1].caption(
                f"节奏：{day.get('pace', 'balanced')} · 当日估算：¥{day.get('daily_cost', 0):,.0f}"
            )
            for activity in day.get("activities", []):
                st.markdown(
                    f"**{activity.get('time', '待确认')}　{activity.get('title', '')}**  \n"
                    f"{activity.get('description', '')}  \n"
                    f"地点：{activity.get('location') or '待核实'}　·　"
                    f"停留：{activity.get('duration_hours', 0)} 小时　·　"
                    f"交通：{activity.get('transport', '需出发前核实')}　·　"
                    f"估算：¥{activity.get('estimated_cost', 0):,.0f}"
                )
            for note in day.get("notes", []):
                st.caption(note)
    budget = itinerary.get("budget", {})
    if budget:
        st.subheader("预算概览")
        cols = st.columns(5)
        for col, key, label in zip(
            cols,
            ["transport", "accommodation", "food", "activities", "contingency"],
            ["交通", "住宿", "餐饮", "活动", "机动"],
        ):
            col.metric(label, f"¥{budget.get(key, 0):,.0f}")
        st.caption(budget.get("note", ""))
    notes = itinerary.get("data_notes", [])
    if notes:
        with st.expander("数据范围与限制"):
            for note in notes:
                st.markdown(f"- {note}")
    sources = itinerary.get("sources", [])
    if sources:
        with st.expander("资料来源"):
            for source in sources:
                score = source.get("score")
                suffix = f" · 相关度 {score:.3f}" if isinstance(score, (int, float)) else ""
                st.markdown(f"- **{source.get('title')}** — `{source.get('source')}`{suffix}")


def render_validation(validation: dict | None) -> None:
    if not validation:
        return
    score = validation.get("score", 0)
    passed = validation.get("passed", False)
    if passed:
        st.success(f"Reviewer Agent 校验通过 · {score}/100")
    else:
        st.warning(f"Reviewer Agent 发现需要关注的内容 · {score}/100")
    for issue in validation.get("issues", []):
        st.markdown(f"- 问题：{issue}")
    for suggestion in validation.get("suggestions", []):
        st.markdown(f"- 建议：{suggestion}")


def render_input_form(models: dict) -> None:
    st.markdown(
        """
        <section class="gt-glass-intro">
          <small>NEW JOURNEY</small>
          <h2>从一句想法，走向一段旅程。</h2>
          <p>描述你的旅行想法，或直接填写下方条件。缺少目的地、天数或预算时，Agent 会继续向你询问。</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    with st.form("agent_run_form"):
        original_request = st.text_area(
            "旅行需求（可选）",
            placeholder="例如：规划五天云南旅行，预算五千元，偏好自然风光和徒步，不要每天安排太满。",
            height=130,
            max_chars=4000,
            help="可以只填写下方旅行条件，无需重复描述。",
        )
        with st.expander("补充结构化条件", expanded=True):
            left, right = st.columns(2)
            destination = left.text_input("目的地（可选）")
            travel_days = right.number_input("旅行天数（0 表示交给 Agent 解析）", min_value=0, max_value=30, value=0)
            budget = left.number_input("总预算 CNY（0 表示未提供）", min_value=0.0, value=0.0, step=500.0)
            travelers = right.number_input("旅行人数", min_value=1, max_value=20, value=1)
            preferences = st.multiselect(
                "旅行偏好",
                ["历史文化", "自然风光", "徒步", "摄影", "美食", "亲子", "博物馆", "休闲", "购物"],
            )
            start_date = st.date_input(
                "出发日期（可选）",
                value=None,
                min_value=date.today(),
                help="点击选择日期；留空表示暂未确定出发日期。",
            )
            pace = st.select_slider("旅行节奏", options=["轻松", "平衡", "紧凑"], value="平衡")
        provider_options = ["ollama"]
        if models.get("deepseek_configured"):
            provider_options.append("deepseek")
        provider = st.selectbox("模型服务", provider_options)
        model_options = (
            models.get("deepseek_models", []) if provider == "deepseek" else models.get("ollama_models", [])
        ) or [models.get("default_model", "qwen3:8b")]
        model = st.selectbox("模型", model_options)
        submitted = st.form_submit_button("开始规划旅程", type="primary", use_container_width=True)
    if submitted:
        payload = {
            "original_request": original_request,
            "destination": destination or None,
            "travel_days": int(travel_days) or None,
            "budget": float(budget) or None,
            "travelers": int(travelers),
            "travel_preferences": preferences,
            "constraints": {"pace": {"轻松": "relaxed", "平衡": "balanced", "紧凑": "intensive"}[pace]},
            "start_date": start_date.isoformat() if start_date else None,
            "ai_provider": provider,
            "ai_model": model,
        }
        try:
            result = api_post("/agent/runs", payload)
        except requests.RequestException as error:
            st.error(f"任务创建失败：{request_error_message(error)}")
        else:
            st.session_state["thread_id"] = result["thread_id"]
            st.rerun()


def render_missing_input(run: dict) -> None:
    interrupt = (run.get("interrupt") or [{}])[0]
    missing = interrupt.get("missing_fields", [])
    st.warning("Agent 需要更多信息才能继续。")
    with st.form("requirements_resume"):
        updates = {}
        if "destination" in missing:
            updates["destination"] = st.text_input("目的地")
        if "travel_days" in missing:
            updates["travel_days"] = st.number_input("旅行天数", min_value=1, max_value=30, value=3)
        if "budget" in missing:
            updates["budget"] = st.number_input("总预算 CNY", min_value=1.0, value=3000.0, step=500.0)
        submit = st.form_submit_button("提交信息并继续", type="primary")
    if submit:
        api_post(
            f"/agent/runs/{run['thread_id']}/resume",
            {"action": "provide_info", "updates": updates, "feedback": ""},
        )
        st.rerun()


def render_approval(run: dict) -> None:
    state = run.get("state") or {}
    interrupt = (run.get("interrupt") or [{}])[0]
    itinerary = state.get("itinerary_draft") or interrupt.get("itinerary")
    validation = state.get("validation_result") or interrupt.get("validation")
    render_validation(validation)
    render_itinerary(itinerary)
    st.divider()
    st.subheader("确认这份行程")
    feedback = st.text_area("修改意见", placeholder="例如：把第三天安排减少一些，多留时间休息。")
    approve_col, revise_col = st.columns(2)
    if approve_col.button("确认并保存行程", type="primary", use_container_width=True):
        api_post(
            f"/agent/runs/{run['thread_id']}/resume",
            {"action": "approve", "feedback": "", "updates": {}},
        )
        st.rerun()
    if revise_col.button("按意见重新规划", use_container_width=True, disabled=not feedback.strip()):
        api_post(
            f"/agent/runs/{run['thread_id']}/resume",
            {"action": "revise", "feedback": feedback, "updates": {}},
        )
        st.rerun()


def render_workspace(run: dict) -> None:
    status_map = {
        "queued": "已进入队列",
        "running": "Agent 正在执行",
        "waiting_input": "等待补充信息",
        "waiting_approval": "等待你的确认",
        "completed": "规划已完成",
        "failed": "任务执行失败",
    }
    st.markdown(
        f"""
        <section class="gt-glass-intro gt-run-intro">
          <small>AGENT RUN</small>
          <h2>{status_map.get(run.get('status'), run.get('status', '未知状态'))}</h2>
          <p>Thread {run['thread_id']} · 当前阶段 {run.get('current_stage')}</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    left, right = st.columns([1.45, 0.75], gap="large")
    with right:
        render_progress(run)
        st.markdown("<div class='gt-section-label gt-spaced'>EVENTS</div>", unsafe_allow_html=True)
        render_event_feed(run.get("events", [])[-8:])
    with left:
        if run.get("status") in {"queued", "running"}:
            live = st.empty()
            st.info("长任务正在执行。页面会持续显示可验证的节点和工具事件，不展示模型隐藏推理。")
            try:
                follow_events(run["thread_id"], live)
            except requests.RequestException as error:
                st.error(f"事件流中断：{error}")
            st.rerun()
        elif run.get("status") == "waiting_input":
            render_missing_input(run)
        elif run.get("status") == "waiting_approval":
            render_approval(run)
        elif run.get("status") == "completed":
            saved = run.get("itinerary") or {}
            render_validation(saved.get("validation"))
            render_itinerary(saved.get("itinerary"))
            st.success("已按 thread_id 幂等保存，可从历史任务再次打开。")
        elif run.get("status") == "failed":
            error = run.get("error") or {}
            st.error(error.get("message", "Agent 执行失败，请检查后端日志。"))


def inject_style() -> None:
    image_data = get_mountain_image_data()
    st.markdown(
        f"<style>:root{{--gt-mountain:url('data:image/webp;base64,{image_data}')}}</style>",
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <style>
        :root { --gt-ink:#10251f; --gt-muted:#536660; --gt-orange:#ed8652; --gt-orange-deep:#d76132; --gt-teal:#0d6c63; --gt-forest:#092b27; --gt-paper:#f5f7f1; }
        .stApp {
            color:var(--gt-ink);
            background-image:linear-gradient(180deg,rgba(5,24,21,.48),rgba(4,20,18,.82)),var(--gt-mountain);
            background-size:cover;
            background-position:center center;
            background-attachment:fixed;
        }
        [data-testid='stAppViewContainer'],[data-testid='stMain'] { background:transparent; }
        [data-testid='stHeader'] { background:linear-gradient(180deg,rgba(4,20,18,.72),rgba(4,20,18,0)); }
        [data-testid='stToolbar'] button { color:#f7fbf8 !important; }
        .block-container { max-width: 1320px; padding-top: 1.8rem; padding-bottom: 5rem; }
        h1,h2,h3 { font-family: Georgia, 'Times New Roman', serif; color:var(--gt-ink); letter-spacing:-.02em; }
        p, label, input, textarea, button { font-size:1rem !important; line-height:1.55; }
        button { min-height:44px !important; min-width:44px !important; touch-action:manipulation; cursor:pointer; }
        button:disabled { cursor:not-allowed; }
        .gt-hero {
            min-height:430px;
            display:flex;
            align-items:flex-end;
            padding:clamp(1.6rem,4vw,3.4rem);
            border:1px solid rgba(255,255,255,.26);
            border-radius:32px;
            background-image:linear-gradient(90deg,rgba(3,20,18,.88) 0%,rgba(4,25,22,.56) 48%,rgba(3,20,18,.10) 100%),var(--gt-mountain);
            background-size:cover;
            background-position:center 44%;
            box-shadow:0 30px 90px rgba(0,13,12,.34);
            margin-bottom:1.5rem;
            overflow:hidden;
        }
        .gt-hero-content { max-width:770px; }
        .gt-hero small,.gt-section-label,.gt-glass-intro small { color:#ffc49d; font-size:.72rem; letter-spacing:.17em; font-weight:800; }
        .gt-hero h1 { color:#fff; font-size:clamp(2.65rem,5vw,5.3rem); line-height:1.01; margin:.45rem 0 1rem; text-shadow:0 3px 24px rgba(0,0,0,.38); }
        .gt-hero p { color:rgba(250,253,250,.90); max-width:690px; font-size:1.09rem !important; text-shadow:0 2px 14px rgba(0,0,0,.28); }
        .gt-hero-tags { display:flex; flex-wrap:wrap; gap:.55rem; margin-top:1.35rem; }
        .gt-hero-tags span { color:#f8fbf8; border:1px solid rgba(255,255,255,.25); background:rgba(7,35,31,.42); backdrop-filter:blur(12px); border-radius:999px; padding:.45rem .75rem; font-size:.78rem; font-weight:650; }
        .gt-glass-intro {
            margin:1.3rem 0 .85rem;
            padding:1.45rem 1.65rem;
            border:1px solid rgba(255,255,255,.45);
            border-radius:22px;
            background:linear-gradient(135deg,rgba(246,250,245,.91),rgba(231,241,234,.80));
            backdrop-filter:blur(22px) saturate(115%);
            box-shadow:0 18px 55px rgba(0,24,21,.18);
        }
        .gt-glass-intro small { color:var(--gt-orange-deep); }
        .gt-glass-intro h2 { font-size:clamp(1.9rem,3vw,3rem); margin:.25rem 0 .45rem; }
        .gt-glass-intro p { color:#405650; margin:0; max-width:850px; }
        [data-testid='stForm'] {
            padding:1.5rem;
            border:1px solid rgba(255,255,255,.48);
            border-radius:24px;
            background:linear-gradient(145deg,rgba(248,250,246,.91),rgba(231,240,233,.84));
            backdrop-filter:blur(24px) saturate(118%);
            box-shadow:0 24px 70px rgba(0,20,18,.23);
        }
        [data-testid='stExpander'] { border-color:rgba(14,88,79,.18) !important; background:rgba(255,255,255,.42); border-radius:16px; }
        [data-testid='stTextArea'] textarea,[data-testid='stTextInput'] input,[data-testid='stNumberInput'] input { background:rgba(255,255,255,.72) !important; border-color:rgba(12,96,86,.20) !important; }
        [data-testid='stSelectbox']>div>div,[data-testid='stMultiSelect']>div>div { background:rgba(255,255,255,.70) !important; }
        .gt-step { display:flex; gap:.75rem; align-items:center; min-height:58px; padding:.72rem; border-radius:14px; border:1px solid rgba(255,255,255,.42); background:rgba(245,249,245,.80); backdrop-filter:blur(14px); margin:.35rem 0; box-shadow:0 10px 26px rgba(0,29,25,.10); }
        .gt-step>span { width:30px; height:30px; display:grid; place-items:center; border-radius:50%; background:#f0ece5; font-size:.72rem; font-weight:800; }
        .gt-step strong,.gt-step small { display:block; }
        .gt-step small { color:var(--gt-muted); margin-top:.08rem; }
        .gt-step.done>span { background:#d9efeb; color:#075d59; }
        .gt-step.active { border-color:rgba(232,93,42,.45); box-shadow:0 0 0 3px rgba(232,93,42,.08); }
        .gt-step.active>span { background:var(--gt-orange); color:white; }
        .gt-event { display:flex; flex-direction:column; padding:.68rem .78rem; border-left:3px solid var(--gt-teal); background:rgba(245,249,245,.82); backdrop-filter:blur(12px); margin:.35rem 0; border-radius:0 12px 12px 0; overflow-wrap:anywhere; box-shadow:0 8px 24px rgba(0,28,24,.09); }
        .gt-event-type { color:var(--gt-teal); text-transform:uppercase; font-size:.65rem; letter-spacing:.11em; font-weight:800; }
        .gt-spaced { margin-top:1.5rem; }
        .gt-itinerary-head { padding:1.45rem 1.6rem; border:1px solid rgba(255,255,255,.24); border-radius:22px; background:linear-gradient(120deg,rgba(11,55,49,.96),rgba(11,112,101,.88)); backdrop-filter:blur(18px); color:white; margin-bottom:1rem; box-shadow:0 18px 46px rgba(0,28,25,.24); }
        .gt-itinerary-head h2,.gt-itinerary-head p { color:white; margin:.2rem 0; }
        .gt-itinerary-head small { color:#f5b795; letter-spacing:.14em; font-weight:800; }
        .gt-day-number { width:52px; height:52px; display:grid; place-items:center; border-radius:15px; background:#ffe5d6; color:#a73b18; font-weight:800; }
        [data-testid='stVerticalBlockBorderWrapper'] { background:rgba(245,249,245,.84); backdrop-filter:blur(18px); border-color:rgba(255,255,255,.46) !important; box-shadow:0 16px 42px rgba(0,26,23,.14); }
        div[data-testid='stButton'] button,div[data-testid='stFormSubmitButton'] button { min-height:48px; border-radius:14px; border:1px solid rgba(12,87,78,.28); background:rgba(246,250,246,.87); color:#113b35; font-weight:750; box-shadow:0 8px 24px rgba(0,33,28,.12); transition:transform .18s ease,box-shadow .18s ease,filter .18s ease; }
        div[data-testid='stButton'] button[kind='primary'],div[data-testid='stFormSubmitButton'] button[kind='primary'] { background:linear-gradient(135deg,#f5ad70,#e56f42) !important; color:#10241f !important; border-color:rgba(255,206,168,.72) !important; box-shadow:0 12px 30px rgba(181,73,34,.28); }
        div[data-testid='stButton'] button:hover,div[data-testid='stFormSubmitButton'] button:hover { transform:translateY(-2px); filter:saturate(108%); box-shadow:0 14px 34px rgba(0,31,27,.18); }
        [data-testid='stSidebar']>div:first-child { background:linear-gradient(180deg,rgba(5,34,29,.91),rgba(4,24,21,.94)); backdrop-filter:blur(24px) saturate(120%); border-right:1px solid rgba(255,255,255,.13); }
        [data-testid='stSidebar'] h1,[data-testid='stSidebar'] h2,[data-testid='stSidebar'] h3,[data-testid='stSidebar'] p,[data-testid='stSidebar'] label,[data-testid='stSidebar'] [data-testid='stCaptionContainer'] { color:#eef7f2 !important; }
        [data-testid='stSidebar'] div[data-testid='stButton'] button { background:rgba(255,255,255,.10); color:#f5faf7; border-color:rgba(255,255,255,.20); box-shadow:none; }
        [data-testid='stSidebar'] div[data-testid='stButton']:first-of-type button { background:linear-gradient(135deg,#f4a86e,#e36c42); color:#10241f; border-color:rgba(255,212,180,.55); }
        button:focus-visible, input:focus-visible, textarea:focus-visible { outline:3px solid #087f7b !important; outline-offset:2px; }
        @media(max-width:700px){
            .stApp{background-attachment:scroll;background-position:58% center}
            .block-container{padding:1rem}
            .gt-hero{min-height:420px;padding:1.35rem;border-radius:22px;background-position:56% center;background-image:linear-gradient(180deg,rgba(3,20,18,.28),rgba(3,20,18,.91)),var(--gt-mountain)}
            .gt-hero h1{font-size:2.7rem}.gt-hero-tags{gap:.4rem}.gt-hero-tags span{font-size:.7rem;padding:.38rem .58rem}
            .gt-glass-intro{padding:1.15rem;border-radius:18px}.gt-itinerary-head{padding:1rem}
            [data-testid='stForm']{padding:1rem;border-radius:19px}
        }
        @media(prefers-reduced-motion:reduce){ *{scroll-behavior:auto!important;transition:none!important;animation:none!important} }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app() -> None:
    st.set_page_config(page_title="GeoTrip Agent", page_icon="G", layout="wide")
    inject_style()
    st.markdown(
        """
        <section class="gt-hero">
          <div class="gt-hero-content">
            <small>GEOTRIP · INTELLIGENT JOURNEY DESIGN</small>
            <h1>从雪山到森林，<br>把远方规划成路线。</h1>
            <p>Research Agent 检索真实资料，Planner Agent 组织每日行程，Reviewer Agent 校验预算与节奏；最终保存之前，决定权始终在你手里。</p>
            <div class="gt-hero-tags">
              <span>RAG 目的地资料</span><span>Multi-Agent 协作</span><span>人工确认后保存</span>
            </div>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    try:
        models = get_models()
        runs = get_runs()
    except requests.RequestException:
        st.error("无法连接 GeoTrip Agent 后端。请先运行 `uvicorn app.main:app --reload`。")
        st.stop()
    with st.sidebar:
        st.markdown("### 任务历史")
        st.caption(f"当前用户：{USER_ID}")
        if st.button("开始一段新旅程", use_container_width=True):
            st.session_state.pop("thread_id", None)
            st.rerun()
        if runs:
            labels = {
                run["thread_id"]: f"{run.get('original_request','')[:24]} · {run.get('status')}"
                for run in runs
            }
            selected = st.selectbox(
                "选择历史任务",
                list(labels),
                format_func=labels.get,
                index=(list(labels).index(st.session_state.get("thread_id")) if st.session_state.get("thread_id") in labels else 0),
            )
            if st.button("查看这段旅程", use_container_width=True):
                st.session_state["thread_id"] = selected
                st.rerun()
        st.divider()
        st.caption("实时天气仅来自 Open-Meteo 可预报范围；路线、交通和住宿价格未接入时会明确标记为不可用。")
    thread_id = st.session_state.get("thread_id")
    if not thread_id:
        render_input_form(models)
        return
    try:
        run = get_run(thread_id)
    except requests.RequestException as error:
        st.error(f"读取任务失败：{error}")
        return
    render_workspace(run)

