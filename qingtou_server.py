from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from lxml import html
from starlette.background import BackgroundTask

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_FILE = BASE_DIR / "qingtou_templates" / "index.html"
STATE_DIR = BASE_DIR / "qingtou_data"
STATE_FILE = STATE_DIR / "user_state.json"
SOURCE_CONFIG_FILE = STATE_DIR / "source_catalog.json"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
HTTP_TIMEOUT = httpx.Timeout(20.0, connect=8.0)
INDEX_TTL = 20 * 60
DETAIL_TTL = 30 * 60
MAX_CONCURRENCY = 6
DEFAULT_PAGE_SIZE = 36
MAX_PAGE_SIZE = 120
STATE_LOCK = threading.Lock()
INDEX_LOCK = asyncio.Lock()

TOUXIANGYAN_CATEGORY_PATHS = [
    "/touxiang/qinglv/",
    "/touxiang/qinglv/zuihuo/",
    "/touxiang/qinglv/haokan/",
    "/touxiang/qinglv/zhenren/",
    "/touxiang/qinglv/douyin/",
    "/touxiang/qinglv/shouhui/",
    "/touxiang/qinglv/duyiwuer/",
    "/touxiang/qinglv/beiying/",
    "/touxiang/qinglv/chaozhuai/",
    "/touxiang/qinglv/weimei/",
    "/touxiang/qinglv/xiaoqingxin/",
    "/touxiang/qinglv/feizhuliu/",
    "/touxiang/qinglv/keai/",
    "/touxiang/qinglv/oumei/",
    "/touxiang/qinglv/heibai/",
    "/touxiang/qinglv/daizi/",
    "/touxiang/qinglv/gaoxiao/",
    "/touxiang/qinglv/gufeng/",
    "/touxiang/qinglv/yinanyinv/",
    "/touxiang/qinglv/mengwa/",
    "/touxiang/qinglv/gexing/",
    "/touxiang/qinglv/gaoling/",
    "/touxiang/qinglv/shishang/",
    "/touxiang/qinglv/yijing/",
    "/touxiang/qinglv/fugu/",
    "/touxiang/dongman/qinglv/",
]

SOURCE_CATALOG = [
    {
        "id": "itouxiang",
        "name": "爱头像",
        "category": "情侣头像",
        "kind": "album_site",
        "base_url": "https://www.itouxiang.com",
        "referer": "https://www.itouxiang.com/",
        "detail_mode": "itouxiang",
        "list_urls": [
            "https://www.itouxiang.com/touxiang/qinglv/"
        ] + [f"https://www.itouxiang.com/touxiang/qinglv/list_{page}.html" for page in range(2, 60)],
    },
    {
        "id": "tp52",
        "name": "52图片网",
        "category": "情侣头像",
        "kind": "album_site",
        "base_url": "https://www.52tp.cn",
        "referer": "https://www.52tp.cn/",
        "detail_mode": "tp52",
        "list_urls": [
            "https://www.52tp.cn/touxiang/qinglv/"
        ] + [f"https://www.52tp.cn/touxiang/qinglv/list_{page}.html" for page in range(2, 41)],
    },
    {
        "id": "tuxiangyan",
        "name": "头像库",
        "category": "情侣头像",
        "kind": "album_site",
        "base_url": "https://www.tuxiangyan.com",
        "referer": "https://www.tuxiangyan.com/",
        "detail_mode": "tuxiangyan",
        "list_urls": [f"https://www.tuxiangyan.com{path}" for path in TOUXIANGYAN_CATEGORY_PATHS],
    },
    {
        "id": "duitang",
        "name": "堆糖专辑",
        "category": "情侣专辑",
        "kind": "board",
        "base_url": "https://www.duitang.com",
        "referer": "https://www.duitang.com/",
        "detail_mode": "board",
        "list_urls": ["https://www.duitang.com/album/?id=83107393"],
    },
    {
        "id": "huaban",
        "name": "花瓣画板",
        "category": "情侣专辑",
        "kind": "board",
        "base_url": "https://huaban.com",
        "referer": "https://huaban.com/",
        "detail_mode": "board",
        "list_urls": ["https://huaban.com/boards/95408126"],
    },
]

INDEX_CACHE: dict[str, Any] = {
    "expires_at": 0.0,
    "generated_at": "",
    "albums": [],
    "album_map": {},
    "sources": [],
    "categories": [],
}
DETAIL_CACHE: dict[str, dict[str, Any]] = {}

app = FastAPI(title="情头聚合站")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def default_source_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": "itouxiang",
            "name": "爱头像",
            "category": "情侣头像",
            "kind": "album_site",
            "base_url": "https://www.itouxiang.com",
            "referer": "https://www.itouxiang.com/",
            "detail_mode": "itouxiang",
            "list_urls": [
                "https://www.itouxiang.com/touxiang/qinglv/"
            ] + [f"https://www.itouxiang.com/touxiang/qinglv/list_{page}.html" for page in range(2, 60)],
        },
        {
            "id": "tp52",
            "name": "52图片网",
            "category": "情侣头像",
            "kind": "album_site",
            "base_url": "https://www.52tp.cn",
            "referer": "https://www.52tp.cn/",
            "detail_mode": "tp52",
            "list_urls": [
                "https://www.52tp.cn/touxiang/qinglv/"
            ] + [f"https://www.52tp.cn/touxiang/qinglv/list_{page}.html" for page in range(2, 41)],
        },
        {
            "id": "tuxiangyan",
            "name": "头像眼",
            "category": "情侣头像",
            "kind": "album_site",
            "base_url": "https://www.tuxiangyan.com",
            "referer": "https://www.tuxiangyan.com/",
            "detail_mode": "tuxiangyan",
            "list_urls": [f"https://www.tuxiangyan.com{path}" for path in TOUXIANGYAN_CATEGORY_PATHS],
        },
        {
            "id": "duitang",
            "name": "堆糖专辑",
            "category": "情侣专辑",
            "kind": "board",
            "base_url": "https://www.duitang.com",
            "referer": "https://www.duitang.com/",
            "detail_mode": "board",
            "list_urls": ["https://www.duitang.com/album/?id=83107393"],
        },
        {
            "id": "huaban",
            "name": "花瓣画板",
            "category": "情侣专辑",
            "kind": "board",
            "base_url": "https://huaban.com",
            "referer": "https://huaban.com/",
            "detail_mode": "board",
            "list_urls": ["https://huaban.com/boards/95408126"],
        },
    ]


def ensure_source_catalog_file() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if SOURCE_CONFIG_FILE.exists():
        return
    with SOURCE_CONFIG_FILE.open("w", encoding="utf-8") as handle:
        json.dump(default_source_catalog(), handle, ensure_ascii=False, indent=2)


def load_source_catalog() -> list[dict[str, Any]]:
    ensure_source_catalog_file()
    try:
        with SOURCE_CONFIG_FILE.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, list) and payload:
            return payload
    except Exception:
        pass
    catalog = default_source_catalog()
    with SOURCE_CONFIG_FILE.open("w", encoding="utf-8") as handle:
        json.dump(catalog, handle, ensure_ascii=False, indent=2)
    return catalog


def now_ts() -> float:
    return time.time()


def clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip(" \n\r\t-|_")


def normalized_text(value: str | None) -> str:
    return re.sub(r"\s+", "", value or "").lower()


def absolute_url(base_url: str, value: str | None) -> str:
    if not value:
        return ""
    if value.startswith("//"):
        return "https:" + value
    return urllib.parse.urljoin(base_url, value)


def pick_first(values: list[str]) -> str:
    for value in values:
        if clean_text(value):
            return clean_text(value)
    return ""


def dedupe_strings(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = clean_text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def guess_extension(url: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    match = re.search(r"\.(jpg|jpeg|png|webp|gif|bmp)$", path)
    return f".{match.group(1)}" if match else ".jpg"


def build_proxy_url(url: str, referer: str = "") -> str:
    params = {"url": url}
    if referer:
        params["referer"] = referer
    return "/api/image?" + urllib.parse.urlencode(params)


def build_download_url(url: str, filename: str = "", referer: str = "") -> str:
    params = {"url": url}
    if filename:
        params["filename"] = filename
    if referer:
        params["referer"] = referer
    return "/api/download?" + urllib.parse.urlencode(params)


def make_album_id(source_id: str, detail_url: str) -> str:
    digest = hashlib.sha1(f"{source_id}:{detail_url}".encode("utf-8")).hexdigest()[:16]
    return f"{source_id}-{digest}"


def extract_date(text: str) -> str:
    match = re.search(r"(20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2})", text)
    if not match:
        return ""
    return match.group(1).replace("年", "-").replace("月", "-").replace("日", "")


def usable_image(url: str) -> bool:
    if not url:
        return False
    lowered = url.lower()
    if lowered.startswith("data:"):
        return False
    blocked = ("logo", "avatar", "icon", "sprite", "lazy.gif", "placeholder")
    if any(part in lowered for part in blocked):
        return False
    if any(domain in lowered for domain in ("img.itouxiang.com", "p.ssl.qhimg.com", "img.tuxiangyan.com", "img3.doubanio.com", "hbimg.huabanimg.com")):
        return True
    return bool(re.search(r"\.(jpg|jpeg|png|webp|gif|bmp)(?:$|\?)", lowered))


def extract_meta(doc: html.HtmlElement) -> dict[str, str]:
    return {
        "title": pick_first(doc.xpath("//h1/text()") + doc.xpath("//title/text()") + doc.xpath('//meta[@property="og:title"]/@content')),
        "desc": pick_first(doc.xpath('//meta[@name="description"]/@content') + doc.xpath('//meta[@property="og:description"]/@content')),
        "image": pick_first(doc.xpath('//meta[@property="og:image"]/@content') + doc.xpath('//meta[@name="twitter:image"]/@content')),
    }


def base_album(source: dict[str, Any], detail_url: str, title: str) -> dict[str, Any]:
    return {
        "id": make_album_id(source["id"], detail_url),
        "source_id": source["id"],
        "source_name": source["name"],
        "category": source["category"],
        "title": clean_text(title),
        "summary": "",
        "tags": ["情侣", source["name"]],
        "detail_url": detail_url,
        "remote_cover": "",
        "images_raw": [],
        "image_count": 0,
        "published_at": "",
        "referer": source["referer"],
    }


def serialize_album(album: dict[str, Any]) -> dict[str, Any]:
    cover_url = ""
    download_url = ""
    if album.get("remote_cover"):
        cover_url = build_proxy_url(album["remote_cover"], album.get("referer", ""))
        download_url = build_download_url(
            album["remote_cover"],
            filename=f"{album['title']}-cover{guess_extension(album['remote_cover'])}",
            referer=album.get("referer", ""),
        )
    return {
        "id": album["id"],
        "source_id": album["source_id"],
        "source_name": album["source_name"],
        "title": album["title"],
        "summary": album.get("summary", ""),
        "category": album.get("category", "情侣头像"),
        "tags": album.get("tags", []),
        "detail_url": album["detail_url"],
        "cover_url": cover_url,
        "download_url": download_url,
        "album_download_url": f"/api/albums/{album['id']}/download.zip",
        "image_count": album.get("image_count", 0),
        "published_at": album.get("published_at", ""),
    }


def cleanup_summary(value: str, title: str) -> str:
    summary = clean_text(value)
    if not summary:
        return ""
    if normalized_text(summary) == normalized_text(title):
        return ""
    return summary


def extract_listing_cover(anchor: html.HtmlElement, page_url: str) -> str:
    raw = pick_first(
        anchor.xpath(".//img/@data-original")
        + anchor.xpath(".//img/@data-src")
        + anchor.xpath(".//img/@src")
    )
    cover = absolute_url(page_url, raw)
    return cover if usable_image(cover) else ""


def parse_listing_page(page_url: str, text: str, source: dict[str, Any]) -> list[dict[str, Any]]:
    doc = html.fromstring(text)
    albums: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for anchor in doc.xpath('//a[@href]'):
        href = absolute_url(page_url, anchor.get("href"))
        if not re.search(r"/touxiang/\d+\.html$", href):
            continue
        if href in seen_urls:
            continue

        title = clean_text(
            anchor.get("title")
            or pick_first(anchor.xpath(".//img/@alt"))
            or "".join(anchor.xpath(".//text()"))
        )
        if len(title) < 4:
            continue

        seen_urls.add(href)
        album = base_album(source, href, title)
        album["remote_cover"] = extract_listing_cover(anchor, page_url)
        parent_summary = pick_first(
            anchor.xpath("./ancestor::li[1]//p/text()")
            + anchor.xpath("./ancestor::article[1]//p/text()")
            + anchor.xpath("./ancestor::div[1]//p/text()")
        )
        album["summary"] = cleanup_summary(parent_summary, title)
        album["published_at"] = extract_date(" ".join(anchor.xpath("./ancestor::*[position()<=2]//text()")))
        albums.append(album)

    return albums


def parse_board_page(page_url: str, text: str, source: dict[str, Any]) -> dict[str, Any]:
    doc = html.fromstring(text)
    meta = extract_meta(doc)
    title = meta["title"] or source["name"]
    album = base_album(source, page_url, title)
    album["summary"] = cleanup_summary(meta["desc"], title)
    album["published_at"] = extract_date(text)
    images: list[str] = []
    for value in doc.xpath("//img/@data-src") + doc.xpath("//img/@data-original") + doc.xpath("//img/@src"):
        url = absolute_url(page_url, value)
        if usable_image(url):
            images.append(url)
    images = dedupe_strings(images)[:120]
    album["images_raw"] = images
    album["image_count"] = len(images)
    album["remote_cover"] = images[0] if images else absolute_url(page_url, meta["image"])
    album["tags"] = dedupe_strings(["情侣", "专辑", source["name"], title])[:8]
    return album


def extract_itouxiang_images(doc: html.HtmlElement, page_url: str, title: str) -> list[str]:
    images: list[str] = []
    started = False
    title_key = normalized_text(title)[:10]
    for img in doc.xpath("//img[@data-src or @src]"):
        src = img.get("data-src") or img.get("data-original") or img.get("src")
        url = absolute_url(page_url, src)
        if not usable_image(url):
            continue
        alt = clean_text(img.get("alt"))
        alt_key = normalized_text(alt)
        if alt_key and title_key and title_key in alt_key:
            started = True
            images.append(url)
            continue
        if started:
            if alt and title_key not in alt_key:
                break
            images.append(url)
    return dedupe_strings(images)


def extract_tp52_images(doc: html.HtmlElement, page_url: str) -> list[str]:
    images: list[str] = []
    started = False
    for img in doc.xpath("//img[@src]"):
        src = img.get("src")
        url = absolute_url(page_url, src)
        if not usable_image(url):
            continue
        alt = clean_text(img.get("alt") or img.get("title"))
        if alt and re.search(r"\[图\d+\]", alt):
            started = True
            images.append(url)
            continue
        if started:
            if alt and not re.search(r"\[图\d+\]", alt):
                break
            images.append(url)
    return dedupe_strings(images)


def extract_tuxiangyan_images(doc: html.HtmlElement, page_url: str) -> list[str]:
    images: list[str] = []
    started = False
    for img in doc.xpath("//img[@src or @data-src]"):
        src = img.get("data-src") or img.get("src")
        url = absolute_url(page_url, src)
        if "img.tuxiangyan.com/uploads/allimg/" not in url:
            continue
        alt = clean_text(img.get("alt"))
        title_attr = clean_text(img.get("title"))
        if not usable_image(url):
            continue
        if not alt and not title_attr:
            started = True
            images.append(url)
            continue
        if started:
            break
    return dedupe_strings(images)


def parse_detail_page(page_url: str, text: str, source: dict[str, Any]) -> dict[str, Any]:
    if source["kind"] == "board":
        return parse_board_page(page_url, text, source)

    doc = html.fromstring(text)
    meta = extract_meta(doc)
    title = pick_first(doc.xpath("//h1/text()")) or meta["title"] or source["name"]
    album = base_album(source, page_url, title)
    album["summary"] = cleanup_summary(meta["desc"], title)
    album["published_at"] = extract_date(text)
    tag_candidates = doc.xpath('//a[contains(@href, "qinglv")]/text()') + doc.xpath('//a[contains(@href, "tag")]/text()')
    album["tags"] = dedupe_strings(["情侣", source["name"]] + tag_candidates)[:10]

    detail_mode = source["detail_mode"]
    if detail_mode == "itouxiang":
        images = extract_itouxiang_images(doc, page_url, title)
    elif detail_mode == "tp52":
        images = extract_tp52_images(doc, page_url)
    elif detail_mode == "tuxiangyan":
        images = extract_tuxiangyan_images(doc, page_url)
    else:
        images = []

    if not images:
        fallback_images = []
        for value in doc.xpath("//img/@data-src") + doc.xpath("//img/@data-original") + doc.xpath("//img/@src"):
            url = absolute_url(page_url, value)
            if usable_image(url):
                fallback_images.append(url)
        images = dedupe_strings(fallback_images)

    album["images_raw"] = images[:60]
    album["image_count"] = len(album["images_raw"])
    album["remote_cover"] = album["images_raw"][0] if album["images_raw"] else absolute_url(page_url, meta["image"])
    return album


async def fetch_text(client: httpx.AsyncClient, url: str, referer: str = "") -> str:
    headers = dict(DEFAULT_HEADERS)
    if referer:
        headers["Referer"] = referer
    response = await client.get(url, headers=headers)
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text


async def fetch_bytes(client: httpx.AsyncClient, url: str, referer: str = "") -> bytes:
    headers = dict(DEFAULT_HEADERS)
    if referer:
        headers["Referer"] = referer
    response = await client.get(url, headers=headers)
    response.raise_for_status()
    return response.content


async def fetch_listing_page(client: httpx.AsyncClient, source: dict[str, Any], page_url: str) -> list[dict[str, Any]]:
    try:
        text = await fetch_text(client, page_url, source["referer"])
    except Exception:
        return []
    if source["kind"] == "board":
        return [parse_board_page(page_url, text, source)]
    return parse_listing_page(page_url, text, source)


def merge_albums(albums: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for album in albums:
        current = merged.get(album["id"])
        if not current:
            merged[album["id"]] = album
            continue
        if not current.get("summary") and album.get("summary"):
            current["summary"] = album["summary"]
        if not current.get("remote_cover") and album.get("remote_cover"):
            current["remote_cover"] = album["remote_cover"]
        if album.get("published_at") and not current.get("published_at"):
            current["published_at"] = album["published_at"]
        current["tags"] = dedupe_strings(current.get("tags", []) + album.get("tags", []))
    result = list(merged.values())
    result.sort(key=lambda item: (item.get("published_at", ""), item["title"]), reverse=True)
    return result


async def build_index() -> dict[str, Any]:
    source_catalog = load_source_catalog()
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    tasks = []
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        for source in source_catalog:
            for url in source["list_urls"]:
                async def worker(source_item: dict[str, Any] = source, page_url: str = url) -> list[dict[str, Any]]:
                    async with semaphore:
                        return await fetch_listing_page(client, source_item, page_url)
                tasks.append(worker())

        results = await asyncio.gather(*tasks, return_exceptions=True)

    albums: list[dict[str, Any]] = []
    for result in results:
        if isinstance(result, Exception):
            continue
        albums.extend(result)

    merged = merge_albums(albums)
    album_map = {album["id"]: album for album in merged}
    sources = [
        {
            "id": source["id"],
            "name": source["name"],
            "category": source["category"],
            "count": sum(1 for album in merged if album["source_id"] == source["id"]),
        }
        for source in source_catalog
    ]
    categories = sorted({album["category"] for album in merged})
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "albums": merged,
        "album_map": album_map,
        "sources": sources,
        "categories": categories,
    }


def ensure_state_file() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if STATE_FILE.exists():
        return
    with STATE_FILE.open("w", encoding="utf-8") as handle:
        json.dump({"favorites": [], "collections": []}, handle, ensure_ascii=False, indent=2)


async def get_index(force: bool = False) -> dict[str, Any]:
    if not force and INDEX_CACHE["expires_at"] > now_ts():
        return INDEX_CACHE

    async with INDEX_LOCK:
        if not force and INDEX_CACHE["expires_at"] > now_ts():
            return INDEX_CACHE
        fresh = await build_index()
        if fresh["albums"]:
            INDEX_CACHE.update(fresh)
            INDEX_CACHE["expires_at"] = now_ts() + INDEX_TTL
            return INDEX_CACHE

        INDEX_CACHE.update(fresh)
        INDEX_CACHE["expires_at"] = now_ts() + 60
        return INDEX_CACHE


def load_state() -> dict[str, Any]:
    ensure_state_file()
    with STATE_LOCK:
        with STATE_FILE.open("r", encoding="utf-8") as handle:
            state = json.load(handle)
    state.setdefault("favorites", [])
    state.setdefault("collections", [])
    return state


def save_state(state: dict[str, Any]) -> dict[str, Any]:
    ensure_state_file()
    with STATE_LOCK:
        with STATE_FILE.open("w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
    return state


def serialize_state(index: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    valid_ids = set(index["album_map"].keys())
    collections = []
    for collection in state["collections"]:
        item_ids = [item_id for item_id in collection.get("item_ids", []) if item_id in valid_ids]
        collections.append(
            {
                "id": collection["id"],
                "name": collection["name"],
                "item_ids": item_ids,
                "count": len(item_ids),
            }
        )
    favorites = [item_id for item_id in state["favorites"] if item_id in valid_ids]
    return {"favorites": favorites, "collections": collections}


def find_collection(state: dict[str, Any], collection_id: str) -> dict[str, Any] | None:
    for collection in state["collections"]:
        if collection["id"] == collection_id:
            return collection
    return None


def slugify_name(name: str) -> str:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return f"collection-{digest}"


async def resolve_album_detail(album_id: str) -> dict[str, Any]:
    cache_entry = DETAIL_CACHE.get(album_id)
    if cache_entry and cache_entry["expires_at"] > now_ts():
        return cache_entry["detail"]

    index = await get_index()
    album = index["album_map"].get(album_id)
    if not album:
        raise HTTPException(status_code=404, detail="未找到相册")

    detail = dict(album)
    if not detail.get("images_raw"):
        source = next(item for item in load_source_catalog() if item["id"] == detail["source_id"])
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
            text = await fetch_text(client, detail["detail_url"], source["referer"])
        detail = parse_detail_page(detail["detail_url"], text, source)
        detail["id"] = album["id"]
        detail["source_id"] = album["source_id"]
        detail["source_name"] = album["source_name"]
        detail["category"] = album["category"]
    DETAIL_CACHE[album_id] = {
        "expires_at": now_ts() + DETAIL_TTL,
        "detail": detail,
    }
    return detail


def serialize_detail(detail: dict[str, Any]) -> dict[str, Any]:
    payload = serialize_album(detail)
    payload["images"] = [
        {
            "url": build_proxy_url(image_url, detail.get("referer", "")),
            "filename": f"{detail['title']}-{index + 1}{guess_extension(image_url)}",
            "download_url": build_download_url(
                image_url,
                filename=f"{detail['title']}-{index + 1}{guess_extension(image_url)}",
                referer=detail.get("referer", ""),
            ),
        }
        for index, image_url in enumerate(detail.get("images_raw", []))
    ]
    payload["summary"] = detail.get("summary", "")
    payload["tags"] = detail.get("tags", [])
    payload["image_count"] = len(detail.get("images_raw", []))
    payload["album_download_url"] = f"/api/albums/{detail['id']}/download.zip"
    return payload


def album_matches_filters(
    album: dict[str, Any],
    state: dict[str, Any],
    query: str,
    source_id: str,
    category: str,
    view: str,
    collection_id: str,
) -> bool:
    if source_id != "all" and album["source_id"] != source_id:
        return False
    if category != "all" and album["category"] != category:
        return False
    if view == "favorites" and album["id"] not in state.get("favorites", []):
        return False
    if view == "collection":
        collection = find_collection(state, collection_id)
        if not collection or album["id"] not in collection.get("item_ids", []):
            return False
    if not query:
        return True
    haystack = " ".join(
        [
            album.get("title", ""),
            album.get("summary", ""),
            album.get("source_name", ""),
            album.get("category", ""),
            *album.get("tags", []),
        ]
    ).lower()
    return query.lower() in haystack


def filter_albums(
    index: dict[str, Any],
    state: dict[str, Any],
    query: str,
    source_id: str,
    category: str,
    view: str,
    collection_id: str,
    sort: str = "default",
) -> list[dict[str, Any]]:
    filtered = [
        album
        for album in index["albums"]
        if album_matches_filters(album, state, query, source_id, category, view, collection_id)
    ]
    if sort == "title":
        filtered.sort(key=lambda item: (item.get("title", ""), item.get("source_name", "")))
    elif sort == "source":
        filtered.sort(key=lambda item: (item.get("source_name", ""), item.get("title", "")))
    return filtered


def paginate_albums(albums: list[dict[str, Any]], page: int, page_size: int) -> dict[str, Any]:
    safe_page = max(page, 1)
    safe_size = max(1, min(page_size, MAX_PAGE_SIZE))
    start = (safe_page - 1) * safe_size
    end = start + safe_size
    total = len(albums)
    return {
        "items": albums[start:end],
        "page": safe_page,
        "page_size": safe_size,
        "total": total,
        "has_more": end < total,
    }


def collect_bundle_album_ids(
    index: dict[str, Any],
    state: dict[str, Any],
    album_ids_text: str,
    query: str,
    source_id: str,
    category: str,
    view: str,
    collection_id: str,
) -> list[str]:
    if album_ids_text:
        ids = [item for item in album_ids_text.split(",") if item and item in index["album_map"]]
        return ids
    return [
        album["id"]
        for album in filter_albums(index, state, query, source_id, category, view, collection_id)
    ]


async def create_zip_response(entries: list[dict[str, str]], archive_name: str) -> FileResponse:
    if not entries:
        raise HTTPException(status_code=400, detail="没有可下载的图片")

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
    temp_path = temp_file.name
    temp_file.close()

    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as zip_handle:
            for entry in entries:
                try:
                    content = await fetch_bytes(client, entry["url"], entry.get("referer", ""))
                except Exception:
                    continue
                zip_handle.writestr(entry["path"], content)

    def cleanup() -> None:
        if os.path.exists(temp_path):
            os.remove(temp_path)

    return FileResponse(
        temp_path,
        media_type="application/zip",
        filename=archive_name,
        background=BackgroundTask(cleanup),
    )


@app.on_event("startup")
async def warm_index() -> None:
    ensure_source_catalog_file()
    ensure_state_file()
    asyncio.create_task(get_index())


@app.get("/")
async def home() -> FileResponse:
    return FileResponse(TEMPLATE_FILE)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    index = await get_index()
    return {"ok": True, "generated_at": index["generated_at"], "album_count": len(index["albums"])}


@app.get("/api/bootstrap")
async def bootstrap(refresh: int = Query(default=0)) -> dict[str, Any]:
    index = await get_index(force=bool(refresh))
    state = load_state()
    return {
        "generated_at": index["generated_at"],
        "album_total": len(index["albums"]),
        "sources": index["sources"],
        "categories": index["categories"],
        "state": serialize_state(index, state),
        "page_size": DEFAULT_PAGE_SIZE,
    }


@app.get("/api/albums")
async def albums(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    query: str = Query(default=""),
    source_id: str = Query(default="all"),
    category: str = Query(default="all"),
    view: str = Query(default="all"),
    collection_id: str = Query(default=""),
    sort: str = Query(default="default"),
) -> dict[str, Any]:
    index = await get_index()
    state = load_state()
    filtered = filter_albums(index, state, query, source_id, category, view, collection_id, sort)
    paged = paginate_albums(filtered, page, page_size)
    return {
        "items": [serialize_album(album) for album in paged["items"]],
        "page": paged["page"],
        "page_size": paged["page_size"],
        "total": paged["total"],
        "has_more": paged["has_more"],
        "generated_at": index["generated_at"],
        "album_total": len(index["albums"]),
    }


@app.get("/api/albums/{album_id}")
async def album_detail(album_id: str) -> dict[str, Any]:
    detail = await resolve_album_detail(album_id)
    return serialize_detail(detail)


@app.get("/api/albums/{album_id}/download.zip")
async def album_download(album_id: str) -> FileResponse:
    detail = await resolve_album_detail(album_id)
    entries = [
        {
            "url": image_url,
            "referer": detail.get("referer", ""),
            "path": f"{detail['title']}/{index + 1:02d}{guess_extension(image_url)}",
        }
        for index, image_url in enumerate(detail.get("images_raw", []))
    ]
    return await create_zip_response(entries, f"{detail['title']}.zip")


@app.get("/api/download-bundle")
async def download_bundle(
    album_ids: str = Query(default=""),
    query: str = Query(default=""),
    source_id: str = Query(default="all"),
    category: str = Query(default="all"),
    view: str = Query(default="all"),
    collection_id: str = Query(default=""),
) -> FileResponse:
    index = await get_index()
    state = load_state()
    selected_ids = collect_bundle_album_ids(index, state, album_ids, query, source_id, category, view, collection_id)
    if not selected_ids:
        raise HTTPException(status_code=400, detail="当前筛选下没有可下载内容")

    entries: list[dict[str, str]] = []
    for album_id in selected_ids:
        detail = await resolve_album_detail(album_id)
        for image_index, image_url in enumerate(detail.get("images_raw", [])):
            entries.append(
                {
                    "url": image_url,
                    "referer": detail.get("referer", ""),
                    "path": f"{detail['title']}/{image_index + 1:02d}{guess_extension(image_url)}",
                }
            )
    archive_name = f"情头批量下载-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return await create_zip_response(entries, archive_name)


@app.get("/api/image")
async def proxy_image(url: str = Query(...), referer: str = Query(default="")) -> Response:
    headers = dict(DEFAULT_HEADERS)
    if referer:
        headers["Referer"] = referer
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(url, headers=headers)
    response.raise_for_status()
    return Response(
        content=response.content,
        media_type=response.headers.get("content-type", "image/jpeg"),
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/download")
async def download_image(
    url: str = Query(...),
    filename: str = Query(default="qingtou.jpg"),
    referer: str = Query(default=""),
) -> Response:
    headers = dict(DEFAULT_HEADERS)
    if referer:
        headers["Referer"] = referer
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(url, headers=headers)
    response.raise_for_status()
    safe_name = urllib.parse.quote(filename.encode("utf-8"))
    return Response(
        content=response.content,
        media_type=response.headers.get("content-type", "application/octet-stream"),
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}",
            "Cache-Control": "no-store",
        },
    )


@app.put("/api/favorites/{album_id}")
async def add_favorite(album_id: str) -> dict[str, Any]:
    index = await get_index()
    if album_id not in index["album_map"]:
        raise HTTPException(status_code=404, detail="未找到相册")
    state = load_state()
    if album_id not in state["favorites"]:
        state["favorites"].append(album_id)
    save_state(state)
    return serialize_state(index, state)


@app.delete("/api/favorites/{album_id}")
async def remove_favorite(album_id: str) -> dict[str, Any]:
    index = await get_index()
    state = load_state()
    state["favorites"] = [item for item in state["favorites"] if item != album_id]
    save_state(state)
    return serialize_state(index, state)


@app.post("/api/collections")
async def create_collection(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    name = clean_text(payload.get("name"))
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="分类名称至少 2 个字")
    index = await get_index()
    state = load_state()
    state["collections"].append(
        {
            "id": slugify_name(name + str(time.time())),
            "name": name,
            "item_ids": [],
        }
    )
    save_state(state)
    return serialize_state(index, state)


@app.put("/api/collections/{collection_id}")
async def rename_collection(collection_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    name = clean_text(payload.get("name"))
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="分类名称至少 2 个字")
    index = await get_index()
    state = load_state()
    collection = find_collection(state, collection_id)
    if not collection:
        raise HTTPException(status_code=404, detail="分类不存在")
    collection["name"] = name
    save_state(state)
    return serialize_state(index, state)


@app.delete("/api/collections/{collection_id}")
async def delete_collection(collection_id: str) -> dict[str, Any]:
    index = await get_index()
    state = load_state()
    state["collections"] = [item for item in state["collections"] if item["id"] != collection_id]
    save_state(state)
    return serialize_state(index, state)


@app.put("/api/collections/{collection_id}/items/{album_id}")
async def add_collection_item(collection_id: str, album_id: str) -> dict[str, Any]:
    index = await get_index()
    if album_id not in index["album_map"]:
        raise HTTPException(status_code=404, detail="未找到相册")
    state = load_state()
    collection = find_collection(state, collection_id)
    if not collection:
        raise HTTPException(status_code=404, detail="分类不存在")
    if album_id not in collection["item_ids"]:
        collection["item_ids"].append(album_id)
    save_state(state)
    return serialize_state(index, state)


@app.delete("/api/collections/{collection_id}/items/{album_id}")
async def remove_collection_item(collection_id: str, album_id: str) -> dict[str, Any]:
    index = await get_index()
    state = load_state()
    collection = find_collection(state, collection_id)
    if not collection:
        raise HTTPException(status_code=404, detail="分类不存在")
    collection["item_ids"] = [item for item in collection["item_ids"] if item != album_id]
    save_state(state)
    return serialize_state(index, state)


if __name__ == "__main__":
    port = int(os.getenv("QINGTOU_PORT", "8010"))
    host = os.getenv("QINGTOU_HOST", "0.0.0.0")
    uvicorn.run("qingtou_server:app", host=host, port=port, reload=False)
