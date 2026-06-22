"""爱丽丝书屋搜索下载工具 - FastAPI 后端 (纯静态 HTTP，超快)"""
import os, re, time, asyncio, json, sys, subprocess, platform
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from scrapling.fetchers import Fetcher
import uvicorn


def resource_path(rel_path):
    """兼容 PyInstaller 打包后的临时目录"""
    if getattr(sys, 'frozen', False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel_path)


def open_folder(path):
    """跨平台打开文件夹"""
    try:
        if platform.system() == 'Windows':
            os.startfile(path)
        elif platform.system() == 'Darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
        return True
    except Exception:
        return False

BASE_URL = 'https://www.alicesw.com'
OUTPUT_DIR = 'txt'
os.makedirs(OUTPUT_DIR, exist_ok=True)

app = FastAPI(title='爱丽丝书屋搜索下载')

# 全局 Fetcher（复用连接）
http = Fetcher()


def strip_html(html):
    return re.sub(r'<[^>]+>', '', html).strip()


def extract_content(resp):
    for sel in ['.read-content', '.j_readContent', '.content', '#content',
                '.novel-content', '.article-content', '[class*="read-content"]']:
        els = resp.css(sel)
        if els:
            try:
                p_texts = [p.text.strip() for p in els[0].css('p') if p.text and p.text.strip()]
                if p_texts:
                    return '\n'.join(p_texts)
                t = strip_html(els[0].html_content)
                if t and len(t) > 100:
                    return t
            except:
                pass
    skip = {'首页', '排行', '分类', '书架', '登录', '注册', '搜索', '推荐投票',
            '加入书架', '返回书页', '友情链接', '爱丽丝书屋', '上一章', '下一章',
            '全部章节', '最近阅读', '快速导航', '继续阅读'}
    paras = []
    for el in resp.css('body *:not(script):not(style):not(noscript):not(iframe)'):
        t = (el.text or '').strip()
        if t and len(t) > 10 and not any(k in t for k in skip):
            paras.append(t)
    if paras:
        return '\n\n'.join(paras)
    body = resp.css('body')
    return strip_html(body[0].html_content) if body else ''


# ========== API ==========

@app.get('/')
async def index():
    return FileResponse(resource_path('templates/index.html'), media_type='text/html')


@app.get('/api/search')
async def search(q: str = Query(...), page: int = Query(1)):
    """搜索书籍"""
    url = f'{BASE_URL}/search.html?q={q}&f=_all&page={page}'
    resp = http.get(url, stealthy_headers=True)

    html = resp.body.decode('utf-8', errors='replace')
    total_match = re.search(r'为您找到共.*?<b[^>]*>([\d,]+)', html)
    total = int(total_match.group(1).replace(',', '')) if total_match else 0

    books = []
    items = resp.css('.list-group-item')
    for item in items:
        link = item.css('h5 a')
        if not link:
            continue
        href = link[0].attrib.get('href', '')
        raw_title = strip_html(link[0].html_content)
        raw_title = re.sub(r'^\d+\.\s*', '', raw_title)
        m = re.search(r'/novel/(\d+)', href)
        if not m:
            continue

        author_el = item.css('a[href*="f=author"]')
        author = author_el[0].text.strip() if author_el else ''

        html_item = item.html_content
        words_m = re.search(r'字数：([\d.]+万?)', html_item)
        words = words_m.group(1) if words_m else ''

        desc_el = item.css('.content-txt')
        desc = strip_html(desc_el[0].html_content)[:150] if desc_el else ''

        status_el = item.css('small')
        status = status_el[0].text.strip() if status_el else ''

        tags_el = item.css('a[href*="f=tag"]')
        tags = [t.text.strip() for t in tags_el if t.text]

        books.append({
            'id': m.group(1),
            'title': raw_title,
            'author': author,
            'words': words,
            'desc': desc,
            'status': status,
            'tags': tags,
        })

    return {
        'books': books,
        'total': total,
        'page': page,
        'total_pages': max(1, (total + 9) // 10) if total else 1,
    }


@app.get('/api/chapters/{book_id}')
async def chapters(book_id: str):
    """获取章节列表"""
    url = f'{BASE_URL}/other/chapters/id/{book_id}.html'
    resp = http.get(url, stealthy_headers=True)

    chapter_list = []
    mulu = resp.css('.mulu_list')
    if mulu:
        for li in mulu[0].css('li a[href]'):
            href = li.attrib.get('href', '')
            text = (li.text or '').strip()
            if '/book/' in href and text:
                chapter_list.append({
                    'title': text,
                    'url': (BASE_URL + href) if href.startswith('/') else href,
                })

    return {'chapters': chapter_list, 'total': len(chapter_list)}


@app.post('/api/download')
async def download(request: Request):
    """下载书籍（流式返回进度）"""
    data = await request.json()
    book_id = data['id']
    title = data['title']
    author = data.get('author', '')
    words = data.get('words', '')
    merge = data.get('merge', True)

    async def generate():
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:50]
        novel_dir = os.path.join(OUTPUT_DIR, f'{book_id}_{safe_title}')
        os.makedirs(novel_dir, exist_ok=True)

        yield f'data: {json.dumps({"type": "status", "msg": "获取章节列表..."})}\n\n'

        # 获取章节列表
        list_url = f'{BASE_URL}/other/chapters/id/{book_id}.html'
        resp = http.get(list_url, stealthy_headers=True)

        chapters = []
        mulu = resp.css('.mulu_list')
        if mulu:
            for li in mulu[0].css('li a[href]'):
                href = li.attrib.get('href', '')
                text = (li.text or '').strip()
                if '/book/' in href and text:
                    chapters.append({
                        'title': text,
                        'url': (BASE_URL + href) if href.startswith('/') else href,
                    })

        total = len(chapters)
        if not chapters:
            yield f'data: {json.dumps({"type": "error", "msg": "未找到章节"})}\n\n'
            return

        yield f'data: {json.dumps({"type": "status", "msg": f"共 {total} 章，开始下载..."})}\n\n'

        # 保存目录
        with open(os.path.join(novel_dir, '_index.txt'), 'w', encoding='utf-8') as f:
            f.write(f'书名: {title}\n作者: {author}\nID: {book_id}\n字数: {words}\n章节数: {total}\n\n')
            for ci, ch in enumerate(chapters, 1):
                f.write(f'{ci:>4}. {ch["title"]}\n')

        success = 0
        errors = 0
        merged_content = f'书名: {title}\n作者: {author}\nID: {book_id}\n字数: {words}\n章节数: {total}\n\n'

        for ci, chapter in enumerate(chapters, 1):
            try:
                ch_resp = http.get(chapter['url'], stealthy_headers=True)
                if ch_resp.status != 200:
                    errors += 1
                    yield f'data: {json.dumps({"type": "error", "msg": f"[{ci}/{total}] HTTP {ch_resp.status}"})}\n\n'
                    continue

                content = extract_content(ch_resp)
                if not content or len(content) < 30:
                    errors += 1
                    yield f'data: {json.dumps({"type": "warn", "msg": f"[{ci}/{total}] 内容为空"})}\n\n'
                    continue

                if merge:
                    merged_content += f'\n\n{"="*50}\n\n第 {ci} 章 {chapter["title"]}\n\n{content}\n'
                else:
                    ch_title = re.sub(r'[\\/*?:"<>|]', '', chapter['title']).strip()[:80] or 'untitled'
                    with open(os.path.join(novel_dir, f'{ci:04d}_{ch_title}.txt'), 'w', encoding='utf-8') as f:
                        f.write(f'标题: {chapter["title"]}\n书名: {title}\n{"="*60}\n\n{content}')

                success += 1
                yield f'data: {json.dumps({"type": "progress", "success": success, "total": total})}\n\n'
            except Exception as e:
                errors += 1
                yield f'data: {json.dumps({"type": "error", "msg": f"[{ci}/{total}] {str(e)[:40]}"})}\n\n'

        # 合并模式写入文件
        if merge:
            merge_file = os.path.join(novel_dir, f'{safe_title}.txt')
            with open(merge_file, 'w', encoding='utf-8') as f:
                f.write(merged_content)

        yield f'data: {json.dumps({"type": "done", "success": success, "total": total, "errors": errors, "dir": novel_dir, "merge": merge})}\n\n'

    return StreamingResponse(generate(), media_type='text/event-stream')


@app.post('/api/open-folder')
async def api_open_folder(request: Request):
    data = await request.json()
    path = data.get('path', '')
    if path and os.path.isdir(path):
        ok = open_folder(path)
        return {'ok': ok}
    return {'ok': False}


if __name__ == '__main__':
    print('╔════════════════════════════════════════════╗')
    print('║     爱丽丝书屋 (ALICESW) 搜索下载工具       ║')
    print('║           纯静态 HTTP 超高速版              ║')
    print('╚════════════════════════════════════════════╝')
    print()
    print('  启动地址: http://localhost:8000')
    print('  局域网分享: http://<你的IP>:8000')
    print('  Ctrl+C 停止服务')
    print()
    uvicorn.run(app, host='0.0.0.0', port=8000, log_level='info')
