"""구글 드라이브 읽기 전용: 여행 원본 사진 목록, 기준 그림 내려받기.

서비스 계정(읽기 전용)을 씁니다. 드라이브의 '01.원본 사진' 폴더와 기준 그림 폴더를
서비스 계정 이메일에 '뷰어'로 공유해 두면 됩니다. 원본은 절대 수정·삭제하지 않습니다.
"""
from __future__ import annotations

import io
import json
import os

from .planner import parse_city_folder

IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")  # 아이폰 HEIC 도 받음


def _sa_info(raw: str) -> dict:
    """비밀값 칸에 바깥 따옴표째 붙여 넣어도 읽히게, 따옴표를 벗기고 JSON 으로 읽는다."""
    t = raw.strip()
    for q in ("\'\'\'", '"""', "'", '"'):
        if len(t) >= 2 * len(q) and t.startswith(q) and t.endswith(q):
            t = t[len(q):-len(q)].strip()
            break
    if not t.startswith("{"):
        raise ValueError("GOOGLE_SA_JSON 값이 { 로 시작하지 않습니다. 서비스 계정 JSON 파일 내용 전체를 넣어 주세요.")
    return json.loads(t)


def _service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    info = _sa_info(os.environ["GOOGLE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _list(svc, q: str) -> list[dict]:
    out, token = [], None
    while True:
        r = svc.files().list(q=q, fields="nextPageToken, files(id, name, mimeType, size)",
                             pageSize=1000, pageToken=token,
                             supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        out += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            return out


def travel_photos(root_folder: str) -> list[dict]:
    """01.원본 사진 → 도시 폴더 → 사진. [{id, name, city, year}]"""
    svc = _service()
    folders = _list(svc, f"'{root_folder}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false")
    photos = []
    for f in folders:
        city, year = parse_city_folder(f["name"])
        todo, depth = [f["id"]], 0
        while todo and depth < 4:  # 도시 폴더 안의 날짜별 하위 폴더(예: LONDON/2006_0701)까지 본다
            nxt = []
            for fid in todo:
                for p in _list(svc, f"'{fid}' in parents and trashed=false"):
                    if p.get("mimeType") == "application/vnd.google-apps.folder":
                        nxt.append(p["id"])
                    elif p.get("mimeType") in IMAGE_TYPES:
                        photos.append({"id": p["id"], "name": p["name"], "city": city, "year": year, "folder": fid})
            todo, depth = nxt, depth + 1
    return photos


def download(file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload
    svc = _service()
    req = svc.files().get_media(fileId=file_id, supportsAllDrives=True)
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    return to_jpeg_if_heic(buf.getvalue())


def to_jpeg_if_heic(data: bytes) -> bytes:
    """아이폰 HEIC 사진은 JPEG 로 바꿔 돌려준다(그림·방향 판정이 모두 JPEG 로 동작). 그 밖의 형식은 그대로."""
    if data[4:12] not in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypmsf1", b"ftyphevc", b"ftypheim", b"ftypheis"):
        return data
    import pillow_heif
    from PIL import Image, ImageOps
    pillow_heif.register_heif_opener()
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    out = io.BytesIO()
    im.save(out, "JPEG", quality=92)
    return out.getvalue()
