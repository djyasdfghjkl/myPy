"""腾讯视频 v.qq.com 观看工具"""
import os
import re
import sys
import time
import urllib.parse
import json
import asyncio
import threading
import hashlib
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from html import unescape as html_unescape
from html.parser import HTMLParser

import httpx
from fastapi import FastAPI, Query, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from scrapling.engines._browsers._stealth import StealthySession
import uvicorn

BASE_URL = 'https://v.qq.com'
API_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': f'{BASE_URL}/',
}
EPISODE_API = 'https://pbaccess.video.qq.com/trpc.videosearch.search_cgi.http/load_playsource_list_info'
OFFICIAL_SEARCH_SOURCES = (
    {
        'name': '央视网',
        'kind': 'cctv',
        'search_url': 'https://search.cctv.com/search.php?qtext={keyword}',
    },
)
EXTERNAL_OPEN_DOMAINS = {
    'tv.cctv.com': '央视网',
    'www.cnxgct.com': '外部网页',
    'cnxgct.com': '外部网页',
    'xiannidongman.com': '外部网页',
    'bf.woaimoon.com': '外部网页',
    'www.ccyy12.cc': '外部网页',
    'ccyy12.cc': '外部网页',
    '88dm.tv': '樱花动漫',
    'www.88dm.tv': '樱花动漫',
    '211dm.com': '211动漫',
    'www.211dm.com': '211动漫',
    'web.qg50.com': '路漫漫',
    'dm84.tv': '动漫巴士',
    'www.dm84.tv': '动漫巴士',
    'clicli.pro': 'clicli',
    'www.clicli.pro': 'clicli',
    'dick.xfani.com': '稀饭动漫',
    'mgnacg.com': '橘子动漫',
    'www.mgnacg.com': '橘子动漫',
    'yinghua.us': '樱花动漫2',
    'www.yinghua.us': '樱花动漫2',
}
COMMUNITY_EXTERNAL_SOURCES = (
    {'name': '樱花动漫', 'url': 'https://88dm.tv/', 'search_template': 'https://88dm.tv/search?keyword={keyword}'},
    {'name': '211动漫', 'url': 'https://cn.211dm.com/', 'search_template': 'https://cn.211dm.com/search/-------------.html?wd={keyword}'},
    {'name': '路漫漫', 'url': 'https://web.qg50.com/', 'search_template': 'https://web.qg50.com/search?keyword={keyword}'},
    {'name': '动漫巴士', 'url': 'https://dm84.tv/', 'search_template': 'https://dm84.tv/search?keyword={keyword}'},
    {'name': 'clicli', 'url': 'https://www.clicli.pro/', 'search_template': 'https://www.clicli.pro/search?keyword={keyword}'},
    {'name': '稀饭动漫', 'url': 'https://xifan.moe/', 'search_template': 'https://xifan.moe/search?keyword={keyword}'},
    {'name': '橘子动漫', 'url': 'https://www.mgnacg.com/', 'search_template': 'https://www.mgnacg.com/search/-------------/?wd={keyword}'},
    {'name': '樱花动漫2', 'url': 'https://yinghua.us/', 'search_template': 'https://yinghua.us/search?keyword={keyword}'},
)
AGGREGATED_SOURCES = (
    {
        'key': 'dyttzy',
        'name': '电影天堂资源',
        'kind': 'maccms',
        'api_url': 'http://caiji.dyttzyapi.com/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'rycj',
        'name': '如意资源',
        'kind': 'maccms',
        'api_url': 'http://cj.rycjapi.com/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'bfzy',
        'name': '暴风资源',
        'kind': 'maccms',
        'api_url': 'https://bfzyapi.com/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'iqiyi',
        'name': '量子资源',
        'kind': 'maccms',
        'api_url': 'https://iqiyizyapi.com/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'xiaomaomi',
        'name': '小猫咪资源',
        'kind': 'maccms',
        'api_url': 'https://zy.xiaomaomi.cc/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'lzi',
        'name': '量子LZ资源',
        'kind': 'maccms',
        'api_url': 'https://cj.lziapi.com/api.php/provide/vod/',
        'enabled': True,
    },
    {
        'key': 'yfsp',
        'name': '爱壹帆',
        'kind': 'yfsp',
        'base_url': 'https://www.yfsp.tv',
        'upload_api': 'https://upload.yfsp.tv',
        'rank_api': 'https://rankv21.yfsp.tv',
        'enabled': False,
    },
)
C, T = {}, {}
C_LOCK = threading.Lock()

# ===== VIP Cookie 配置 =====
COOKIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qqv_cookies.txt')
VIP_COOKIES = {}
VIP_ENABLED = False


def load_vip_cookies():
    """从文件加载 VIP Cookie"""
    global VIP_COOKIES, VIP_ENABLED
    VIP_COOKIES = {}
    VIP_ENABLED = False
    if not os.path.exists(COOKIES_FILE):
        print(f"[cookies] 未找到 Cookie 文件 {COOKIES_FILE}，仅支持试看")
        return

    try:
        with open(COOKIES_FILE, 'r', encoding='utf-8') as f:
            content = f.read().strip()
        if not content:
            print(f"[cookies] Cookie 文件为空")
            return

        # 支持 JSON 格式和 key=value 格式
        if content.startswith('{'):
            VIP_COOKIES = json.loads(content)
        else:
            # key=value; key=value 格式（跳过 # 开头的注释行）
            for line in content.split('\n'):
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                for pair in line.split(';'):
                    pair = pair.strip()
                    if '=' in pair:
                        k, v = pair.split('=', 1)
                        VIP_COOKIES[k.strip()] = v.strip()

        # 转换为 Cookie 字符串
        cookie_str = '; '.join(f'{k}={v}' for k, v in VIP_COOKIES.items())
        VIP_COOKIES['_raw'] = cookie_str
        VIP_ENABLED = bool(VIP_COOKIES) and len(VIP_COOKIES) > 1
        print(f"[cookies] 已加载 {len(VIP_COOKIES)-1} 个 Cookie，VIP={VIP_ENABLED}")
    except Exception as e:
        print(f"[cookies] 加载失败: {e}")


load_vip_cookies()
MEDIA_CACHE_DIR = os.path.join(tempfile.gettempdir(), 'qqv_media_cache')
os.makedirs(MEDIA_CACHE_DIR, exist_ok=True)


def cg(k):
    with C_LOCK:
        return C.get(k) if k in T and time.time() < T[k] else None


def cs(k, v, ttl=300):
    with C_LOCK:
        C[k] = v
        T[k] = time.time() + ttl


def cc():
    with C_LOCK:
        return len(C)


def build_proxy_url(target_url: str, referer: str = '') -> str:
    query = {'url': target_url}
    if referer:
        query['ref'] = referer
    return f'/api/proxy?{urllib.parse.urlencode(query)}'


def rewrite_m3u8_manifest(content: str, source_url: str, referer: str = '') -> str:
    def rewrite_uri_attr(match: re.Match) -> str:
        raw_url = match.group(1)
        absolute_url = urllib.parse.urljoin(source_url, raw_url)
        return f'URI="{build_proxy_url(absolute_url, referer)}"'

    lines = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append(line)
            continue
        if stripped.startswith('#'):
            lines.append(re.sub(r'URI="([^"]+)"', rewrite_uri_attr, line))
            continue
        absolute_url = urllib.parse.urljoin(source_url, stripped)
        lines.append(build_proxy_url(absolute_url, referer))
    return '\n'.join(lines)


def is_m3u8_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    path = parsed.path.lower()
    return path.endswith('.m3u8') or '.m3u8' in path


def media_cache_path(url: str) -> str:
    digest = hashlib.sha1(url.encode('utf-8')).hexdigest()
    return os.path.join(MEDIA_CACHE_DIR, f'{digest}.mp4')


def read_file_range(path: str, start: int, end: int) -> bytes:
    with open(path, 'rb') as f:
        f.seek(start)
        return f.read(end - start + 1)


def normalize_image_url(url: str) -> str:
    if not url:
        return ''
    if url.startswith('//'):
        return 'https:' + url
    return url


def clean_search_title(text: str) -> str:
    text = re.sub(r'\s+', ' ', (text or '').replace('\u200b', '')).strip()
    text = text.strip(' -_·|')
    return text


def looks_like_bad_search_title(title: str) -> bool:
    if not title or len(title) < 2 or len(title) > 120:
        return True
    if title.count('?') >= 2 or '\x7f' in title:
        return True
    if re.match(r'^\d{4}-\d{2}-\d{2}', title):
        return True
    bad_fragments = (
        '热播榜', '实时热度', 'VIP', '首播', '全部', '短视频', '用户',
        '相关短视频', '相关影视', '侵权投诉', '广告设置', '去创作',
    )
    return any(fragment in title for fragment in bad_fragments)


def looks_like_clip_title(title: str) -> bool:
    title = clean_search_title(title)
    clip_fragments = (
        '预告', '高光', '片段', '花絮', '彩蛋', '速看', '解说', '剪辑',
        '抢先看', '幕后', '特辑', '资讯', '直播', '停播',
    )
    return any(fragment in title for fragment in clip_fragments)


def parse_duration_seconds(value) -> float:
    if value in (None, ''):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds or 0))
    if seconds <= 0:
        return ''
    minute, sec = divmod(seconds, 60)
    hour, minute = divmod(minute, 60)
    if hour:
        return f'{hour}:{minute:02d}:{sec:02d}'
    return f'{minute}:{sec:02d}'


def parse_range_header(range_header: str, total_size: int) -> tuple[int, int] | None:
    if not range_header or not total_size:
        return None
    match = re.match(r'bytes=(\d*)-(\d*)$', range_header.strip())
    if not match:
        return None

    start_text, end_text = match.groups()
    if not start_text and not end_text:
        return None

    if start_text:
        start = int(start_text)
        end = int(end_text) if end_text else total_size - 1
    else:
        suffix = int(end_text)
        if suffix <= 0:
            return None
        start = max(total_size - suffix, 0)
        end = total_size - 1

    if start >= total_size:
        return None
    return start, min(end, total_size - 1)


class SearchHTMLParser(HTMLParser):
    """Extract rendered Tencent search cards from Vue HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.cards = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        node = {'tag': tag, 'attrs': attr, 'text': [], 'children': []}
        if self.stack:
            self.stack[-1]['children'].append(node)
        self.stack.append(node)

        params = attr.get('dt-params', '')
        if not params or not any(key in params for key in ('cid=', 'box_cid=', 'vid=')):
            return

        decoded = html_unescape(params)
        query = dict(urllib.parse.parse_qsl(decoded, keep_blank_values=True))
        cid = query.get('cid')
        if not cid and query.get('box_type') == 'cid' and query.get('search_rslt_type_big') == 'album':
            cid = query.get('box_cid') or query.get('box_tid')
        vid = query.get('vid')
        if cid or vid:
            self.cards.append({'node': node, 'cid': cid, 'vid': vid, 'params': query})

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]['text'].append(data)

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()


def node_text(node: dict) -> str:
    parts = []

    def collect(current):
        parts.extend(current.get('text', []))
        for child in current.get('children', []):
            collect(child)

    collect(node)
    return clean_search_title(''.join(parts))


def first_image_from_node(node: dict) -> str:
    if node.get('tag') == 'img':
        attrs = node.get('attrs', {})
        return normalize_image_url(attrs.get('src') or attrs.get('data-src') or '')
    for child in node.get('children', []):
        found = first_image_from_node(child)
        if found:
            return found
    return ''


def title_from_search_node(node: dict) -> str:
    candidates = []

    def collect(current):
        attrs = current.get('attrs', {})
        title_attr = clean_search_title(attrs.get('title', ''))
        if title_attr:
            candidates.append(title_attr)

        class_name = attrs.get('class', '')
        text = node_text(current)
        if text and any(
            key in class_name
            for key in ('summary-title', 'info-title', 'info__title', 'title')
        ):
            candidates.append(text)

        for child in current.get('children', []):
            collect(child)

    collect(node)
    candidates.append(node_text(node))

    for candidate in candidates:
        candidate = clean_search_title(candidate)
        if not looks_like_bad_search_title(candidate):
            return candidate
    return ''


def extract_search_results_from_html(rendered_html: str) -> list:
    if not rendered_html:
        return []

    parser = SearchHTMLParser()
    try:
        parser.feed(rendered_html)
    except Exception as e:
        print(f"[search_parse] html parser error: {e}")

    formatted = []
    seen = set()
    for card in parser.cards:
        cover_id = card.get('cid') or ''
        vid = card.get('vid') or ''
        item_id = cover_id or vid
        if not item_id or item_id in seen:
            continue

        title = title_from_search_node(card['node'])
        if looks_like_bad_search_title(title):
            continue

        seen.add(item_id)
        if cover_id:
            formatted.append({
                'title': title,
                'url': f'{BASE_URL}/x/cover/{cover_id}.html',
                'id': cover_id,
                'type': 'cover',
                'cover_id': cover_id,
                'thumbnail': first_image_from_node(card['node']),
            })
        else:
            formatted.append({
                'title': title,
                'url': f'{BASE_URL}/x/page/{vid}.html',
                'id': vid,
                'type': 'video',
                'vid': vid,
                'thumbnail': first_image_from_node(card['node']),
            })

    return formatted


def normalize_link_search_results(items: list) -> list:
    formatted = []
    seen = set()
    for item in items:
        href = item.get('href', '')
        title = clean_search_title(item.get('title', ''))
        if not title or looks_like_bad_search_title(title) or looks_like_clip_title(title) or not href or href in seen:
            continue
        seen.add(href)
        ids = re.findall(r'/([a-zA-Z0-9]{10,20})(?:\.html)?', href)
        if not ids:
            continue
        eid = ids[-1]
        entry = {'title': title, 'url': href, 'id': eid, 'thumbnail': normalize_image_url(item.get('thumbnail', ''))}
        if '/x/cover/' in href:
            entry['type'] = 'cover'
            entry['cover_id'] = eid
        else:
            entry['type'] = 'video'
            entry['vid'] = eid
        formatted.append(entry)
    return formatted


def merge_search_results(keyword: str, *groups: list) -> list:
    merged = []
    seen = set()
    for group in groups:
        for item in group or []:
            item_id = item.get('cover_id') or item.get('vid') or item.get('id') or item.get('url')
            title = clean_search_title(item.get('title', ''))
            if not item_id or item_id in seen or looks_like_bad_search_title(title):
                continue
            if item.get('type') != 'cover' and looks_like_clip_title(title):
                continue
            copied = dict(item)
            copied['title'] = title
            seen.add(item_id)
            merged.append(copied)

    keyword = clean_search_title(keyword).lower()

    def score(item):
        title = item.get('title', '').lower()
        is_cover = item.get('type') == 'cover'
        contains_keyword = bool(keyword and keyword in title)
        starts_keyword = bool(keyword and title.startswith(keyword))
        return (
            0 if starts_keyword else 1,
            0 if contains_keyword else 1,
            0 if is_cover else 1,
            len(title),
        )

    sorted_results = sorted(merged, key=score)
    cover_results = [item for item in sorted_results if item.get('type') == 'cover']
    if cover_results:
        return cover_results
    return sorted_results


def extract_cctv_search_results(html: str) -> list:
    results = []
    seen = set()
    for match in re.finditer(
        r'<a[^>]+href=["\'](https?://tv\.cctv\.com/[^"\']+)["\'][^>]*>(.*?)</a>',
        html,
        re.I | re.S,
    ):
        url = html_unescape(match.group(1)).strip()
        title = clean_search_title(re.sub(r'<[^>]+>', '', html_unescape(match.group(2))))
        if not title or title in {'查看详情》', '官网链接》'}:
            continue
        if url in seen:
            continue
        seen.add(url)
        results.append({
            'title': title,
            'url': url.replace('http://', 'https://', 1),
            'id': url,
            'type': 'external',
            'source': 'cctv',
            'source_name': '央视网',
            'play_mode': 'external',
            'thumbnail': '',
        })
    return results


def search_cctv_sync(keyword: str) -> list:
    cache_key = f'search_cctv_{keyword}'
    if (cached := cg(cache_key)):
        return cached

    url = OFFICIAL_SEARCH_SOURCES[0]['search_url'].format(keyword=urllib.parse.quote(keyword))
    headers = dict(API_HEADERS)
    headers['Referer'] = 'https://search.cctv.com/'
    try:
        r = httpx.get(url, headers=headers, timeout=15, follow_redirects=True)
        if r.status_code == 200:
            results = extract_cctv_search_results(r.text)[:20]
            cs(cache_key, results, 600)
            return results
    except Exception as e:
        print(f"[cctv_search] {keyword} failed: {e}")
    cs(cache_key, [], 120)
    return []


def normalize_remote_url(url: str, base_url: str = '') -> str:
    url = (url or '').strip()
    if not url:
        return ''
    if url.startswith('//'):
        return 'https:' + url
    if url.startswith('/'):
        return urllib.parse.urljoin(base_url, url)
    return url


def aggregate_result_id(source_key: str, value: str) -> str:
    raw = f'{source_key}:{value}'
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]


def parse_maccms_env_sources() -> list:
    raw = os.environ.get('QQV_MACCMS_SOURCES', '').strip()
    if not raw:
        return []
    sources = []
    for index, chunk in enumerate(raw.split(','), 1):
        chunk = chunk.strip()
        if not chunk:
            continue
        if '|' in chunk:
            name, api_url = chunk.split('|', 1)
        else:
            name, api_url = f'MacCMS{index}', chunk
        api_url = api_url.strip().rstrip('/')
        if api_url.startswith('http://') or api_url.startswith('https://'):
            sources.append({
                'key': f'maccms_{index}',
                'name': name.strip() or f'MacCMS{index}',
                'kind': 'maccms',
                'api_url': api_url,
            })
    return sources


def playable_sources() -> list:
    configured = list(AGGREGATED_SOURCES) + parse_maccms_env_sources()
    return [source for source in configured if source.get('enabled', True)]


def build_yfsp_episodes(play_list) -> list:
    episodes = []
    for index, episode in enumerate(play_list or []):
        if not isinstance(episode, dict):
            continue
        key = episode.get('key') or ''
        if not key:
            continue
        episodes.append({
            'id': f'agg:yfsp:{key}',
            'title': episode.get('name') or f'第{index + 1}集',
            'play_key': key,
            'source': 'aggregate',
            'source_key': 'yfsp',
            'source_name': '爱壹帆',
        })
    return episodes


def search_yfsp_sync(keyword: str, source: dict) -> list:
    cache_key = f'agg_yfsp_search_{keyword}'
    if (cached := cg(cache_key)):
        return cached

    encoded = urllib.parse.quote(keyword)
    url = f'{source["rank_api"]}/v3/list/briefsearch?cinema=1&tags={encoded}&page=1&size=30&orderby=0&desc=0'
    headers = dict(API_HEADERS)
    headers.update({
        'Referer': f'{source["base_url"]}/',
        'Origin': source['base_url'],
    })
    results = []
    try:
        r = httpx.get(url, headers=headers, timeout=15, follow_redirects=True)
        r.raise_for_status()
        data = r.json()
        items = (
            data.get('data', {})
            .get('info', [{}])[0]
            .get('result', [])
        )
        for item in items:
            title = clean_search_title(item.get('title') or '')
            play_list = (item.get('languagesPlayList') or {}).get('playList') or []
            episodes = build_yfsp_episodes(play_list)
            if not title or not episodes:
                continue
            first_key = episodes[0]['play_key']
            summary_parts = [
                part for part in (
                    item.get('atypeName'),
                    item.get('regional'),
                    item.get('lang'),
                    f'评分 {item.get("score")}' if item.get('score') else '',
                    f'{len(episodes)}集' if len(episodes) > 1 else '',
                ) if part
            ]
            results.append({
                'title': title,
                'url': f'{source["base_url"]}/watch?v={first_key}',
                'id': f'agg:yfsp:{first_key}',
                'type': 'aggregate',
                'source': 'aggregate',
                'source_key': 'yfsp',
                'source_name': source['name'],
                'play_mode': 'aggregate',
                'play_id': first_key,
                'thumbnail': normalize_remote_url(item.get('imgPath') or '', source['base_url']),
                'summary': ' / '.join(summary_parts),
                'episodes': episodes,
                'episode_count': len(episodes),
            })
    except Exception as e:
        print(f"[agg_yfsp] {keyword} failed: {e}")

    cs(cache_key, results[:30], 600 if results else 120)
    return results[:30]


def resolve_yfsp_play_sync(play_key: str, source: dict) -> dict:
    cache_key = f'agg_yfsp_play_{play_key}'
    if (cached := cg(cache_key)):
        return cached

    headers = dict(API_HEADERS)
    headers.update({
        'Referer': f'{source["base_url"]}/',
        'Origin': source['base_url'],
    })
    url = f'{source["upload_api"]}/api/video/MasterPlayList?id={urllib.parse.quote(play_key)}'
    try:
        r = httpx.get(url, headers=headers, timeout=20, follow_redirects=True)
        r.raise_for_status()
        urls = [
            line.strip()
            for line in r.text.splitlines()
            if line.strip().startswith(('http://', 'https://'))
        ]
        play_url = urls[-1] if urls else ''
        if not play_url:
            return {}
        result = {
            'vid': f'agg:yfsp:{play_key}',
            'title': play_key,
            'playable': True,
            'play_url': play_url,
            'proxy_url': build_proxy_url(play_url, source['base_url']),
            'source': 'aggregate',
            'source_name': source['name'],
            'source_key': 'yfsp',
        }
        cs(cache_key, result, 600)
        return result
    except Exception as e:
        print(f"[agg_yfsp_play] {play_key} failed: {e}")
        return {}


def split_maccms_play_from(vod_play_from: str) -> list:
    return [part.strip() for part in (vod_play_from or '').split('$$$')]


def split_maccms_play_url(vod_play_url: str) -> list:
    groups = []
    for group in (vod_play_url or '').split('$$$'):
        episodes = []
        for item in group.split('#'):
            item = item.strip()
            if not item:
                continue
            if '$' in item:
                title, url = item.split('$', 1)
            else:
                title, url = f'第{len(episodes) + 1}集', item
            url = url.strip()
            if url.startswith(('http://', 'https://')):
                episodes.append({'title': clean_search_title(title) or f'第{len(episodes) + 1}集', 'url': url})
        groups.append(episodes)
    return groups


def normalize_maccms_detail(vod: dict, source: dict) -> dict:
    groups = split_maccms_play_url(vod.get('vod_play_url') or '')
    play_from = split_maccms_play_from(vod.get('vod_play_from') or '')
    episodes = []
    for group_index, group in enumerate(groups):
        line_name = play_from[group_index] if group_index < len(play_from) else f'线路{group_index + 1}'
        for ep_index, episode in enumerate(group):
            play_url = episode.get('url', '')
            if not play_url:
                continue
            vod_id = str(vod.get('vod_id') or '')
            episodes.append({
                'id': f'agg:{source["key"]}:{vod_id}:{urllib.parse.quote(play_url, safe="")}',
                'title': episode.get('title') or f'第{ep_index + 1}集',
                'line': line_name,
                'play_url': play_url,
                'referer': urllib.parse.urlparse(source['api_url']).scheme + '://' + urllib.parse.urlparse(source['api_url']).netloc + '/',
                'source': 'aggregate',
                'source_key': source['key'],
                'source_name': source['name'],
            })

    return {
        'title': clean_search_title(vod.get('vod_name') or ''),
        'thumbnail': normalize_remote_url(vod.get('vod_pic') or '', source.get('api_url', '')),
        'summary': ' / '.join(part for part in (
            vod.get('type_name'),
            vod.get('vod_area'),
            vod.get('vod_year'),
            vod.get('vod_remarks'),
        ) if part),
        'episodes': episodes,
    }


def fetch_maccms_detail_sync(source: dict, vod_id: str) -> dict:
    cache_key = f'agg_maccms_detail_{source["key"]}_{vod_id}'
    if (cached := cg(cache_key)):
        return cached
    try:
        r = httpx.get(source['api_url'], params={'ac': 'detail', 'ids': vod_id}, headers=API_HEADERS, timeout=15, follow_redirects=True)
        r.raise_for_status()
        items = r.json().get('list') or []
        if not items:
            return {}
        detail = normalize_maccms_detail(items[0], source)
        cs(cache_key, detail, 600)
        return detail
    except Exception as e:
        print(f"[agg_maccms_detail] {source['name']} {vod_id} failed: {e}")
        return {}


def search_maccms_sync(keyword: str, source: dict) -> list:
    cache_key = f'agg_maccms_search_{source["key"]}_{keyword}'
    if (cached := cg(cache_key)):
        return cached
    results = []
    try:
        r = httpx.get(
            source['api_url'],
            params={'ac': 'detail', 'wd': keyword},
            headers=API_HEADERS,
            timeout=15,
            follow_redirects=True,
        )
        r.raise_for_status()
        for vod in (r.json().get('list') or [])[:20]:
            vod_id = str(vod.get('vod_id') or '')
            detail = normalize_maccms_detail(vod, source)
            if not detail['episodes'] and vod_id:
                detail = fetch_maccms_detail_sync(source, vod_id)
            if not vod_id or not detail or not detail.get('episodes'):
                continue
            episodes = detail['episodes']
            results.append({
                'title': detail.get('title') or clean_search_title(vod.get('vod_name') or ''),
                'url': '',
                'id': episodes[0]['id'],
                'type': 'aggregate',
                'source': 'aggregate',
                'source_key': source['key'],
                'source_name': source['name'],
                'play_mode': 'aggregate',
                'play_id': vod_id,
                'thumbnail': detail.get('thumbnail', ''),
                'summary': detail.get('summary', ''),
                'episodes': episodes,
                'episode_count': len(episodes),
            })
    except Exception as e:
        print(f"[agg_maccms_search] {source['name']} {keyword} failed: {e}")

    cs(cache_key, results[:20], 600 if results else 120)
    return results[:20]


def search_aggregate_source_sync(keyword: str, source: dict) -> list:
    if source.get('kind') == 'yfsp':
        return search_yfsp_sync(keyword, source)
    if source.get('kind') == 'maccms':
        return search_maccms_sync(keyword, source)
    return []


async def search_aggregate_sources(keyword: str) -> list:
    loop = asyncio.get_running_loop()
    tasks = [
        loop.run_in_executor(None, search_aggregate_source_sync, keyword, source)
        for source in playable_sources()
    ]
    if not tasks:
        return []
    groups = await asyncio.gather(*tasks, return_exceptions=True)
    results = []
    seen = set()
    for group in groups:
        if isinstance(group, Exception):
            print(f"[agg_search] failed: {group}")
            continue
        for item in group or []:
            key = (item.get('source_key'), item.get('title'), item.get('play_id'))
            if key in seen:
                continue
            seen.add(key)
            results.append(item)
    return results[:60]


def resolve_aggregate_play_sync(source_key: str, play_id: str = '', play_url: str = '') -> dict:
    source = next((item for item in playable_sources() if item.get('key') == source_key), None)
    if not source:
        return {}
    if source.get('kind') == 'yfsp' and play_id:
        return resolve_yfsp_play_sync(play_id, source)
    if source.get('kind') == 'maccms' and play_url:
        referer = urllib.parse.urlparse(source['api_url']).scheme + '://' + urllib.parse.urlparse(source['api_url']).netloc + '/'
        return {
            'vid': f'agg:{source_key}:{aggregate_result_id(source_key, play_url)}',
            'title': play_id or source['name'],
            'playable': True,
            'play_url': play_url,
            'proxy_url': build_proxy_url(play_url, referer),
            'source': 'aggregate',
            'source_name': source['name'],
            'source_key': source_key,
        }
    return {}


def community_external_entries(keyword: str) -> list:
    keyword = clean_search_title(keyword)
    if not keyword:
        return []
    entries = []
    encoded_keyword = urllib.parse.quote(keyword)
    for source in COMMUNITY_EXTERNAL_SOURCES:
        url = source.get('search_template', source['url']).format(keyword=encoded_keyword)
        entries.append({
            'title': f'在{source["name"]}搜索：{keyword}',
            'url': url,
            'id': f'community:{source["name"]}:{keyword}',
            'type': 'external',
            'source': 'community',
            'source_name': source['name'],
            'play_mode': 'external',
            'thumbnail': '',
            'search_keyword': keyword,
        })
    return entries


async def search_all_sources(keyword: str) -> list:
    qq_results, aggregate_results = await asyncio.gather(
        search_videos(keyword),
        search_aggregate_sources(keyword),
    )
    aggregate_results = [
        item for item in (aggregate_results or [])
        if item.get('source_key') not in {'yfsp'}
    ]
    qq_results = []
    return aggregate_results + qq_results


def known_external_source(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower()
    return EXTERNAL_OPEN_DOMAINS.get(host, '')


def episode_sort_key(episode: dict) -> tuple:
    title = clean_search_title(episode.get('title', ''))
    match = re.search(r'\d+', title)
    if match:
        return (0, int(match.group(0)), title)
    return (1, 10_000, title)


def normalize_episode_item(item: dict) -> dict:
    vid = item.get('id') or item.get('vid') or ''
    title = clean_search_title(item.get('title') or item.get('video_subtitle') or vid)
    duration = parse_duration_seconds(item.get('duration'))
    if not vid or title == '...':
        return {}
    if looks_like_clip_title(title) or any(fragment in title for fragment in ('制作', '解读', '故事线')):
        return {}
    # Tencent sometimes appends the next trailer into the album list as a normal
    # episode number. Full episodes here are ~20 minutes; these tiny items are not.
    if duration and duration < 300:
        return {}
    return {
        'vid': vid,
        'title': title or vid,
        'duration': duration,
        'duration_text': format_duration(duration),
        'url': item.get('url') or f'{BASE_URL}/x/page/{vid}.html',
        'thumbnail': normalize_image_url(item.get('imgUrl') or item.get('img_url') or ''),
    }


def parse_episode_api_response(data: dict) -> tuple[list, int]:
    normal = data.get('data', {}).get('normalList', {})
    items = normal.get('itemList') or []
    if not items:
        return [], 0

    video_info = items[0].get('videoInfo') or {}
    sites = video_info.get('firstBlockSites') or []
    if not sites:
        return [], 0

    site = sites[0]
    raw_episodes = site.get('episodeInfoList') or []
    episodes = []
    for item in raw_episodes:
        episode = normalize_episode_item(item)
        if episode:
            episodes.append(episode)
    return episodes, int(site.get('totalEpisode') or 0)


def merge_episode_lists(*groups: list) -> list:
    by_vid = {}
    for group in groups:
        for episode in group or []:
            vid = episode.get('vid')
            if vid and vid not in by_vid:
                by_vid[vid] = episode
    return sorted(by_vid.values(), key=episode_sort_key)


def fetch_episode_api_page(cover_id: str, scene: int, page_num: int = 0) -> tuple[list, int]:
    payload = {
        'pageNum': page_num,
        'platform': 2,
        'site': 'qq',
        'appId': '10718',
        'dataType': 2,
        'id': cover_id,
        'scene': scene,
        'pageContext': '',
        'features': [],
        'themeType': '1',
    }
    headers = dict(API_HEADERS)
    headers.update({
        'Accept': 'application/json',
        'Content-Type': 'application/json',
        'Origin': BASE_URL,
        'Referer': f'{BASE_URL}/x/search/',
    })
    try:
        r = httpx.post(EPISODE_API, json=payload, headers=headers, timeout=20)
        if r.status_code == 200:
            return parse_episode_api_response(r.json())
    except Exception as e:
        print(f"[episode_api] {cover_id} scene={scene} page={page_num} failed: {e}")
    return [], 0


def fetch_episode_list_sync(cover_id: str) -> dict:
    """Fetch Tencent's search episode API and merge front/latest + middle pages."""
    head_tail, total = fetch_episode_api_page(cover_id, scene=8, page_num=0)
    if not total and not head_tail:
        return {}

    pages = [head_tail]
    # Scene 3 returns 10-episode windows. Fetch enough pages for long-running shows.
    max_pages = min(40, max(1, (total + 9) // 10 + 2))
    empty_pages = 0
    for page_num in range(max_pages):
        page, page_total = fetch_episode_api_page(cover_id, scene=3, page_num=page_num)
        total = max(total, page_total)
        if page:
            pages.append(page)
            empty_pages = 0
        else:
            empty_pages += 1
            if empty_pages >= 2:
                break

        merged_count = len(merge_episode_lists(*pages))
        if total and merged_count >= total - 1:
            break

    episodes = merge_episode_lists(*pages)
    return {
        'episodes': episodes,
        'vids': [episode['vid'] for episode in episodes],
        'total': max(total, len(episodes)),
        'title': '',
        'source': 'episode_api',
    } if episodes else {}


def parse_getinfo_response(text: str) -> dict:
    """解析 getinfo API 的响应"""
    if not text:
        return {}
    if 'QZOutputJson=' in text:
        json_str = text.split('QZOutputJson=', 1)[1].strip().rstrip(';')
    elif text.strip().startswith('{'):
        json_str = text.strip()
    else:
        return {}
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return {}
    if 'vl' not in data or 'vi' not in data['vl']:
        return {}
    vi = data['vl']['vi'][0]
    fn = vi.get('fn', '')
    fvkey = vi.get('fvkey', '')
    ti = vi.get('ti', '')
    duration = parse_duration_seconds(vi.get('td'))
    drm = vi.get('drm', 0)
    channel = vi.get('ch', 0)
    base_url = ''
    if 'ul' in vi and 'ui' in vi['ul']:
        base_url = vi['ul']['ui'][0].get('url', '')
    play_url = base_url + fn + '?vkey=' + fvkey if base_url and fn and fvkey else ''
    return {
        'title': ti,
        'fn': fn,
        'fvkey': fvkey,
        'base_url': base_url,
        'duration': duration,
        'duration_text': format_duration(duration),
        'drm': drm,
        'channel': channel,
        'restricted': bool(drm) or channel == -1,
        'play_url': play_url,
        'proxy_url': build_proxy_url(play_url) if play_url else '',
    }


def restricted_play_result(vid: str, info: dict) -> dict:
    duration = info.get('duration', 0)
    return {
        'vid': vid,
        'title': info.get('title', vid),
        'duration': duration,
        'duration_text': info.get('duration_text', format_duration(duration)),
        'drm': info.get('drm', 0),
        'channel': info.get('channel', 0),
        'restricted': True,
        'playable': False,
        'play_url': '',
        'proxy_url': '',
        'source': 'api',
        'error': '该集在未授权接口下只返回试看片段，无法获取完整播放地址',
    }


def get_play_info_sync(vid: str) -> dict:
    """同步获取视频播放信息（试看版）"""
    try:
        params = {
            'vids': vid,
            'platform': '101001',
            'charge': '0',
            'otype': 'json',
            'defn': 'shd',
        }
        r = httpx.get(
            'https://vv.video.qq.com/getinfo',
            params=params,
            headers=API_HEADERS,
            timeout=20,
        )
        if r.status_code == 200:
            return parse_getinfo_response(r.text)
    except Exception as e:
        print(f"[getinfo] {vid} failed: {e}")
    return {}


def get_vip_play_info_sync(vid: str) -> dict:
    """使用 VIP Cookie + 浏览器 fetch 获取播放地址（优先 VIP）"""

    # 步骤1: 如果有 VIP Cookie，先试 Cookie+httpx
    if VIP_ENABLED and VIP_COOKIES.get('_raw'):
        vip_headers = dict(API_HEADERS)
        vip_headers['Cookie'] = VIP_COOKIES['_raw']
        try:
            params = {'vids': vid, 'platform': '101001', 'charge': '0', 'otype': 'json', 'defn': 'shd'}
            r = httpx.get('https://vv.video.qq.com/getinfo', params=params, headers=vip_headers, timeout=20)
            if r.status_code == 200:
                raw = r.text
                if 'QZOutputJson=' in raw:
                    json_str = raw.split('QZOutputJson=', 1)[1].strip().rstrip(';')
                    data = json.loads(json_str)
                    preview = data.get('preview', -1)
                    s = data.get('s', '?')
                    print(f"[vip] {vid}: s={s}, preview={preview}")
                    if preview == 0 or preview == -1 or not preview:
                        info = parse_getinfo_response(raw)
                        if info.get('play_url'):
                            info['_source'] = 'vip_cookie'
                            print(f"[vip] {vid} Cookie 获取到完整地址 ✅")
                            return info
        except Exception as e:
            print(f"[vip_getinfo] {vid} failed: {e}")

    # 步骤2: 浏览器预热后重试 httpx（当前方法受限，暂时保留框架）
    try:
        pass
    except Exception as e:
        pass

    return {}


async def get_browser_play_info_async(vid: str) -> dict:
    """用浏览器 page.fetch() 获取播放地址（在浏览器线程内执行 fetch）"""
    result = ['']

    def _do_fetch(page):
        time.sleep(2)
        js = f"""
        async () => {{
            try {{
                const url = 'https://vv.video.qq.com/getinfo?vids={vid}&platform=101001&charge=0&otype=json&defn=shd';
                const resp = await fetch(url, {{credentials: 'include'}});
                return await resp.text();
            }} catch(e) {{ return null; }}
        }}
        """
        try:
            r = page.evaluate(js)
            if r:
                result[0] = r
        except Exception as e:
            print(f"[browser_fetch] evaluate error: {e}")

    html = await sf(
        f'https://v.qq.com/x/page/{vid}.html',
        wait_ms=500,
        timeout_ms=30000,
        disable_resources=True,
        page_action=_do_fetch,
    )

    text = result[0]
    if not text or 'QZOutputJson=' not in text:
        return {}

    json_str = text.split('QZOutputJson=', 1)[1].strip().rstrip(';')
    data = json.loads(json_str)
    preview = data.get('preview', -1)
    print(f"[browser_fetch] {vid}: preview={preview}, s={data.get('s','?')}")

    if 'vl' not in data or not data['vl'].get('vi'):
        return {}

    vi = data['vl']['vi'][0]
    fn = vi.get('fn', '')
    fvkey = vi.get('fvkey', '')
    base_url = vi.get('ul', {}).get('ui', [{}])[0].get('url', '')
    if not base_url or not fn or not fvkey:
        return {}

    play_url = base_url + fn + '?vkey=' + fvkey
    ti = vi.get('ti', vid)
    td = vi.get('td', 0)
    drm = vi.get('drm', 0)
    ch = vi.get('ch', 0)

    return {
        'title': ti,
        'fn': fn,
        'play_url': play_url,
        'proxy_url': build_proxy_url(play_url),
        'duration': parse_duration_seconds(td),
        'drm': drm,
        'channel': ch,
        '_source': 'browser_fetch',
        '_preview': preview,
        '_browser_result': bool(play_url),
    }


# ===== 持久浏览器 =====
_session_lock = threading.Lock()
_session = None
_session_ready = threading.Event()
_browser_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='qqv-browser')


def get_session():
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                _session = StealthySession(headless=True, solve_cloudflare=True)
                _session.__enter__()
    return _session


def close_session():
    global _session
    with _session_lock:
        if _session:
            try:
                _session.__exit__(None, None, None)
            except Exception:
                pass
            _session = None


def warm_session():
    """预热浏览器"""
    try:
        print("[预热] 启动持久浏览器...")
        session = get_session()
        session.fetch(
            f'{BASE_URL}/x/cover/mzc00200tkx0thd.html',
            solve_cloudflare=True,
            wait=800,
            timeout=45000,
            disable_resources=True,
        )
        print("[预热] 首次预热完成")
        print("[预热] ✅ 浏览器就绪")
    except Exception as e:
        print(f"[预热] warn: {e}")
    finally:
        _session_ready.set()


async def run_browser_task(fn):
    return await asyncio.get_running_loop().run_in_executor(_browser_executor, fn)


async def sf(url: str, wait_ms=1000, timeout_ms=None, page_action=None, disable_resources=False, network_idle=False, **kw) -> str:
    """使用持久 session 抓取页面"""

    def _f():
        session = get_session()
        options = dict(
            solve_cloudflare=True,
            wait=wait_ms,
            timeout=timeout_ms or 30000,
        )
        if disable_resources:
            options['disable_resources'] = True
        if network_idle:
            options['network_idle'] = True
        if page_action:
            options['page_action'] = page_action
        options.update(kw)
        try:
            res = session.fetch(url, **options)
            if res and res.status == 200 and res.body:
                return res.body.decode('utf-8', errors='replace')
        except Exception as e:
            print(f"[!] {str(e)[:120]}")
        return ''

    return await run_browser_task(_f)


async def search_videos(keyword: str) -> list:
    """搜索视频 - 从渲染后的 Vue HTML 提取结果卡片"""
    cache_key = f'search_{keyword}'
    if (cached := cg(cache_key)):
        return cached

    link_results = []
    dom_results = []
    rendered_html = ['']

    def extract_search(page):
        nonlocal link_results, dom_results
        time.sleep(2)
        try:
            rendered_html[0] = page.content()
        except Exception as e:
            print(f"[search_html] error: {e}")

        try:
            js = """
            () => {
                const links = [];
                const cards = [];
                const seenLinks = new Set();
                const seenCards = new Set();
                const clean = (text) => (text || '').replace(/\\u200b/g, '').replace(/\\s+/g, ' ').trim();
                const pickTitle = (root) => {
                    const titleNode = root.querySelector('[class*="summary-title"], [class*="info-title"], [class*="info__title"], [class*="title"]');
                    const title = clean((titleNode && (titleNode.getAttribute('title') || titleNode.textContent)) || '');
                    if (title) return title;
                    const titled = root.querySelector('[title]');
                    return clean((titled && titled.getAttribute('title')) || root.textContent || '');
                };
                const pickImage = (root) => {
                    const img = root.querySelector('img');
                    return img ? (img.currentSrc || img.src || img.getAttribute('data-src') || '') : '';
                };

                document.querySelectorAll('[dt-params]').forEach(el => {
                    const raw = el.getAttribute('dt-params') || '';
                    if (!raw.includes('cid=') && !raw.includes('box_cid=') && !raw.includes('vid=')) return;
                    const params = new URLSearchParams(raw.replace(/&amp;/g, '&'));
                    let cover_id = params.get('cid');
                    if (!cover_id && params.get('box_type') === 'cid' && params.get('search_rslt_type_big') === 'album') {
                        cover_id = params.get('box_cid') || params.get('box_tid');
                    }
                    const vid = params.get('vid');
                    const id = cover_id || vid;
                    if (!id || seenCards.has(id)) return;
                    seenCards.add(id);
                    const title = pickTitle(el);
                    if (!title) return;
                    cards.push({
                        title,
                        id,
                        type: cover_id ? 'cover' : 'video',
                        cover_id: cover_id || undefined,
                        vid: vid || undefined,
                        url: cover_id ? `https://v.qq.com/x/cover/${cover_id}.html` : `https://v.qq.com/x/page/${vid}.html`,
                        thumbnail: pickImage(el),
                    });
                });

                // 遍历所有 a 标签
                document.querySelectorAll('a').forEach(a => {
                    let href = a.href || '';
                    let text = (a.textContent || a.title || '').trim();
                    let img = a.querySelector('img');
                    let thumbnail = img ? (img.currentSrc || img.src || img.getAttribute('data-src') || '') : '';
                    if (!href || !text || text.length < 2) return;
                    // 只保留 video 相关链接
                    if (!href.includes('v.qq.com/x/')) return;
                    if (seenLinks.has(href)) return;
                    seenLinks.add(href);
                    links.push({title: text, href: href, thumbnail: thumbnail});
                });
                return JSON.stringify({cards, links});
            }
            """
            result = page.evaluate(js)
            if result:
                payload = json.loads(result)
                dom_results = payload.get('cards', [])
                link_results = payload.get('links', [])
                print(f"[search] JS found {len(dom_results)} cards, {len(link_results)} links")
        except Exception as e:
            print(f"[search_js] error: {e}")

    await sf(
        f'{BASE_URL}/x/search/?q={urllib.parse.quote(keyword)}',
        wait_ms=3000,
        timeout_ms=60000,
        network_idle=True,
        page_action=extract_search,
    )

    html_results = extract_search_results_from_html(rendered_html[0])
    link_results = normalize_link_search_results(link_results)
    formatted = merge_search_results(keyword, html_results, dom_results, link_results)

    if not formatted:
        print(f"[search] No results found for '{keyword}'")
        cs(cache_key, [], 600)
        return []

    print(f"[search] parsed {len(formatted)} results for '{keyword}'")
    cs(cache_key, formatted[:50], 600)
    return formatted[:50]


async def fetch_cover_page(cover_id: str) -> dict:
    """获取 cover 页面剧集列表，优先使用腾讯搜索剧集接口。"""
    cache_key = f'cover_{cover_id}'
    if (cached := cg(cache_key)):
        return cached

    info = {'title': '', 'description': '', 'cover_id': cover_id, 'vids': [], 'total': 0}
    api_info = await run_browser_task(lambda: fetch_episode_list_sync(cover_id))
    if api_info and len(api_info.get('vids', [])) >= 10:
        info.update(api_info)
        # Keep the rendered page fallback only for metadata; the API episode list is fresher.
        cs(cache_key, info, 600)
        return info

    rendered_html = ['']

    def capture_data(page):
        nonlocal info
        time.sleep(2)
        try:
            rendered_html[0] = page.content()
        except Exception as e:
            print(f"[cover_capture] {e}")

    await sf(
        f'{BASE_URL}/x/cover/{cover_id}.html',
        wait_ms=2000,
        timeout_ms=90000,
        network_idle=True,
        page_action=capture_data,
    )

    html = rendered_html[0]
    if not html:
        return {'error': '页面加载失败'}

    # 提取标题
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
    if m:
        info['title'] = m.group(1)
    if not info['title']:
        m = re.search(r'<title>([^<]+)</title>', html)
        if m:
            info['title'] = m.group(1).replace(' - 腾讯视频', '').strip()

    # 提取描述
    m = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', html)
    if m:
        info['description'] = m.group(1)

    # 提取所有 vid
    all_vids = extract_vids_from_html(html)
    info['vids'] = all_vids
    info['total'] = len(all_vids)

    cs(cache_key, info, 600)
    return info


def extract_vids_from_html(html: str) -> list:
    """从 HTML 中提取所有 vid"""
    vids = []
    # vid="xxx" 或 vid:'xxx'
    for m in re.finditer(r'vid["\'\s:=]+\s*["\']([a-zA-Z0-9]{10,15})["\']', html):
        vid = m.group(1)
        if vid not in vids:
            vids.append(vid)
    # vid=xxx (无引号 HTML 属性)
    for m in re.finditer(r'\bvid=([a-zA-Z0-9]{10,15})(?:[\s"\'&>])', html):
        vid = m.group(1)
        if vid not in vids:
            vids.append(vid)
    # &vid=xxx (URL 参数)
    for m in re.finditer(r'[?&]vid=([a-zA-Z0-9]{10,15})(?:&|$|")', html):
        vid = m.group(1)
        if vid not in vids:
            vids.append(vid)
    # /xxx.html (页面链接)
    for m in re.finditer(r'/([a-zA-Z0-9]{10,15})\.html', html):
        vid = m.group(1)
        if vid not in vids and re.match(r'^[a-zA-Z0-9]{10,15}$', vid):
            vids.append(vid)
    return vids


def extract_cover_info(html: str) -> dict:
    """从 cover 页 HTML 提取标题、描述等"""
    info = {'title': '', 'description': '', 'episodes': []}
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
    if m:
        info['title'] = m.group(1)
    m = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', html)
    if m:
        info['description'] = m.group(1)
    m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html)
    if m:
        info['thumbnail'] = m.group(1)
    return info


def rp(p):
    return os.path.join(
        getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))),
        p,
    )


# ===== FastAPI =====
@asynccontextmanager
async def lifespan(_):
    asyncio.create_task(run_browser_task(warm_session))
    yield
    await run_browser_task(close_session)
    _browser_executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title='腾讯视频工具', lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=False,
    allow_methods=['*'],
    allow_headers=['*'],
)


@app.get('/')
async def index():
    return FileResponse(rp('qqv_templates/index.html'))


@app.get('/api/cover/{cover_id}')
async def cover_detail(cover_id: str):
    """获取 cover 详情和剧集列表"""
    info = await fetch_cover_page(cover_id)
    if info.get('error'):
        raise HTTPException(status_code=500, detail=info['error'])
    return info


@app.get('/api/play/{vid}')
async def play_video(vid: str):
    """获取视频播放地址（先试 VIP，再试普通）"""
    cache_key = f'play_{vid}'
    if (cached := cg(cache_key)):
        return cached

    if vid.startswith('agg:'):
        parts = vid.split(':', 3)
        if len(parts) >= 3:
            source_key = parts[1]
            play_id = parts[2] if len(parts) >= 3 else ''
            play_url = urllib.parse.unquote(parts[3]) if len(parts) >= 4 else ''
            result = await asyncio.get_running_loop().run_in_executor(
                None,
                resolve_aggregate_play_sync,
                source_key,
                play_id,
                play_url,
            )
            if result and result.get('play_url'):
                cs(cache_key, result, 600)
                return result

    # 1. 尝试 VIP/Cookie/浏览器方式获取
    vip_info = get_vip_play_info_sync(vid)
    if vip_info and vip_info.get('play_url'):
        result = {
            'vid': vid,
            'title': vip_info.get('title', vid),
            'duration': vip_info.get('duration', 0),
            'duration_text': vip_info.get('duration_text', ''),
            'playable': True,
            'vip': VIP_ENABLED,
            'is_short': False,
            'play_url': vip_info['play_url'],
            'proxy_url': vip_info.get('proxy_url', build_proxy_url(vip_info['play_url'])),
            'source': vip_info.get('_source', 'vip_or_browser'),
        }
        cs(cache_key, result, 600)
        return result

    # 2. 尝试浏览器内置 fetch（可以绕过部分限制）
    browser_info = await get_browser_play_info_async(vid)
    if browser_info and browser_info.get('play_url'):
        preview = browser_info.get('_preview', -1)
        # 没有 preview 限制 → 完整版
        if preview == 0 or preview == -1 or not preview:
            result = {
                'vid': vid,
                'title': browser_info.get('title', vid),
                'duration': browser_info.get('duration', 0),
                'duration_text': browser_info.get('duration_text', ''),
                'playable': True,
                'vip': False,
                'browser': True,
                'is_short': False,
                'play_url': browser_info['play_url'],
                'proxy_url': browser_info.get('proxy_url', build_proxy_url(browser_info['play_url'])),
                'source': 'browser_fetch',
            }
            cs(cache_key, result, 600)
            return result
        # 有 preview 但浏览器 fetch 还是拿到了地址
        result = {
            'vid': vid,
            'title': browser_info.get('title', vid),
            'duration': browser_info.get('duration', 0),
            'duration_text': browser_info.get('duration_text', ''),
            'playable': True,
            'vip': False,
            'browser': True,
            'preview_seconds': preview,
            'is_short': True,
            'play_url': browser_info['play_url'],
            'proxy_url': browser_info.get('proxy_url', build_proxy_url(browser_info['play_url'])),
            'source': 'browser_fetch_preview',
        }
        cs(cache_key, result, 300)
        return result

    # 3. 普通方式（直接 httpx getinfo）
    info = get_play_info_sync(vid)
    if not info or not info.get('play_url'):
        html = await sf(
            f'{BASE_URL}/x/page/{vid}.html',
            wait_ms=2000,
            timeout_ms=45000,
        )
        if html:
            info = get_play_info_sync(vid)
        if not info or not info.get('play_url'):
            raise HTTPException(status_code=404, detail='无法获取播放地址')

    if info.get('restricted'):
        result = restricted_play_result(vid, info)
        cs(cache_key, result, 120)
        return result

    result = {
        'vid': vid,
        'title': info.get('title', vid),
        'duration': info.get('duration', 0),
        'duration_text': info.get('duration_text', ''),
        'drm': info.get('drm', 0),
        'channel': info.get('channel', 0),
        'restricted': info.get('restricted', False),
        'playable': True,
        'vip': False,
        'is_short': bool(info.get('duration') and info.get('duration') < 300),
        'play_url': info['play_url'],
        'proxy_url': info.get('proxy_url', build_proxy_url(info['play_url'])),
        'source': 'api',
    }
    cs(cache_key, result, 600)
    return result


@app.get('/api/search')
async def search(q: str = Query(...)):
    """搜索视频"""
    q = q.strip()
    if not q:
        return {'results': []}
    results = await search_all_sources(q)
    return {'results': results, 'keyword': q}


@app.get('/api/proxy')
async def proxy_media(request: Request, url: str = Query(...), ref: str = Query('')):
    """代理视频/媒体文件"""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {'http', 'https'}:
        raise HTTPException(status_code=400, detail='invalid url')

    headers = dict(API_HEADERS)
    if ref:
        headers['Referer'] = ref

    if is_m3u8_url(url):
        if request.headers.get('range'):
            headers['Range'] = request.headers['range']
        timeout = httpx.Timeout(30.0, connect=15.0)
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
                upstream = await client.get(url, headers=headers)
            content_type = upstream.headers.get('content-type', 'application/vnd.apple.mpegurl')
            manifest = upstream.content.decode('utf-8', errors='replace')
            rewritten = rewrite_m3u8_manifest(manifest, str(upstream.url), ref)
            return Response(
                content=rewritten,
                media_type='application/vnd.apple.mpegurl',
                headers={'Cache-Control': 'no-store'},
                status_code=upstream.status_code,
            )
        except Exception as e:
            raise HTTPException(status_code=502, detail=f'proxy error: {e}')

    # Do not forward the browser's Range header to Tencent. Some VIP/DRM MP4
    # URLs return a short preview object for ranged requests while a full GET
    # returns the complete file. We fetch the complete object, then satisfy
    # the browser's range locally.
    headers.pop('Range', None)

    path = media_cache_path(url)
    content_type = 'video/mp4'
    upstream_headers = {}
    if not os.path.exists(path):
        timeout = httpx.Timeout(180.0, connect=15.0, read=120.0)
        tmp_path = path + '.tmp'
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
                async with client.stream('GET', url, headers=headers) as upstream:
                    upstream.raise_for_status()
                    content_type = upstream.headers.get('content-type', content_type)
                    upstream_headers = dict(upstream.headers)
                    with open(tmp_path, 'wb') as f:
                        async for chunk in upstream.aiter_bytes(1024 * 1024):
                            if chunk:
                                f.write(chunk)
            os.replace(tmp_path, path)
        except Exception as e:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise HTTPException(status_code=502, detail=f'proxy error: {e}')

    total_size = os.path.getsize(path)
    range_header = request.headers.get('range')
    local_range = parse_range_header(range_header, total_size)

    response_headers = {}
    for key in ('cache-control', 'expires', 'last-modified', 'etag'):
        value = upstream_headers.get(key)
        if value:
            response_headers[key] = value
    response_headers['accept-ranges'] = 'bytes'

    if local_range:
        start, end = local_range
        chunk = read_file_range(path, start, end)
        response_headers.update({
            'content-range': f'bytes {start}-{end}/{total_size}',
            'content-length': str(len(chunk)),
        })
        return Response(
            content=chunk,
            media_type=content_type.split(';', 1)[0],
            headers=response_headers,
            status_code=206,
        )

    response_headers['content-length'] = str(total_size)
    return Response(
        content=read_file_range(path, 0, total_size - 1),
        media_type=content_type.split(';', 1)[0],
        headers=response_headers,
        status_code=200,
    )


@app.get('/api/resolve')
async def resolve_url(url: str = Query(...)):
    """解析腾讯视频 URL，返回 vid/cover_id"""
    parsed = urllib.parse.urlparse(url)
    path = parsed.path
    host = parsed.netloc.lower()

    m = re.match(r'/x/cover/([a-zA-Z0-9]+)(?:/([a-zA-Z0-9]+))?\.html', path)
    if m:
        return {'cover_id': m.group(1), 'vid': m.group(2), 'type': 'cover'}

    m = re.match(r'/x/page/([a-zA-Z0-9]+)\.html', path)
    if m:
        return {'vid': m.group(1), 'type': 'page'}

    source_name = EXTERNAL_OPEN_DOMAINS.get(host)
    if source_name:
        return {
            'type': 'external',
            'external_url': url,
            'source_name': source_name,
        }

    return {'error': '无法解析URL', 'path': path}


@app.get('/api/status')
async def status():
    cookie_info = {
        'enabled': VIP_ENABLED,
        'count': len(VIP_COOKIES) - 1 if VIP_COOKIES else 0,
        'file': os.path.exists(COOKIES_FILE),
    }
    return {
        'ready': _session_ready.is_set(),
        'browser_ready': _session_ready.is_set(),
        'cache': cc(),
        'vip': cookie_info,
    }

@app.get('/api/vip/reload')
async def reload_cookies():
    """重新加载 Cookie 文件"""
    load_vip_cookies()
    return {'vip_enabled': VIP_ENABLED, 'cookie_count': len(VIP_COOKIES) - 1 if VIP_COOKIES else 0}

@app.get('/api/vip/info')
async def vip_info():
    """显示 Cookie 配置状态"""
    cookie_file = COOKIES_FILE if os.path.exists(COOKIES_FILE) else None
    return {
        'enabled': VIP_ENABLED,
        'cookie_count': len(VIP_COOKIES) - 1 if VIP_COOKIES else 0,
        'cookie_file': cookie_file,
        'keys': list(VIP_COOKIES.keys())[:5] if VIP_COOKIES else [],
    }


if __name__ == '__main__':
    print('http://localhost:8001')
    uvicorn.run(app, host='0.0.0.0', port=8001, log_level='info')
