import json
from unittest.mock import Mock

import pytest
import requests

from app.services import amap, travel_evidence


def response(payload):
    result = Mock()
    result.json.return_value = payload
    return result


@pytest.fixture(autouse=True)
def isolate_key(monkeypatch):
    monkeypatch.setattr(amap, "get_key", lambda: "TEST_ONLY_SECRET_KEY")
    amap._cache.clear()
    monkeypatch.setattr(amap.time, "sleep", lambda *_: None)


def test_amap_poi_sources_no_quotes_and_no_key_exposure(monkeypatch):
    results = [
        {"status": "1", "geocodes": [{"formatted_address": "北京市", "location": "116.407,39.904", "adcode": "110000", "citycode": "010"}]},
        {"status": "1", "pois": [{"id": "B0001", "name": "测试酒店", "typecode": "100100", "address": "测试路1号", "cityname": "北京市", "location": "116.4,39.9", "biz_ext": {"cost": "888"}},
                               {"id": "B9999", "name": "错误分类的餐厅", "typecode": "050100", "location": "116.4,39.9"}]},
        {"status": "1", "pois": [{"id": "B0002", "name": "测试景点", "typecode": "110000", "address": [], "location": "116.4,39.9"}]},
    ]
    get = Mock(side_effect=[response(p) for p in results])
    monkeypatch.setattr(amap.requests, "get", get)
    evidence = travel_evidence.research_destination("北京")
    assert evidence["source"] == "高德地图 Web 服务"
    assert evidence["hotels"][0]["price"] is None
    assert len(evidence["hotels"]) == 1
    assert evidence["hotels"][0]["content_updated_at"] is None
    assert "uri.amap.com/marker?" in evidence["hotels"][0]["source_url"]
    assert "TEST_ONLY_SECRET_KEY" not in json.dumps(evidence)
    assert "888" not in json.dumps(evidence)
    assert evidence["location"]["coordinate_system"] == "GCJ-02"
    assert travel_evidence.research_destination("北京")["cached"] is True
    assert get.call_count == 3
    assert all(call.kwargs["allow_redirects"] is False for call in get.call_args_list)


def test_permission_and_network_failures_are_sanitized(monkeypatch):
    monkeypatch.setattr(amap.requests, "get", Mock(return_value=response({"status": "0", "infocode": "10001", "info": "TEST_ONLY_SECRET_KEY"})))
    result = travel_evidence.research_destination("北京")
    assert result["available"] is False
    assert "10001" in result["reason"]
    assert "TEST_ONLY_SECRET_KEY" not in json.dumps(result)
    monkeypatch.setattr(amap.requests, "get", Mock(side_effect=requests.Timeout("https://amap?key=TEST_ONLY_SECRET_KEY")))
    result = travel_evidence.research_destination("北京")
    assert "TEST_ONLY_SECRET_KEY" not in json.dumps(result)
    assert result["available"] is False


def test_routes_keep_map_duration_separate_from_ticket_quotes(monkeypatch):
    responses = [
        response({"status": "1", "geocodes": [{"location": "121.47,31.23", "citycode": "021"}]}),
        response({"status": "1", "route": {"paths": [{"distance": "1200000", "duration": "48000", "tolls": "999"}]}}),
    ]
    monkeypatch.setattr(amap.requests, "get", Mock(side_effect=responses))
    route = amap.research_route("上海", "北京", "driving", None, {
        "location": "116.4,39.9", "coordinate_system": "GCJ-02",
    })
    assert route["available"] is True
    assert route["alternatives"][0]["distance_km"] == 1200
    assert route["alternatives"][0]["price"] is None
    assert "999" not in json.dumps(route)
    assert "TEST_ONLY_SECRET_KEY" not in json.dumps(route)


def test_local_configuration_does_not_return_key_and_remote_write_rejected(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from dotenv import dotenv_values
    from app.agent_api import app
    monkeypatch.setattr(amap, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("AMAP_API_KEY", "OLD_TEST_KEY_12345")
    client = TestClient(app, client=("127.0.0.1", 12345))
    key = "NEW_TEST_KEY_123456789"
    saved = client.post("/api/v1/agent/settings/amap", json={"api_key": key})
    assert saved.status_code == 200
    assert saved.json() == {"configured": True}
    assert dotenv_values(tmp_path / ".env")["AMAP_API_KEY"] == key
    status = client.get("/api/v1/agent/settings/amap")
    assert key not in status.text
    invalid = client.post("/api/v1/agent/settings/amap", json={"api_key": {"raw": key}})
    assert invalid.status_code == 422 and key not in invalid.text
    remote = TestClient(app, client=("192.0.2.1", 12345))
    rejected = remote.post("/api/v1/agent/settings/amap", json={"api_key": key})
    assert rejected.status_code == 403 and key not in rejected.text
