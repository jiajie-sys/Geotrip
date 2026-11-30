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
