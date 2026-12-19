"""Threads API (Meta 공식 문서 기준).

게시: 컨테이너 생성 → 30초 대기(처리 시간) → 게시 → 링크 조회.
토큰: 60일짜리 장기 토큰. 24시간이 지난 토큰은 갱신 가능 → 매주 갱신해 R2 상태 파일에 보관.
"""
from __future__ import annotations

import time

import requests

BASE = "https://graph.threads.com/v1.0"


class ThreadsError(RuntimeError):
    pass


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        data = {"raw": r.text[:500]}
    if r.status_code >= 400 or "error" in data:
        raise ThreadsError(f"HTTP {r.status_code}: {data}")
    return data


def me(token: str) -> dict:
    return _check(requests.get(f"{BASE}/me", params={"fields": "id,username", "access_token": token}, timeout=30))


def publish_image(user_id: str, token: str, image_url: str, text: str, ai_label: bool = False) -> dict:
    data = {"media_type": "IMAGE", "image_url": image_url, "text": text, "access_token": token}
    if ai_label:  # Threads 'AI content' 표시(is_made_with_ai). 컨테이너를 만들 때 넣어야 한다.
        data["is_made_with_ai"] = "true"
    c = _check(requests.post(f"{BASE}/{user_id}/threads", timeout=60, data=data))
    cid = c["id"]
    # 처리 완료까지 기다린다 (문서 권장 약 30초). 최대 3분.
    for _ in range(12):
        time.sleep(15)
        st = _check(requests.get(f"{BASE}/{cid}", timeout=30,
                                 params={"fields": "status,error_message", "access_token": token}))
        if st.get("status") == "FINISHED":
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise ThreadsError(f"컨테이너 처리 실패: {st}")
    p = _check(requests.post(f"{BASE}/{user_id}/threads_publish", timeout=60,
                             data={"creation_id": cid, "access_token": token}))
    mid = p["id"]
    link = _check(requests.get(f"{BASE}/{mid}", timeout=30,
                               params={"fields": "permalink", "access_token": token}))
    return {"media_id": mid, "permalink": link.get("permalink", "")}


def refresh(token: str) -> dict:
    return _check(requests.get("https://graph.threads.com/refresh_access_token", timeout=30,
                               params={"grant_type": "th_refresh_token", "access_token": token}))


def recent_posts(user_id: str, token: str, limit: int = 100) -> list:
    """최근 게시물 목록(id, permalink, timestamp). 최대 limit 개."""
    out, url = [], f"{BASE}/{user_id}/threads"
    params = {"fields": "id,permalink,timestamp,media_type", "limit": 50, "access_token": token}
    while url and len(out) < limit:
        d = _check(requests.get(url, params=params, timeout=30))
        out += d.get("data", [])
        url, params = (d.get("paging") or {}).get("next"), None
    return out[:limit]


def post_insights(media_id: str, token: str) -> dict:
    """게시물 한 편의 조회·좋아요·답글 수. threads_manage_insights 권한이 필요하다."""
    d = _check(requests.get(f"{BASE}/{media_id}/insights", timeout=30,
                            params={"metric": "views,likes,replies,reposts", "access_token": token}))
    return {m["name"]: (m.get("values") or [{}])[0].get("value", m.get("total_value", {}).get("value", 0)) for m in d.get("data", [])}
