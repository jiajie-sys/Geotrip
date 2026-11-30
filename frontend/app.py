import base64
import os
from pathlib import Path
import requests
import streamlit as st
from datetime import date

from agent_app import render_app


render_app()
st.stop()


API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://127.0.0.1:8000/api/v1"
)


@st.cache_data(ttl=10)
def get_models():
    response = requests.get(f"{API_BASE_URL}/models", timeout=5)
    response.raise_for_status()
    return response.json()


st.set_page_config(
    page_title="GeoTrip",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data
def get_hero_image_data():
    image_path = (
        Path(__file__).parent
        / "assets"
        / "geotrip-mountain-hero.webp"
    )
    return base64.b64encode(image_path.read_bytes()).decode("ascii")


st.markdown(
    f"""
    <style>
    :root {{
        --gt-ink: #12231f;
        --gt-forest: #123f35;
        --gt-teal: #0c7c78;
        --gt-accent: #236f62;
        --gt-mint: #76d9bd;
        --gt-sand: #f6f1e8;
        --gt-card: rgba(255, 255, 255, 0.92);
        --gt-line: rgba(18, 63, 53, 0.14);
    }}
    .stApp {{
        background:
            radial-gradient(circle at 85% 12%, rgba(12, 124, 120, .09), transparent 25rem),
            linear-gradient(180deg, #f7f4ed 0%, #eef3ee 100%);
        color: var(--gt-ink);
    }}
    [data-testid="stAppViewContainer"] > .main {{
        background: transparent;
    }}
    .main .block-container {{
        max-width: 1240px;
        padding: 2rem 2.2rem 5rem;
    }}
    [data-testid="stSidebar"] {{
        background:
            linear-gradient(rgba(12, 43, 37, .96), rgba(12, 43, 37, .98)),
            url("data:image/webp;base64,{get_hero_image_data()}") center / cover;
        border-right: 1px solid rgba(255,255,255,.11);
    }}
    [data-testid="stSidebar"] * {{ color: #f5faf7; }}
    [data-testid="stSidebar"] [data-baseweb="select"] > div,
    [data-testid="stSidebar"] input {{
        color: #14251f !important;
        background: rgba(255,255,255,.96) !important;
        border-color: rgba(255,255,255,.22) !important;
    }}
    [data-testid="stSidebar"] [data-testid="stDateInputField"] [role="spinbutton"],
    [data-testid="stSidebar"] [data-testid="stDateInputField"] [data-type="literal"],
    [data-testid="stSidebar"] [data-testid="stNumberInput"] button,
    [data-testid="stSidebar"] [data-testid="stNumberInput"] button svg {{
        color: #14251f !important;
        fill: #14251f !important;
    }}
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{ color: #bfd0c8; }}
    [data-testid="stSidebar"] h2 {{
        font-size: 1.35rem;
        letter-spacing: -.02em;
        margin-bottom: .25rem;
    }}
    .gt-sidebar-kicker {{
        color: #8de5c7;
        font-size: .72rem;
        font-weight: 800;
        letter-spacing: .14em;
        text-transform: uppercase;
        margin-bottom: .35rem;
    }}
    .gt-sidebar-copy {{
        color: #bfd0c8;
        font-size: .88rem;
        line-height: 1.55;
        margin-bottom: 1.1rem;
    }}
    .gt-hero {{
        position: relative;
        min-height: 470px;
        display: flex;
        align-items: flex-end;
        overflow: hidden;
        border-radius: 28px;
        margin-bottom: 1.4rem;
        padding: clamp(2rem, 5vw, 4.5rem);
        background-image:
            linear-gradient(90deg, rgba(5,22,20,.91) 0%, rgba(5,22,20,.67) 45%, rgba(5,22,20,.13) 76%),
            linear-gradient(0deg, rgba(5,22,20,.7), transparent 60%),
            url("data:image/webp;base64,{get_hero_image_data()}");
        background-position: center;
        background-size: cover;
        box-shadow: 0 24px 70px rgba(18, 45, 39, .2);
    }}
    .gt-hero::after {{
        content: "";
        position: absolute;
        inset: 18px;
        border: 1px solid rgba(255,255,255,.22);
        border-radius: 18px;
        pointer-events: none;
    }}
    .gt-hero-content {{ position: relative; z-index: 1; max-width: 650px; }}
    .gt-kicker {{
        color: #8ff0ce;
        font-size: .78rem;
        font-weight: 800;
        letter-spacing: .14em;
        text-transform: uppercase;
    }}
    .gt-hero h1 {{
        color: white;
        font-size: clamp(3.2rem, 8vw, 6.6rem);
        letter-spacing: -.075em;
        line-height: .9;
        margin: .7rem 0 1rem;
    }}
    .gt-hero p {{
        color: rgba(255,255,255,.86);
        max-width: 560px;
        font-size: 1.07rem;
        line-height: 1.65;
        margin: 0;
    }}
    .gt-hero-meta {{ display: flex; gap: .65rem; flex-wrap: wrap; margin-top: 1.35rem; }}
    .gt-hero-meta span {{
        padding: .48rem .75rem;
        border: 1px solid rgba(255,255,255,.25);
        border-radius: 999px;
        background: rgba(3,18,16,.32);
        color: #f5faf7;
        font-size: .78rem;
        backdrop-filter: blur(8px);
    }}
    .gt-section-head {{
        margin: 2.6rem 0 1rem;
        padding-top: .8rem;
        border-top: 1px solid var(--gt-line);
    }}
    .gt-section-head small {{
        color: var(--gt-accent);
        font-weight: 800;
        letter-spacing: .13em;
        text-transform: uppercase;
    }}
    .gt-section-head h2 {{
        color: var(--gt-ink);
        font-size: clamp(1.8rem, 4vw, 2.6rem);
        letter-spacing: -.045em;
        margin: .35rem 0 .2rem;
    }}
    [data-testid="stVerticalBlockBorderWrapper"] {{
        border: 1px solid var(--gt-line) !important;
        border-radius: 20px !important;
        background: var(--gt-card);
        box-shadow: 0 12px 35px rgba(24, 62, 51, .07);
    }}
    [data-testid="stMetric"] {{
        background: rgba(255,255,255,.8);
        border: 1px solid var(--gt-line);
        border-radius: 16px;
        padding: 1rem;
    }}
    .gt-day-title {{
        display: flex;
        align-items: center;
        gap: .75rem;
        color: var(--gt-ink);
        font-size: 1.08rem;
        font-weight: 800;
        margin-bottom: .6rem;
    }}
    .gt-day-index {{
        display: inline-grid;
        place-items: center;
        width: 2.45rem;
        height: 2.45rem;
        border-radius: 50%;
        background: var(--gt-forest);
        color: white;
        font-size: .74rem;
        letter-spacing: .04em;
    }}
    .gt-route-item {{
        margin-left: 1.2rem;
        padding: .55rem 0 .55rem 1.3rem;
        border-left: 2px solid #b8d8cd;
        color: #344d45;
    }}
    .stButton > button {{
        min-height: 46px;
        border-radius: 12px;
        border: 1px solid rgba(18,63,53,.16);
        font-weight: 750;
        transition: transform .18s ease, box-shadow .18s ease;
    }}
    .stButton > button:hover {{
        transform: translateY(-1px);
        border-color: var(--gt-accent);
        color: var(--gt-accent);
        box-shadow: 0 8px 20px rgba(35,111,98,.14);
    }}
    .stButton > button[kind="primary"],
    [data-testid="stSidebar"] .stButton > button {{
        border-color: var(--gt-mint);
        background: var(--gt-mint);
        color: #092b25;
    }}
    [data-testid="stSidebar"] .stButton > button * {{ color: #092b25 !important; }}
    [data-testid="stSidebar"] .stButton > button:hover {{
        border-color: #a0ecd6;
        background: #a0ecd6;
        color: #092b25;
    }}
    [data-baseweb="tag"] {{
        background: var(--gt-accent) !important;
        color: white !important;
    }}
    [data-baseweb="tag"] span,
    [data-baseweb="tag"] svg {{
        color: white !important;
        fill: white !important;
    }}
    [data-testid="stSidebar"] [data-baseweb="select"]:focus-within > div {{
        border-color: var(--gt-mint) !important;
        box-shadow: 0 0 0 2px rgba(118,217,189,.36) !important;
    }}
    [data-testid="stSidebar"] [data-baseweb="select"] [aria-selected="true"] {{
        background: rgba(118,217,189,.18) !important;
        color: var(--gt-forest) !important;
    }}
    [data-testid="stSidebar"] [data-baseweb="select"] > div:has([data-baseweb="tag"]) {{
        border-color: rgba(118,217,189,.5) !important;
    }}
    .stButton > button:focus-visible {{ outline: 3px solid #0c7c78; outline-offset: 3px; }}
    [data-baseweb="input"] > div,
    [data-baseweb="select"] > div,
    [data-baseweb="base-input"] {{ border-radius: 11px !important; }}
    [data-testid="stAlert"] {{ border-radius: 16px; }}
    details {{ border-radius: 16px !important; border-color: var(--gt-line) !important; }}
    @media (max-width: 760px) {{
        .main .block-container {{ padding: 1rem 1rem 3rem; }}
        .gt-hero {{ min-height: 510px; padding: 2rem 1.4rem; background-position: 61% center; }}
        .gt-hero::after {{ inset: 10px; }}
        .gt-hero h1 {{ font-size: 3.7rem; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
        *, *::before, *::after {{ scroll-behavior: auto !important; transition-duration: .01ms !important; }}
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


def generate_trip(
    destination,
    start_date,
    days,
    budget,
    transport,
    interests,
    ai_model,
    ai_provider
):
    payload = {
        "destination": destination,
        "days": int(days),
        "budget": float(budget),
        "transport": transport,
        "interests": interests,
        "travel_month": start_date.month,
        "start_date": start_date.isoformat(),
        "ai_model": ai_model,
        "ai_provider": ai_provider,
    }

    response = requests.post(
        f"{API_BASE_URL}/trips/plan",
        json=payload,
        timeout=120
    )

    response.raise_for_status()

    return response.json()


def replan_trip(
    trip_id,
    precipitation_probability,
    wind_speed_max,
    temperature_min,
    temperature_max
):
    payload = {
        "precipitation_probability": float(
            precipitation_probability
        ),
        "wind_speed_max": float(
            wind_speed_max
        ),
        "temperature_min": float(
            temperature_min
        ),
        "temperature_max": float(
            temperature_max
        )
    }

    response = requests.post(
        f"{API_BASE_URL}/trips/{trip_id}/replan",
        json=payload,
        timeout=120
    )

    response.raise_for_status()

    return response.json()


def compare_versions(
    trip_id,
    from_version,
    to_version
):
    response = requests.get(
        f"{API_BASE_URL}/trips/{trip_id}/versions/compare",
        params={
            "from_version": from_version,
            "to_version": to_version
        },
        timeout=30
    )

    response.raise_for_status()

    return response.json()


def show_plan(plan, title=None):
    if title:
        st.markdown(
            f"""
            <div class="gt-section-head">
                <small>Route plan</small>
                <h2>{title}</h2>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        f"**目的地 · {plan['destination']}**"
    )

    for day_plan in plan["days"]:
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="gt-day-title">
                    <span class="gt-day-index">D{day_plan['day']}</span>
                    <span>{day_plan['title']}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            for activity in day_plan["activities"]:
                st.markdown(
                    f'<div class="gt-route-item">{activity}</div>',
                    unsafe_allow_html=True,
                )


def show_version_comparison(result):
    comparison = result["comparison"]

    st.markdown(
        """
        <div class="gt-section-head">
            <small>Version comparison</small>
            <h2>V1 → V2 行程变化</h2>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            "原版本",
            f"V{result['from_version']}"
        )

    with col2:
        st.metric(
            "新版本",
            f"V{result['to_version']}"
        )

    with col3:
        st.metric(
            "发生变化的天数",
            comparison["changed_days"]
        )

    st.caption(
        f"{result['from_reason']} → "
        f"{result['to_reason']}"
    )

    for day in comparison["days"]:
        status = day["status"]

        if status == "unchanged":
            status_text = "未变化"
            status_icon = "保留"

        elif status == "changed":
            status_text = "已调整"
            status_icon = "调整"

        elif status == "added_day":
            status_text = "新增"
            status_icon = "新增"

        elif status == "removed_day":
            status_text = "删除"
            status_icon = "删除"

        else:
            status_text = status
            status_icon = "状态"

        with st.expander(
            f"{status_icon} Day {day['day']} · {status_text}",
            expanded=(status != "unchanged")
        ):
            if day["old_title"]:
                st.markdown(
                    f"**原标题：** {day['old_title']}"
                )

            if day["new_title"]:
                st.markdown(
                    f"**新标题：** {day['new_title']}"
                )

            if day["kept"]:
                st.markdown("#### 保留活动")

                for activity in day["kept"]:
                    st.markdown(
                        f"- {activity}"
                    )

            if day["removed"]:
                st.markdown("#### 删除活动")

                for activity in day["removed"]:
                    st.markdown(
                        f"- {activity}"
                    )

            if day["added"]:
                st.markdown("#### 新增活动")

                for activity in day["added"]:
                    st.markdown(
                        f"- {activity}"
                    )

            if (
                not day["kept"]
                and not day["removed"]
                and not day["added"]
            ):
                st.info(
                    "该天的活动内容没有发生变化。"
                )


st.markdown(
    """
    <section class="gt-hero">
        <div class="gt-hero-content">
            <div class="gt-kicker">AI outdoor journey planner</div>
            <h1>GeoTrip</h1>
            <p>让知识、实时天气与 AI 一起走进山野。生成可执行的户外行程，并在天气突变时重新选择更安全的路线。</p>
            <div class="gt-hero-meta">
                <span>雪山与森林路线</span>
                <span>天气风险评估</span>
                <span>动态行程版本</span>
            </div>
        </div>
    </section>
    """,
    unsafe_allow_html=True,
)


with st.sidebar:
    st.markdown(
        """
        <div class="gt-sidebar-kicker">Expedition brief</div>
        <h2>规划你的下一段山野</h2>
        <div class="gt-sidebar-copy">告诉 GeoTrip 目的地、节奏与偏好，AI 会结合知识库和天气生成路线。</div>
        """,
        unsafe_allow_html=True,
    )

    try:
        model_info = get_models()
    except requests.RequestException:
        model_info = {"default_provider": "deepseek", "default_model": "deepseek-flash", "models": []}
        st.caption("暂时无法读取后端模型列表，请检查 GeoTrip 后端。")

    provider_names = {"deepseek": "DeepSeek 云端", "ollama": "本地 Ollama"}
    default_provider = model_info.get("default_provider", "deepseek")
    ai_provider = st.selectbox(
        "AI 服务",
        list(provider_names),
        index=list(provider_names).index(default_provider) if default_provider in provider_names else 0,
        format_func=provider_names.get,
    )
    if ai_provider == "deepseek":
        deepseek_models = model_info.get("deepseek_models", ["deepseek-flash", "deepseek-v4-pro"])
        default_deepseek = model_info.get("default_model", "deepseek-flash")
        ai_model = st.selectbox(
            "DeepSeek 模型", deepseek_models,
            index=deepseek_models.index(default_deepseek) if default_deepseek in deepseek_models else 0,
        )
        if model_info.get("deepseek_configured") is False:
            st.warning("尚未配置 DEEPSEEK_API_KEY，无法调用 DeepSeek。")
    else:
        available_models = model_info.get("models", [])
        default_model = model_info.get("default_model") if default_provider == "ollama" else "qwen3:8b"
        if available_models:
            ai_model = st.selectbox(
                "本地 AI 模型",
                available_models,
                index=available_models.index(default_model) if default_model in available_models else 0,
            )
        else:
            ai_model = st.text_input("本地 AI 模型", value=default_model or "qwen3:8b")
            st.caption("暂时无法读取 Ollama 模型列表，可手动填写模型名。")

    destination = st.text_input(
        "目的地",
        value="Reykjavik"
    )

    start_date = st.date_input(
        "出发日期",
        value=date.today()
    )

    days = st.number_input(
        "旅行天数",
        min_value=1,
        max_value=30,
        value=3
    )

    budget = st.number_input(
        "预算（人民币）",
        min_value=100.0,
        value=8000.0,
        step=500.0
    )

    transport_labels = {
        "car": "自驾",
        "public transport": "公共交通",
        "walking": "徒步",
        "mixed": "混合交通",
    }
    transport = st.selectbox(
        "交通方式",
        list(transport_labels),
        format_func=transport_labels.get,
    )

    interest_labels = {
        "hiking": "徒步",
        "photography": "摄影",
        "nature": "自然观察",
        "food": "当地饮食",
        "culture": "文化",
        "history": "历史",
        "city walk": "城市漫步",
    }
    interests = st.multiselect(
        "旅行兴趣",
        list(interest_labels),
        default=[
            "hiking",
            "photography"
        ],
        format_func=interest_labels.get,
    )

    generate_button = st.button(
        "生成户外行程",
        use_container_width=True,
        type="primary",
    )


if generate_button:
    if not destination.strip():
        st.warning(
            "请输入目的地。"
        )

    elif not interests:
        st.warning(
            "请至少选择一个旅行兴趣。"
        )

    else:
        try:
            with st.spinner(
                "GeoTrip 正在检索知识、查询天气并生成行程..."
            ):
                result = generate_trip(
                    destination=destination,
                    start_date=start_date,
                    days=days,
                    budget=budget,
                    transport=transport,
                    interests=interests,
                    ai_model=ai_model,
                    ai_provider=ai_provider
                )

            st.session_state[
                "trip_result"
            ] = result

            st.session_state.pop(
                "replan_result",
                None
            )

            st.session_state.pop(
                "compare_result",
                None
            )

        except requests.exceptions.ConnectionError:
            st.error(
                "无法连接 GeoTrip 后端，请确认 FastAPI 已启动。"
            )

        except requests.exceptions.Timeout:
            st.error(
                "AI 生成时间过长，请稍后重试。"
            )

        except requests.exceptions.HTTPError as error:
            st.error(
                f"后端返回错误：{error}"
            )

        except Exception as error:
            st.error(
                f"发生未知错误：{error}"
            )


if "trip_result" not in st.session_state:
    st.markdown(
        """
        <div class="gt-section-head">
            <small>Ready for departure</small>
            <h2>从一条适合你的路线开始</h2>
            <p>在左侧填写目的地、日期、预算和兴趣。GeoTrip 会把天气、知识与 AI 组合成第一版户外行程。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

else:
    trip_result = st.session_state[
        "trip_result"
    ]

    trip_id = trip_result["trip_id"]

    st.success(
        f"旅行计划生成成功 · Trip ID #{trip_id}"
    )

    show_plan(
        plan=trip_result["plan"],
        title="V1 · 原始旅行计划"
    )

    st.divider()

    st.markdown(
        """
        <div class="gt-section-head">
            <small>Weather intelligence</small>
            <h2>天气风险与动态重规划</h2>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.caption(
        "GeoTrip 在生成 V1 行程时已结合目的地、"
        "出发日期与天气信息进行规划。"
        "当旅行期间天气发生明显变化时，"
        "系统可以重新评估风险并生成新的旅行方案。"
    )

    st.info(
        f"目的地 {destination} · "
        f"{start_date.strftime('%Y/%m/%d')}  "
        "当前 V1 已结合天气信息生成。"
    )

    with st.expander(
        "模拟极端天气变化",
        expanded=False
    ):
        st.caption(
            "用于模拟旅行计划生成后天气突然恶化的情况，"
            "验证 GeoTrip 的天气风险评估与动态重规划能力。"
        )

        col1, col2 = st.columns(2)

        with col1:
            precipitation_probability = st.slider(
                "降水概率 (%)",
                min_value=0,
                max_value=100,
                value=90
            )

            temperature_min = st.number_input(
                "最低温度 (°C)",
                value=-2.0,
                step=1.0
            )

        with col2:
            wind_speed_max = st.number_input(
                "最大风速 (km/h)",
                min_value=0.0,
                value=65.0,
                step=5.0
            )

            temperature_max = st.number_input(
                "最高温度 (°C)",
                value=5.0,
                step=1.0
            )

        replan_button = st.button(
            "模拟天气突变并重新规划",
            type="primary",
            use_container_width=True
        )

    if replan_button:
        try:
            with st.spinner(
                "GeoTrip 正在评估天气风险并重新规划..."
            ):
                replan_result = replan_trip(
                    trip_id=trip_id,
                    precipitation_probability=(
                        precipitation_probability
                    ),
                    wind_speed_max=wind_speed_max,
                    temperature_min=temperature_min,
                    temperature_max=temperature_max
                )

            st.session_state[
                "replan_result"
            ] = replan_result

            st.session_state.pop(
                "compare_result",
                None
            )

        except requests.exceptions.ConnectionError:
            st.error(
                "无法连接 GeoTrip 后端。"
            )

        except requests.exceptions.Timeout:
            st.error(
                "动态重新规划时间过长，请稍后重试。"
            )

        except requests.exceptions.HTTPError as error:
            st.error(
                f"重新规划失败：{error}"
            )

        except Exception as error:
            st.error(
                f"发生未知错误：{error}"
            )


    if "replan_result" in st.session_state:
        replan_result = st.session_state[
            "replan_result"
        ]

        risk = replan_result["risk"]

        st.divider()

        st.subheader(
            "天气风险评估"
        )

        risk_level = risk["level"]

        if risk_level == "high":
            st.error(
                f"高风险 · Risk Score {risk['score']}"
            )

        elif risk_level == "medium":
            st.warning(
                f"中等风险 · Risk Score {risk['score']}"
            )

        else:
            st.success(
                f"低风险 · Risk Score {risk['score']}"
            )

        if risk["reasons"]:
            for reason in risk["reasons"]:
                st.markdown(
                    f"- {reason}"
                )

        else:
            st.markdown(
                "- 当前没有检测到明显天气风险。"
            )

        if replan_result["replanned"]:
            version = replan_result[
                "version"
            ]

            st.success(
                f"GeoTrip 已重新规划，"
                f"生成 V{version}。"
            )

            show_plan(
                plan=replan_result["plan"],
                title=(
                    f"V{version} · "
                    "天气调整后的旅行计划"
                )
            )

            st.divider()

            compare_button = st.button(
                "查看 V1 → V2 变化",
                use_container_width=True
            )

            if compare_button:
                try:
                    with st.spinner(
                        "GeoTrip 正在比较两个版本..."
                    ):
                        compare_result = (
                            compare_versions(
                                trip_id=trip_id,
                                from_version=1,
                                to_version=version
                            )
                        )

                    st.session_state[
                        "compare_result"
                    ] = compare_result

                except requests.exceptions.HTTPError as error:
                    st.error(
                        f"版本比较失败：{error}"
                    )

                except Exception as error:
                    st.error(
                        f"发生未知错误：{error}"
                    )

        else:
            st.info(
                "当前天气风险不足以触发重新规划，"
                "继续使用原始旅行计划。"
            )


    if "compare_result" in st.session_state:
        st.divider()

        show_version_comparison(
            st.session_state[
                "compare_result"
            ]
        )
