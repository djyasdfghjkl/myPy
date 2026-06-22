"""yfsp.tv 视频观看工具 - 持久浏览器版 (目标 <15s)"""
import os
import re
import sys
import time
import urllib.parse
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Query, Request, HTTPException
from fastapi.responses import FileResponse, Response
from scrapling.engines._browsers._stealth import StealthySession
import uvicorn

BASE_URL = 'https://www.yfsp.tv'
LIST_SELECTOR = 'a[href*="/play/"]'
C, T = {}, {}
MEDIA_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': f'{BASE_URL}/',
}
UPLOAD_API_BASE = 'https://upload.yfsp.tv'


def cg(k):
    return C.get(k) if k in T and time.time() < T[k] else None


def cs(k, v, ttl=300):
    C[k] = v
    T[k] = time.time() + ttl


def build_proxy_url(target_url: str) -> str:
    return f'/api/proxy?url={urllib.parse.quote(target_url, safe="")}'


def is_placeholder_thumbnail(src: str) -> bool:
    if not src:
        return True
    markers = (
        'loading_238x340.png',
        '/assets/images/loading_',
        './assets/images/loading_',
    )
    return any(marker in src for marker in markers)


def rewrite_m3u8_manifest(content: str, source_url: str) -> str:
    def rewrite_uri_attr(match: re.Match) -> str:
        raw_url = match.group(1)
        absolute_url = urllib.parse.urljoin(source_url, raw_url)
        return f'URI="{build_proxy_url(absolute_url)}"'

    lines = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append(line)
            continue
        if stripped.startswith('#'):
            line = re.sub(r'URI="([^"]+)"', rewrite_uri_attr, line)
            lines.append(line)
            continue

        absolute_url = urllib.parse.urljoin(source_url, stripped)
        lines.append(build_proxy_url(absolute_url))
    return '\n'.join(lines)


def normalize_remote_image(src: str) -> str:
    if not src or is_placeholder_thumbnail(src):
        return ''
    if src.startswith('//'):
        return 'https:' + src
    if src.startswith('/'):
        return BASE_URL + src
    return src


async def fetch_home_videos_fast() -> list:
    cache_key = 'home_fast_v1'
    if (cached := cg(cache_key)):
        return cached

    try:
        async with httpx.AsyncClient(
            headers=MEDIA_HEADERS,
            follow_redirects=True,
            timeout=httpx.Timeout(12.0, connect=6.0),
        ) as client:
            resp = await client.get(f'{UPLOAD_API_BASE}/api/home/GetSubList')
        data = resp.json()
        info = data.get('data', {}).get('info', [])
        if not info:
            return []

        first_block = info[0]
        videos = []

        def add_items(items):
            for item in items or []:
                video_id = item.get('key') or item.get('params', {}).get('v')
                play_url = item.get('playurl') or ''
                if not video_id or not play_url:
                    continue
                title = (item.get('title') or '').strip()
                if not title:
                    continue
                videos.append({
                    'title': title,
                    'url': f'{BASE_URL}/watch?v={video_id}',
                    'id': video_id,
                    'thumbnail': normalize_remote_image(item.get('image', '')),
                    'play_url': play_url,
                    'proxy_url': build_proxy_url(play_url),
                    'source': 'home_api',
                })

        add_items(first_block.get('hotList'))
        for group_items in (first_block.get('subList') or {}).values():
            add_items(group_items)

        deduped = []
        seen = set()
        for item in videos:
            if item['id'] in seen:
                continue
            seen.add(item['id'])
            deduped.append(item)

        cs(cache_key, deduped[:120], 300)
        return deduped[:120]
    except Exception as e:
        print(f"[home_api] fast path failed: {e}")
        return []


def warm_home_cache():
    try:
        async def _run():
            videos = await fetch_home_videos_fast()
            if videos:
                cs('l1', {'videos': videos[:60], 'total': len(videos), 'page': 1}, 300)

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_run())
        finally:
            loop.close()
    except Exception as e:
        print(f"[预热] home api cache failed: {e}")


# ===== 全局持久浏览器 =====
_session_lock = threading.Lock()
_session = None
_session_ready = threading.Event()
_browser_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='yfsp-browser')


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


def extract(html: str) -> list:
    html = html[:800000]
    videos = []

    def clean_text(text: str) -> str:
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'&nbsp;|&#160;', ' ', text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def normalize_href(href: str) -> str:
        if href.startswith('http'):
            return href
        if href.startswith('/'):
            return BASE_URL + href
        return f'{BASE_URL}/{href.lstrip("/")}'

    def normalize_thumb(src: str) -> str:
        if not src:
            return ''
        if src.startswith('//'):
            return 'https:' + src
        if src.startswith('/'):
            return BASE_URL + src
        return src

    def add_video(video_id: str, title: str, href: str, thumbnail: str = ''):
        title = clean_text(title)
        if not title or len(title) < 2:
            return
        if title in {'首页', '电影', '电视剧', '综艺', '动漫', '短剧', '体育', '纪录片'}:
            return
        videos.append({
            'title': title,
            'url': normalize_href(href),
            'id': video_id,
            'thumbnail': '' if is_placeholder_thumbnail(thumbnail) else normalize_thumb(thumbnail),
        })

    # 兼容旧版卡片结构：img 和 /play 链接在同一块
    for m in re.finditer(
        r'(?is)<img[^>]+(?:src|data-src|data-original)="([^"]+)"[^>]*>.*?<a[^>]+href="((?:https?://www\.yfsp\.tv)?/play/[^"]+)"[^>]*>(.*?)</a>',
        html,
    ):
        href = m.group(2)
        video_id = href.rstrip('/').split('/')[-1]
        add_video(video_id, m.group(3), href, m.group(1))

    # 兼容新结构：先找所有播放链接，再在附近找缩略图和标题属性
    for m in re.finditer(
        r'(?is)<a([^>]+)href="((?:https?://www\.yfsp\.tv)?/play/[^"#?]+)"([^>]*)>(.*?)</a>',
        html,
    ):
        href = m.group(2)
        video_id = href.rstrip('/').split('/')[-1]
        attrs = f'{m.group(1)} {m.group(3)}'
        title = clean_text(m.group(4))

        if not title:
            title_m = re.search(r'title="([^"]+)"', attrs, re.I)
            if title_m:
                title = title_m.group(1)
        if not title:
            aria_m = re.search(r'aria-label="([^"]+)"', attrs, re.I)
            if aria_m:
                title = aria_m.group(1)

        start = max(0, m.start() - 1200)
        end = min(len(html), m.end() + 1200)
        block = html[start:end]
        thumb_m = re.search(
            r'(?is)<img[^>]+(?:src|data-src|data-original)="([^"]+)"',
            block,
        )
        thumbnail = thumb_m.group(1) if thumb_m else ''
        add_video(video_id, title, href, thumbnail)

    seen, uniq = set(), []
    for item in videos:
        if item['id'] not in seen:
            seen.add(item['id'])
            uniq.append(item)
    return uniq


def _prime_first_page_cache(session: StealthySession):
    try:
        res = session.fetch(
            f'{BASE_URL}/list?page=1',
            solve_cloudflare=True,
            wait=300,
            timeout=20000,
            network_idle=False,
            wait_selector=LIST_SELECTOR,
            wait_selector_state='attached',
            disable_resources=True,
        )
        if res and res.status == 200 and res.body:
            videos = extract(res.body.decode('utf-8', errors='replace'))
            if videos:
                cs('l1', {'videos': videos[:60], 'total': len(videos), 'page': 1}, 300)
    except Exception as e:
        print(f"[预热] 首页缓存失败: {e}")


def warm_session():
    """预热：启动浏览器 + 预先过 Cloudflare + 预抓首页"""
    warm_home_cache()
    try:
        print("[预热] 启动持久浏览器...")
        session = get_session()
        session.fetch(
            f'{BASE_URL}/list?page=1',
            solve_cloudflare=True,
            wait=800,
            timeout=45000,
            network_idle=False,
            wait_selector=LIST_SELECTOR,
            wait_selector_state='attached',
            disable_resources=True,
        )
        _prime_first_page_cache(session)
        print("[预热] ✅ 浏览器就绪")
    except Exception as e:
        print(f"[预热] ⚠ {e}")
    finally:
        _session_ready.set()


async def run_browser_task(fn):
    return await asyncio.get_running_loop().run_in_executor(_browser_executor, fn)


async def sf(url: str, wait_ms=1000, solve_cloudflare=False, timeout_ms=None, **kw) -> str:
    """使用持久 session 抓取页面（异步）"""

    def _f():
        session = get_session()
        options = dict(
            solve_cloudflare=solve_cloudflare,
            wait=wait_ms,
            timeout=timeout_ms or (60000 if solve_cloudflare else 15000),
            network_idle=False,
        )
        options.update(kw)
        try:
            res = session.fetch(url, **options)
            if res and res.status == 200 and res.body:
                return res.body.decode('utf-8', errors='replace')
        except Exception as e:
            print(f"[!] {str(e)[:120]}")
        return ''

    return await run_browser_task(_f)


async def fetch_videos(url: str, *, search_mode=False) -> list:
    html = await sf(
        url,
        800,
        solve_cloudflare=False,
        disable_resources=True,
    )
    videos = extract(html) if html else []
    if videos:
        return videos

    rendered_html = ''

    def capture_rendered(page):
        nonlocal rendered_html
        time.sleep(1.6 if search_mode else 1.2)
        try:
            rendered_html = page.content()
        except Exception:
            rendered_html = ''

    html = await sf(
        url,
        1200 if not search_mode else 1800,
        solve_cloudflare=True,
        disable_resources=True,
        page_action=capture_rendered,
    )
    html = rendered_html or html
    return extract(html) if html else []


async def sfi(video_id: str) -> dict:
    """持久 session 拦截视频 m3u8"""
    out = {'m3u8': [], 'title': '', 'eps': []}

    def setup(page):
        def on_resp(resp):
            url = resp.url
            if '.m3u8' in url and not out['m3u8']:
                out['m3u8'].append(url)

        page.on('response', on_resp)

    def action(page):
        try:
            out['title'] = page.title()
        except Exception:
            pass

        time.sleep(0.6)
        for link in page.query_selector_all('a[href*="/play/"]'):
            try:
                href = link.get_attribute('href')
                text = link.text_content()
                if href and text:
                    eid = href.split('/')[-1]
                    if not any(item['id'] == eid for item in out['eps']):
                        out['eps'].append({
                            'id': eid,
                            'title': text.strip(),
                            'url': BASE_URL + href if href.startswith('/') else href,
                        })
            except Exception:
                pass

        if not out['m3u8']:
            time.sleep(1.2)

    def _f():
        session = get_session()
        res = session.fetch(
            f'{BASE_URL}/play/{video_id}',
            solve_cloudflare=True,
            wait=1200,
            timeout=60000,
            network_idle=False,
            wait_selector=LIST_SELECTOR,
            wait_selector_state='attached',
            page_setup=setup,
            page_action=action,
        )
        if not out['m3u8'] and res and res.body:
            body = res.body.decode('utf-8', errors='replace')
            for m in re.finditer(r'https?://[^"\'<>]+\.m3u8[^"\'<>]*', body):
                out['m3u8'].append(m.group())
        return {
            'play_url': out['m3u8'][0] if out['m3u8'] else '',
            'title': out['title'],
            'episodes': out['eps'][:200],
        }

    return await run_browser_task(_f)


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


app = FastAPI(title='爱壹帆视频', lifespan=lifespan)


@app.get('/')
async def index():
    return FileResponse(rp('yfsp_templates/index.html'))


@app.get('/api/list')
async def video_list(page: int = Query(1)):
    cache_key = f'l{page}'
    if (cached := cg(cache_key)):
        return cached

    if page == 1:
        fast_videos = await fetch_home_videos_fast()
        if fast_videos:
            result = {'videos': fast_videos[:60], 'total': len(fast_videos), 'page': page}
            cs(cache_key, result, 300)
            return result

    videos = await fetch_videos(f'{BASE_URL}/list?page={page}')
    result = {'videos': videos[:60], 'total': len(videos), 'page': page}
    cs(cache_key, result, 300)
    return result


@app.get('/api/search')
async def search(q: str = Query(...)):
    q = q.strip()
    cache_key = f's{q}'
    if (cached := cg(cache_key)):
        return cached

    videos = await fetch_videos(
        f'{BASE_URL}/search/{urllib.parse.quote(q)}',
        search_mode=True,
    )
    result = {'videos': videos[:60], 'total': len(videos), 'keyword': q}
    cs(cache_key, result, 600)
    return result


@app.get('/api/video/{video_id}')
async def video_detail(video_id: str):
    cache_key = f'v{video_id}'
    if (cached := cg(cache_key)):
        return cached

    home_videos = await fetch_home_videos_fast()
    for item in home_videos:
        if item.get('id') == video_id and item.get('play_url'):
            result = {
                'id': video_id,
                'title': item.get('title', video_id),
                'play_url': item['play_url'],
                'proxy_url': build_proxy_url(item['play_url']),
                'episodes': [],
                'source': item.get('source', 'home_api'),
            }
            cs(cache_key, result, 600)
            return result

    info = await sfi(video_id)
    title = re.sub(r'[-_].*$', '', info.get('title', video_id)).strip()
    result = {
        'id': video_id,
        'title': title,
        'play_url': info.get('play_url', ''),
        'proxy_url': build_proxy_url(info['play_url']) if info.get('play_url') else '',
        'episodes': info.get('episodes', []),
        'source': 'browser',
    }
    cs(cache_key, result, 600)
    return result


@app.get('/api/proxy')
async def proxy_media(request: Request, url: str = Query(...)):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {'http', 'https'}:
        raise HTTPException(status_code=400, detail='invalid url')

    headers = dict(MEDIA_HEADERS)
    if request.headers.get('range'):
        headers['Range'] = request.headers['range']

    timeout = httpx.Timeout(30.0, connect=15.0)
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
        upstream = await client.get(url, headers=headers)

    content_type = upstream.headers.get('content-type', 'application/octet-stream')
    body = upstream.content
    status_code = upstream.status_code

    if '.m3u8' in str(upstream.url).lower() or 'mpegurl' in content_type.lower():
        manifest = body.decode('utf-8', errors='replace')
        rewritten = rewrite_m3u8_manifest(manifest, str(upstream.url))
        return Response(
            content=rewritten,
            media_type='application/vnd.apple.mpegurl',
            headers={'Cache-Control': 'no-store'},
            status_code=status_code,
        )

    response_headers = {}
    for key in (
        'accept-ranges',
        'content-range',
        'cache-control',
        'expires',
        'last-modified',
        'etag',
    ):
        value = upstream.headers.get(key)
        if value:
            response_headers[key] = value

    return Response(
        content=body,
        media_type=content_type.split(';', 1)[0],
        headers=response_headers,
        status_code=status_code,
    )


@app.get('/api/status')
async def status():
    return {
        'ready': _session_ready.is_set(),
        'browser_ready': _session_ready.is_set(),
        'cache': len(C),
        'cache_size': len(C),
        'session': _session is not None,
    }


@app.get('/api/categories')
async def categories():
    return {
        'categories': [
            {'id': '', 'name': '全部'},
            {'id': 'movie', 'name': '电影'},
            {'id': 'drama', 'name': '电视剧'},
            {'id': 'variety', 'name': '综艺'},
            {'id': 'anime', 'name': '动漫'},
            {'id': 'short', 'name': '短剧'},
            {'id': 'sports', 'name': '体育'},
            {'id': 'documentary', 'name': '纪录片'},
        ]
    }


if __name__ == '__main__':
    print('http://localhost:8000')
    uvicorn.run(app, host='0.0.0.0', port=8000, log_level='info')
