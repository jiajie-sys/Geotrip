"""Traceable online place evidence and deterministic, explicit cost assumptions.

OSM provides place records, not live availability, hotel inventory, or prices.
No model output is ever accepted as a price or a verified location.
"""
from __future__ import annotations

import copy
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlsplit

import requests

from app.tools.weather import get_coordinates, get_weather


USER_AGENT = "GeoTrip/2.1 (+https://github.com/jiajie-sys/Geotrip)"
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_url(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlsplit(value)
    return value if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username else None


def unavailable(reason: str, source: str = "") -> dict:
    return {"available": False, "reason": reason, "source": source,
            "retrieved_at": now(), "realtime": False}


def research_destination(destination: str, enabled: bool = True) -> dict:
    if not enabled:
        return unavailable("本次未启用在线资料查询。")
    from app.services import amap
    if amap.get_key():
        try:
            return amap.research_places(destination)
        except amap.AmapError as error:
            return unavailable(str(error), "高德地图")
    with _lock:
        cached = _cache.get(destination)
        if cached and time.monotonic() - cached[0] < 3600:
            result = copy.deepcopy(cached[1])
            result["cached"] = True
            return result
        try:
            # Open-Meteo geocoding already used by the application.
            location = get_coordinates(destination)
            lat, lon = float(location["latitude"]), float(location["longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("invalid coordinates")
            # One bounded query, no autocomplete, scraping, or systematic grid.
            query = (
                '[out:json][timeout:15];'
                f'nwr(around:10000,{lat},{lon})["tourism"~"^(hotel|hostel|guest_house)$"]["name"];out center meta 8;'
                f'nwr(around:10000,{lat},{lon})["tourism"~"^(museum|attraction)$"]["name"];out center meta 8;'
            )
            endpoint = os.getenv("OVERPASS_API_URL", "https://overpass.private.coffee/api/interpreter")
            response = requests.post(endpoint, data={"data": query},
                                     headers={"User-Agent": USER_AGENT}, timeout=(5, 22))
            response.raise_for_status()
            payload = response.json()
            if payload.get("remark"):
                return unavailable("在线地点服务未完整返回结果，请稍后查询。", "OpenStreetMap")
            timestamp = now()
            hotels, attractions = [], []
            for item in payload.get("elements", []):
                tags = item.get("tags") or {}
                center = item.get("center") or item
                category = tags.get("tourism", "")
                if not tags.get("name") or item.get("type") not in {"node", "way", "relation"}:
                    continue
                record = {
                    "name": tags.get("name:zh") or tags["name"],
                    "address": " ".join(str(tags[k]) for k in ("addr:city", "addr:street", "addr:housenumber") if tags.get(k)) or "地图未提供完整地址",
                    "latitude": center.get("lat"), "longitude": center.get("lon"),
                    "source_url": f"https://www.openstreetmap.org/{item['type']}/{int(item['id'])}",
                    "website": safe_url(tags.get("website") or tags.get("contact:website")),
                    "opening_hours": tags.get("opening_hours") or "待核实",
                    "content_updated_at": item.get("timestamp"), "retrieved_at": timestamp,
                    "price": None, "price_status": "pending",
                    "status": "map_record", "category": category,
                }
                target = hotels if category in {"hotel", "hostel", "guest_house"} else attractions
                if len(target) < 8:
                    target.append(record)
            result = {
                "available": True, "location": location, "hotels": hotels, "attractions": attractions,
                "retrieved_at": timestamp, "dataset_updated_at": payload.get("osm3s", {}).get("timestamp_osm_base"),
                "cached": False, "realtime": False, "source": "OpenStreetMap / Overpass",
                "source_url": "https://www.openstreetmap.org/copyright",
                "note": "在线取得的社区地图记录，仅为候选；营业状态、酒店库存、房价和票价未核实。结果限城市定位点周边10公里，非完整目录，也未按档次筛选。",
            }
            _cache[destination] = (time.monotonic(), result)
            return copy.deepcopy(result)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            # Never include credential-bearing URLs or request details in errors.
            return unavailable("在线地点查询失败，酒店及景点信息待核实；未使用模型补造查询结果。", "OpenStreetMap / Open-Meteo")


def research_weather(destination: str, start_date: str | None, travel_days: int,
                     enabled: bool = True) -> dict:
    if not enabled or not start_date:
        return unavailable("未启用在线查询或出发日期未确定，未查询天气。", "Open-Meteo")
    start = date.fromisoformat(start_date)
    end = start + timedelta(days=travel_days - 1)
    today = date.today()
    if start < today or start > today + timedelta(days=15):
        return unavailable("出发日期不在包含今天的16天预报窗口内。", "Open-Meteo")
    try:
        location = get_coordinates(destination)
        payload = get_weather(location["latitude"], location["longitude"])
        daily = payload.get("daily", {})
        rows = []
        variables = ("temperature_2m_max", "temperature_2m_min",
                     "precipitation_probability_max", "wind_speed_10m_max")
        for i, value in enumerate(daily.get("time", [])):
            if start.isoformat() <= value <= end.isoformat():
                row = {"date": value}
                for key in variables:
                    row[key] = (daily.get(key) or [])[i] if i < len(daily.get(key) or []) else None
                if any(row[key] is not None for key in variables):
                    rows.append(row)
        covered = {row["date"] for row in rows}
        missing = [(start + timedelta(days=i)).isoformat() for i in range(travel_days)
                   if (start + timedelta(days=i)).isoformat() not in covered]
        return {
            "available": bool(rows), "realtime": bool(rows), "source": "Open-Meteo",
            "source_url": "https://open-meteo.com/en/docs", "retrieved_at": now(),
            "location": location, "days": rows, "missing_dates": missing,
            "coverage": "full" if not missing else "partial",
            "note": "查询时的天气预报快照；不是天气实况，出发前需要重新查询。",
        }
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return unavailable("天气查询失败；未补造天气。", "Open-Meteo")


def calculate_budget(total_budget: float, travel_days: int, travelers: int = 1,
                     budget_scope: str | None = None, rooms: int | None = None,
                     nights: int | None = None, cost_assumptions: dict | None = None) -> dict:
    assumptions = cost_assumptions or {}
    specs = [
        ("round_trip", "往返大交通", "round_trip_per_person", travelers, "人"),
        ("accommodation", "住宿", "hotel_per_room_night",
         rooms * nights if rooms is not None and nights is not None else None, "间夜"),
        ("food", "餐饮", "food_per_person_day", travelers * travel_days, "人天"),
        ("local_transport", "目的地交通", "local_transport_per_person_day", travelers * travel_days, "人天"),
        ("activities", "门票与活动", "activities_per_person_total", travelers, "人"),
        ("contingency", "机动金额", "contingency_total", 1, "次"),
    ]
    lines = []
    for key, label, unit_key, quantity, unit in specs:
        excluded = key == "round_trip" and budget_scope == "destination_only" or key == "accommodation" and nights == 0
        price = assumptions.get(unit_key)
        # A number without an explicit basis is not admissible even for tool callers.
        has_basis = bool(str(assumptions.get("basis", "")).strip())
        amount = 0.0 if excluded else (
            float((Decimal(str(price)) * Decimal(str(quantity))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))
            if price is not None and quantity is not None and has_basis else None
        )
        lines.append({
            "category": key, "label": label, "unit_price": None if excluded else price,
            "quantity": quantity, "unit": unit, "amount": amount,
            "status": "excluded" if excluded else "user_estimate" if amount is not None else "pending",
            "basis": "不计入本次预算" if excluded else assumptions.get("basis", "") if amount is not None else "缺少参考单价或计算条件",
            "source": "user_input" if amount is not None and not excluded else None,
        })
    pending = sum(row["amount"] is None for row in lines)
    subtotal = round(sum(row["amount"] or 0 for row in lines), 2)
    values = {row["category"]: row["amount"] for row in lines}
    transport = (round(values["round_trip"] + values["local_transport"], 2)
                 if values["round_trip"] is not None and values["local_transport"] is not None else None)
    return {
        "total_budget": total_budget, "estimated_total": None if pending else subtotal,
        "entered_subtotal": subtotal, "pending_count": pending,
        "completeness": "incomplete" if pending else "user_estimate",
        "transport": transport, **{k: values[k] for k in ("accommodation", "food", "activities", "contingency")},
        "line_items": lines, "currency": "CNY",
        "note": "按用户填写的参考单价×人数/天数/间夜计算。未取得供应商报价；待查询不等于0元，总预算是上限，不是预计消费。",
    }


def ground_itinerary(itinerary: dict, state: dict) -> dict:
    """Overwrite model-created prices/verification claims with server evidence."""
    plan = copy.deepcopy(itinerary)
    external = state.get("external_data", {})
    plan["budget"] = external.get("budget") or calculate_budget(
        state["budget"], state["travel_days"], state.get("travelers", 1),
        state.get("budget_scope"), state.get("rooms"), state.get("nights"), state.get("cost_assumptions"),
    )
    online = external.get("online_places", {})
    records = {r["name"]: r for r in online.get("attractions", [])}
    for day in plan.get("days", []):
        day["daily_cost"] = None
        for activity in day.get("activities", []):
            record = records.get(activity.get("title"))
            activity.update({
                "estimated_cost": None, "data_status": "unavailable",
                "transport": "路线、班次及通勤时长待查询",
                "source_url": record["source_url"] if record else None,
                "location": record["address"] if record else "具体地址待地图核实",
            })
            if record:
                activity["data_status"] = "knowledge_base"
    plan["evidence"] = {k: external[k] for k in ("online_places", "weather", "transport") if k in external}
    plan["trip_context"] = {k: state.get(k) for k in (
        "origin", "destination", "travel_days", "travelers", "start_date",
        "budget_scope", "transport_mode", "accommodation_level", "rooms", "nights",
    )}
    plan["data_notes"] = [
        "活动介绍和停留时长属于模型建议，未经官方核实；具体地址、交通、价格不能据此直接预订。",
        "酒店候选来自地图记录，未核实档次、实时库存和房价；没有查询到的费用保持待查询。",
        "Reviewer只做程序规则检查，分数不代表地点、报价或营业信息准确率。",
    ]
    plan["sources"] = []
    for document in state.get("retrieved_documents", []):
        m = document.get("metadata", {})
        plan["sources"].append({"title": m.get("category", "旅行资料"), "source": m.get("source", "本地知识库"),
                                "score": document.get("score"), "freshness": "静态资料，内容更新时间未经核实"})
    for name, data in plan["evidence"].items():
        if data.get("available") and data.get("source_url"):
            plan["sources"].append({
                "title": data.get("source", name), "source": data["source_url"],
                "retrieved_at": data.get("retrieved_at"),
                "content_updated_at": data.get("dataset_updated_at"),
                "freshness": "预报快照" if name == "weather" else "在线查询的地图记录，非实时报价",
            })
    return plan
