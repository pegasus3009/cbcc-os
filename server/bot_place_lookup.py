"""Read-only VIETMAP search explicitly requested by a verified Zalo bot owner."""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections import deque
from urllib.parse import urlencode
from urllib.request import urlopen

import chatbot_reply_policy
import localefmt

_API = "https://maps.vietmap.vn/api/"
_COMMAND = re.compile(r"^(?:@[^\n/]{1,80}\s+)?/g(?:a|ầ)n(?:\s+(.*))?$", re.I)
_NEAR = re.compile(r"\s+(?:gần|near)\s+", re.I)
_RADIUS_M = 2000
_RECENT_LOOKUPS: deque[float] = deque()


def _line(value, limit=180):
    return " ".join(re.sub(r"[\[\]<>]", "", value).split())[:limit] if isinstance(value, str) else ""


def _map_link(query):
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": query})


def _fetch(path, api_key, **params):
    url = _API + path + "?" + urlencode(dict(params, apikey=api_key))
    with urlopen(url, timeout=5) as response:
        return json.loads(response.read(512 * 1024))


def _rows(data):
    if not isinstance(data, list):
        raise ValueError("invalid search response")
    return [row for row in data if isinstance(row, dict)]


def _lookup(api_key, query, near):
    filters = {"text": query, "display_type": 1}
    anchor = ""
    if near:
        options = _rows(_fetch("search/v4", api_key, text=near, display_type=1))
        if not options or not options[0].get("ref_id"):
            return localefmt.chu("Em chưa tìm được mốc. Anh/chị thêm tên phường hoặc tỉnh/thành.",
                                "Landmark not found. Include its ward or city.") + "\n" + _map_link(f"{query} {near}")
        point = _fetch("place/v4", api_key, refid=options[0]["ref_id"])
        lat, lng = float(point["lat"]), float(point["lng"])
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("invalid map coordinate")
        center = f"{lat},{lng}"
        filters.update(focus=center, circle_center=center, circle_radius=_RADIUS_M, layers="POI")
        anchor = _line(options[0].get("display")) or near

    rows = _rows(_fetch("search/v4", api_key, **filters))
    heading = (localefmt.chu(f"Kết quả quanh {anchor} theo VIETMAP", f"VIETMAP results near {anchor}")
               if anchor else localefmt.chu("Kết quả tìm địa điểm theo VIETMAP", "VIETMAP place results"))
    results = []
    seen = set()
    for row in rows:
        name = _line(row.get("name"))
        address = _line(row.get("address"))
        label = _line(row.get("display")) or ", ".join(part for part in (name, address) if part)
        try:
            distance = float(row.get("distance"))
        except (TypeError, ValueError):
            distance = math.inf
        if not label or label.casefold() in seen or (anchor and not 0 <= distance <= _RADIUS_M / 1000):
            continue
        seen.add(label.casefold())
        line = f"{name} · {address}" if name and address and name != address else label
        if anchor:
            line += localefmt.chu(f" · {distance:g} km từ mốc tìm kiếm theo VIETMAP",
                                  f" · {distance:g} km from the landmark according to VIETMAP")
        results.append(f"{line}\n{_map_link(label)}")
        if len(results) == 5:
            break
    if not results:
        return localefmt.chu("Em chưa tìm thấy kết quả phù hợp trong dữ liệu VIETMAP.",
                            "VIETMAP returned no matching places.") + "\n" + _map_link(f"{query} {near}".strip())
    note = localefmt.chu("Giờ mở cửa và chỗ đậu ô tô chưa được xác minh.", "Hours and car parking are unverified.")
    return "\n\n".join([heading, *results, note])


async def reply(cfg, meta, channel, text):
    """Return a normal candidate reply after channel checks, or None for ordinary turns."""
    if channel != "zalo_personal" or meta.get("member_join") or meta.get("reaction"):
        return None
    if meta.get("chat_type") == "group" and not meta.get("mentioned"):
        return None
    match = _COMMAND.fullmatch(text.strip())
    if not match:
        return None
    role = chatbot_reply_policy.normalize_config(cfg.get("reply_policy"))
    if str(meta.get("user_id") or "") not in role["trainer_ids"]:
        return {"text": "", "files": [], "im_lang": True}

    raw = (match.group(1) or "").strip()
    if not raw or len(raw) > 240 or any(c in raw for c in "<>") or re.search(r"https?://|\b\d{9,}\b", raw, re.I):
        return {"text": localefmt.chu(
            "Chỉ nhập tên địa điểm công cộng. Dùng /gan <tên địa điểm> hoặc /gan <loại quán> gần <mốc, tỉnh/thành>.",
            "Enter public places only. Use /gan <place> or /gan <venue type> near <landmark, city>."), "files": []}
    query, *tail = _NEAR.split(raw, maxsplit=1)
    near = tail[0].strip() if tail else ""
    api_key = os.getenv("VIETMAP_API_KEY", "").strip()
    if not api_key:
        answer = localefmt.chu("Máy chủ chưa có khóa VIETMAP.", "The server has no VIETMAP key.") + "\n" + _map_link(raw)
        return {"text": answer, "files": []}

    now = time.monotonic()
    while _RECENT_LOOKUPS and now - _RECENT_LOOKUPS[0] >= 86400:
        _RECENT_LOOKUPS.popleft()
    if len(_RECENT_LOOKUPS) >= 20 or (_RECENT_LOOKUPS and now - _RECENT_LOOKUPS[-1] < 5):
        return {"text": localefmt.chu("Đã đến giới hạn tra bản đồ tạm thời.",
                                    "The map lookup limit has been reached.") + "\n" + _map_link(raw), "files": []}
    _RECENT_LOOKUPS.append(now)
    try:
        answer = await asyncio.to_thread(_lookup, api_key, query.strip(), near)
    except (OSError, ValueError, KeyError, TypeError):
        # Provider errors can contain a request URL with the services key.
        answer = localefmt.chu("Em chưa lấy được dữ liệu VIETMAP.", "VIETMAP is unavailable.") + "\n" + _map_link(raw)
    return {"text": answer, "files": []}
