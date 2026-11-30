import json
from datetime import date, timedelta

import pytest
import requests
from streamlit.testing.v1 import AppTest

import frontend.agent_app as frontend
from app.schemas import AgentRunCreate


MODELS = {"ollama_models": ["gemma4:e4b-it-q4_K_M"], "deepseek_configured": False}


def create_form():
    return AppTest.from_string(
        "from frontend.agent_app import render_input_form\n"
        f"render_input_form({MODELS!r})"
    ).run()


@pytest.mark.parametrize("with_date", [False, True])
def test_structured_form_can_submit_without_prose_and_choose_date(monkeypatch, with_date):
    submitted = []

    def submit(path, payload):
        validated = AgentRunCreate.model_validate(payload)
        submitted.append(validated)
        return {"thread_id": "test-thread"}

    monkeypatch.setattr(frontend, "api_post", submit)
    app = create_form()
    assert not app.exception
    assert not app.date_input[0].disabled
    assert app.date_input[0].value is None
    app.text_input[0].set_value("北京")
    next(item for item in app.number_input if item.label.startswith("旅行天数")).set_value(7)
    next(item for item in app.number_input if item.label.startswith("总预算")).set_value(10000.0)
    next(item for item in app.number_input if item.label == "旅行人数").set_value(2)
    app.multiselect[0].set_value(["历史文化", "摄影", "博物馆"])
    next(item for item in app.text_input if item.label == "出发城市").set_value("上海")
    next(item for item in app.selectbox if item.label == "预算包含哪些费用").set_value("包含往返交通的全程预算")
    next(item for item in app.selectbox if item.label == "往返交通方式").set_value("高铁 / 火车")
    next(item for item in app.selectbox if item.label == "住宿需求").set_value("舒适型（偏好，非已核实星级）")
    next(item for item in app.number_input if item.label.startswith("住宿晚数")).set_value(6)
    departure = date.today() + timedelta(days=7)
    if with_date:
        app.date_input[0].set_value(departure)
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert len(submitted) == 1
    assert submitted[0].destination == "北京"
    assert submitted[0].travel_days == 7
    assert submitted[0].travelers == 2
    assert submitted[0].budget == 10000
    assert submitted[0].origin == "上海"
    assert submitted[0].nights == 6
    assert submitted[0].budget_scope == "whole_trip"
    assert submitted[0].start_date == (departure if with_date else None)
    assert "北京" in submitted[0].original_request
    assert app.session_state["thread_id"] == "test-thread"
    if with_date:
        app.date_input[0].set_value(None)
        app.button[0].click().run()
        assert submitted[-1].start_date is None


def http_error(detail):
    response = requests.Response()
    response.status_code = 422
    response._content = json.dumps({"detail": detail}).encode()
    return requests.HTTPError("422 Client Error", response=response)


def test_form_displays_actionable_validation_and_retains_input(monkeypatch):
    def submit(path, payload):
        raise http_error([{
            "loc": ["body", "budget"], "type": "greater_than", "ctx": {"gt": 0},
        }])

    monkeypatch.setattr(frontend, "api_post", submit)
    app = create_form()
    app.text_input[0].set_value("北京")
    app.button[0].click().run()
    assert not app.exception
    assert app.error[0].value == "任务创建失败：总预算必须大于 0"
    assert app.text_input[0].value == "北京"


def test_model_validation_message_and_connection_error_are_readable():
    error = http_error([{
        "loc": ["body"], "type": "value_error",
        "msg": "Value error, 请填写旅行需求，或至少填写一项旅行条件",
    }])
    assert frontend.request_error_message(error).startswith("请填写旅行需求")
    assert "后端是否运行" in frontend.request_error_message(requests.ConnectionError())


def test_homepage_copy_save_refresh_reset_and_escape(tmp_path, monkeypatch):
    settings_path = tmp_path / "data" / "ui_appearance.json"
    monkeypatch.setattr(frontend, "UI_SETTINGS_PATH", settings_path)
    source = (
        "from frontend.agent_app import load_homepage_copy, render_homepage_settings, render_hero\n"
        "import streamlit as st\n"
        "with st.sidebar:\n"
        "    copy = render_homepage_settings(load_homepage_copy())\n"
        "render_hero(copy)\n"
    )
    app = AppTest.from_string(source).run()
    assert not app.exception
    assert not settings_path.exists()
    title = '我的山海旅程\n<script>alert("hi")</script>'
    subtitle = "慢慢走，一起看世界。"
    app.text_area(key="_gt_title").set_value(title)
    app.text_area(key="_gt_subtitle").set_value(subtitle)
    next(button for button in app.button if button.label == "保存首页文案").click().run()
    assert not app.exception
    assert frontend.load_homepage_copy() == {"title": title, "subtitle": subtitle}
    hero = next(item.value for item in app.markdown if 'class="gt-hero"' in item.value)
    assert "我的山海旅程<br>&lt;script&gt;" in hero
    assert "<script>" not in hero
    assert subtitle in hero
    refreshed = AppTest.from_string(source).run()
    assert refreshed.text_area(key="_gt_title").value == title
    refreshed.text_area(key="_gt_title").set_value(" ")
    next(button for button in refreshed.button if button.label == "保存首页文案").click().run()
    assert refreshed.error
    assert frontend.load_homepage_copy()["title"] == title
    refreshed.button(key="gt_reset_copy").click().run()
    assert not refreshed.exception
    assert frontend.load_homepage_copy() == frontend.DEFAULT_HOMEPAGE_COPY
    assert refreshed.text_area(key="_gt_title").value == frontend.DEFAULT_HOMEPAGE_COPY["title"]


def test_bad_homepage_settings_fall_back_without_crashing(tmp_path, monkeypatch):
    from unittest.mock import patch

    settings_path = tmp_path / "missing.json"
    monkeypatch.setattr(frontend, "UI_SETTINGS_PATH", settings_path)
    assert frontend.load_homepage_copy() == frontend.DEFAULT_HOMEPAGE_COPY
    for invalid in ("not-json", "[]", '{"title":42,"subtitle":""}'):
        with patch.object(type(settings_path), "read_text", return_value=invalid):
            assert frontend.load_homepage_copy() == frontend.DEFAULT_HOMEPAGE_COPY


def test_unknown_cost_and_historical_amounts_not_presented_as_quotes():
    app = AppTest.from_string(
        "from frontend.agent_app import render_itinerary\n"
        "render_itinerary({'destination':'北京','summary':'test','days':[],"
        "'budget':{'total_budget':8000,'accommodation':2800}})"
    ).run()
    assert not app.exception
    assert "缺少可追溯价格明细" in app.warning[0].value
    assert not any("2,800" in str(item.value) for item in app.metric)
    assert frontend.money(None) == "待查询"
    assert frontend.money(0) == "¥0.00"
