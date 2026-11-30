"""Server-only Amap Web Service adapter. Never expose keys or signed URLs."""
from __future__ import annotations

import copy
import hashlib
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

import requests
from dotenv import dotenv_values, set_key

from app.config import PROJECT_ROOT


_cache = {}
_cache_lock = threading.Lock()
_request_lock = threading.Lock()
_last_request = 0.0


class AmapError(ValueError):
    pass


def save_key(key: str) -> None:
    import re
    cleaned = key.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", cleaned):
        raise AmapError("Key 格式无效，请填写高德 Web 服务 Key。")
    set_key(PROJECT_ROOT / ".env", "AMAP_API_KEY", cleaned)
    os.environ["AMAP_API_KEY"] = cleaned
    with _cache_lock:
        _cache.clear()


def get_key() -> str:
    # Read this single configuration at call time, so saving .env is sufficient.
    return (os.getenv("AMAP_API_KEY") or dotenv_values(PROJECT_ROOT / ".env").get("AMAP_API_KEY") or "").strip()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def _get(path: str, params: dict) -> dict:
    global _last_request
    key = get_key()
    if not key:
        raise AmapError("未配置高德 Web 服务 AMAP_API_KEY。")
    try:
        with _request_lock:
            remaining = 0.4 - (time.monotonic() - _last_request)
            if remaining > 0:
                time.sleep(remaining)
            _last_request = time.monotonic()
            response = requests.get(
                "https://restapi.amap.com/v3/" + path,
                params={**params, "key": key, "output": "JSON"},
                timeout=(5, 12), allow_redirects=False,
            )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise AmapError("高德请求失败或超时，请检查网络和服务状态。") from None
    if not isinstance(payload, dict) or str(payload.get("status")) != "1":
        code = str(payload.get("infocode", "")) if isinstance(payload, dict) else ""
        reasons = {
            "10001": "Key 无效", "10003": "调用额度不足", "10004": "调用频率超限",
            "10005": "IP 白名单限制", "10006": "域名限制", "10007": "签名验证失败",
            "10009": "Key 类型不匹配，请使用 Web 服务 Key",
            "10012": "该服务权限不足", "10044": "该接口权限未开通",
        }
        raise AmapError("高德查询未成功：" + reasons.get(code, "权限、参数或额度异常") +
                        (f"（{code}）" if code.isdigit() else ""))
    return payload


def _text(value):
    return value if isinstance(value, str) else ""


def geocode(city: str) -> dict:
    payload = _get("geocode/geo", {"address": city})
    matches = payload.get("geocodes") or []
    if not matches:
        raise AmapError("高德未找到该城市，请使用明确的国内城市名。")
    item = matches[0]
    location = _text(item.get("location"))
    try:
        lon, lat = map(float, location.split(","))
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError()
    except ValueError:
        raise AmapError("高德返回的坐标无效。") from None
    return {
        "name": _text(item.get("formatted_address")) or city, "country": "中国",
        "longitude": lon, "latitude": lat, "coordinate_system": "GCJ-02",
        "location": location, "citycode": _text(item.get("citycode")),
        "adcode": _text(item.get("adcode")),
    }


def _poi_record(item: dict, retrieved_at: str) -> dict | None:
    name, location = _text(item.get("name")), _text(item.get("location"))
    try:
        lon, lat = map(float, location.split(","))
    except ValueError:
        return None
    if not name:
        return None
    url = "https://uri.amap.com/marker?" + urlencode({
        "position": location, "name": name, "src": "GeoTrip",
        "coordinate": "gaode", "callnative": "0",
    })
    return {
        "name": name, "poi_id": _text(item.get("id")), "address": (
            _text(item.get("pname")) + _text(item.get("cityname")) +
            _text(item.get("adname")) + _text(item.get("address"))
        ) or "接口未提供完整地址",
        "latitude": lat, "longitude": lon, "coordinate_system": "GCJ-02",
        "source_url": url, "source": "高德地图", "retrieved_at": retrieved_at,
        "content_updated_at": None, "opening_hours": "待官方核实",
        "price": None, "price_status": "pending", "status": "map_record",
        "category": _text(item.get("type")),
    }


def research_places(destination: str) -> dict:
    fingerprint = hashlib.sha256(get_key().encode()).hexdigest()[:12]
    cache_key = (destination, fingerprint)
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < 900:
            return dict(copy.deepcopy(cached[1]), cached=True)
    location = geocode(destination)
    acquired = timestamp()
    groups = {}
    for category, types in (("hotels", "100100"), ("attractions", "110000")):
        payload = _get("place/text", {
            "types": types, "city": location.get("adcode") or destination,
            "keywords": "酒店" if category == "hotels" else "景点",
            "citylimit": "true", "offset": 8, "page": 1, "extensions": "base",
        })
        groups[category] = [record for item in payload.get("pois", [])
                            if str(item.get("typecode", "")).startswith("1001" if category == "hotels" else "11")
                            and (record := _poi_record(item, acquired)) is not None]
    result = {
        "available": True, "location": location, **groups,
        "source": "高德地图 Web 服务", "source_url": "https://lbs.amap.com/api/webservice/guide/api/search/",
        "retrieved_at": acquired, "dataset_updated_at": None, "realtime": False,
        "cached": False, "cache_minutes": 15,
        "note": "高德在线地点记录，仅为酒店/景点候选，未核实营业状态、档次、库存、房价和门票；查询时间不是原始信息更新时间。",
    }
    with _cache_lock:
        _cache[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result


def research_route(origin: str | None, destination: str, mode: str | None,
                   start_date: str | None, destination_location: dict | None = None) -> dict:
    if not origin or mode not in {"train", "driving"}:
        raise AmapError("当前仅查询有出发城市的公共交通或驾车示意路线；航班票价仍需航空/票务服务。")
    start = geocode(origin)
    end = destination_location if destination_location and destination_location.get("coordinate_system") == "GCJ-02" else geocode(destination)
    parameters = {"origin": start["location"], "destination": end["location"]}
    if mode == "driving":
        payload = _get("direction/driving", parameters)
        paths = payload.get("route", {}).get("paths", [])
    else:
        parameters.update(city=start.get("citycode") or origin, cityd=end.get("citycode") or destination)
        if start_date:
            parameters["date"] = start_date
        payload = _get("direction/transit/integrated", parameters)
        paths = payload.get("route", {}).get("transits", [])
    alternatives = []
    for path in paths[:2]:
        try:
            distance, seconds = float(path.get("distance", 0)), float(path.get("duration", 0))
        except (ValueError, TypeError):
            continue
        lines = []
        for segment in path.get("segments", []):
            for bus in segment.get("bus", {}).get("buslines", []):
                if bus.get("name"):
                    lines.append(bus["name"])
            railway = segment.get("railway") or {}
            if railway.get("name"):
                lines.append(railway["name"])
        alternatives.append({"distance_km": round(distance / 1000, 1),
                             "duration_hours": round(seconds / 3600, 1),
                             "lines": lines, "price": None})
    return {
        "available": bool(alternatives), "origin": origin, "destination": destination,
        "mode": mode, "departure_date": start_date, "alternatives": alternatives,
        "source": "高德路径规划", "source_url": "https://lbs.amap.com/api/webservice/guide/api/direction",
        "retrieved_at": timestamp(), "realtime": False,
        "reason": "城市中心点间的地图示意路线；未选定具体车站/酒店，不是可购买的车票或航班，价格待查询。",
    }
