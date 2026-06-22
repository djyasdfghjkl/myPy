"""Interactive search & download for alicesw.com - 分页浏览 + 编号选择下载"""
import time, os, re, random, sys
from scrapling.fetchers import DynamicSession

BASE_URL = 'https://www.alicesw.com'
OUTPUT_DIR = 'txt'
os.makedirs(OUTPUT_DIR, exist_ok=True)

DELAY_BASE = 3
DELAY_RANDOM = 2

PAGE_SIZE = 10

def delay():
    time.sleep(DELAY_BASE + random.random() * DELAY_RANDOM)

def safe_filename(text, max_len=80):
    return re.sub(r'[\\/*?:"<>|]', '', text).strip()[:max_len] or 'untitled'

def strip_html(html):
    return re.sub(r'<[^>]+>', '', html).strip()

def extract_content(resp):
    for sel in ['.read-content', '.j_readContent', '.content', '#content',
                '.novel-content', '.article-content', '[class*="read-content"]']:
        els = resp.css(sel)
        if els:
            try:
                p_texts = [p.text.strip() for p in els[0].css('p') if p.text and p.text.strip()]
                if p_texts: return '\n'.join(p_texts)
                t = strip_html(els[0].html_content)
                if t and len(t) > 100: return t
            except: pass
    skip = {'首页','排行','分类','书架','登录','注册','搜索','推荐投票','加入书架',
            '返回书页','友情链接','爱丽丝书屋','上一章','下一章','全部章节',
            '最近阅读','快速导航','继续阅读'}
    paras = []
    for el in resp.css('body *:not(script):not(style):not(noscript):not(iframe)'):
        t = (el.text or '').strip()
        if t and len(t) > 10 and not any(k in t for k in skip): paras.append(t)
    if paras: return '\n\n'.join(paras)
    body = resp.css('body')
    return strip_html(body[0].html_content) if body else ''

def search_page(session, keyword, page, f='_all'):
    """搜索单页，返回 (书本列表, 总结果数)"""
    url = f'{BASE_URL}/search.html?q={keyword}&f={f}&page={page}'
    resp = session.fetch(url, wait=2000, timeout=30000)

    # 从HTML中提取总结果数
    html = resp.body.decode('utf-8', errors='replace')
    total_match = re.search(r'为您找到共.*?<b[^>]*>([\d,]+)', html)
    total = int(total_match.group(1).replace(',', '')) if total_match else 0

    items = resp.css('.list-group-item')
    books = []
    for item in items:
        link = item.css('h5 a')
        if not link: continue
        href = link[0].attrib.get('href', '')
        raw_title = strip_html(link[0].html_content)
        raw_title = re.sub(r'^\d+\.\s*', '', raw_title)
        m = re.search(r'/novel/(\d+)', href)
        if not m: continue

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
            'url': BASE_URL + href if href.startswith('/') else href,
        })
    return books, total


def show_books(books, page, total_results):
    """显示当前页的书本列表"""
    total_pages = (total_results + PAGE_SIZE - 1) // PAGE_SIZE if total_results > 0 else 1
    print(f'\n{"="*70}')
    print(f'  搜索到 {total_results} 本书  |  第 {page}/{total_pages} 页')
    print(f'{"="*70}')
    for i, b in enumerate(books, 1):
        idx = (page - 1) * PAGE_SIZE + i
        print(f'  [{idx:>3}] {b["title"]}')
        print(f'       作者: {b["author"][:12]:12} | 字数: {b["words"]:>8} | {b["status"]}')
        if b['desc']:
            print(f'       简介: {b["desc"]}')
        print()
    print(f'{"="*70}')
    return total_pages


def download_book(session, book):
    """下载整本书"""
    print(f'\n  📥 开始下载: {book["title"]}')
    novel_dir = os.path.join(OUTPUT_DIR, f'{book["id"]}_{safe_filename(book["title"], 50)}')
    os.makedirs(novel_dir, exist_ok=True)

    list_url = f'{BASE_URL}/other/chapters/id/{book["id"]}.html'
    resp = session.fetch(list_url, wait=2000, timeout=30000)

    chapters = []
    mulu = resp.css('.mulu_list')
    if mulu:
        for li in mulu[0].css('li a[href]'):
            href = li.attrib.get('href', '')
            text = (li.text or '').strip()
            if '/book/' in href and text:
                chapters.append({'title': text, 'url': (BASE_URL + href) if href.startswith('/') else href})

    if not chapters:
        print(f'  ❌ 未找到章节')
        return False

    with open(os.path.join(novel_dir, '_index.txt'), 'w', encoding='utf-8') as f:
        f.write(f'书名: {book["title"]}\n作者: {book["author"]}\nID: {book["id"]}\n字数: {book["words"]}\n章节数: {len(chapters)}\n\n')
        for ci, ch in enumerate(chapters, 1):
            f.write(f'{ci:>4}. {ch["title"]}\n')

    success = 0
    for ci, chapter in enumerate(chapters, 1):
        sys.stdout.write(f'    [{ci}/{len(chapters)}] {chapter["title"][:30]} ... ')
        sys.stdout.flush()
        try:
            delay()
            ch_resp = session.fetch(chapter['url'], wait=1500, timeout=30000)
            if ch_resp.status != 200:
                print(f'HTTP {ch_resp.status}'); continue
            content = extract_content(ch_resp)
            if not content or len(content) < 30:
                print(f'EMPTY'); continue
            with open(os.path.join(novel_dir, f'{ci:04d}_{safe_filename(chapter["title"])}.txt'), 'w', encoding='utf-8') as f:
                f.write(f'标题: {chapter["title"]}\n书名: {book["title"]}\n{"="*60}\n\n{content}')
            success += 1
            print(f'OK ({len(content)}c)')
        except Exception as e:
            print(f'ERR: {e}')
            time.sleep(5)
    print(f'  ✅ {success}/{len(chapters)} 章 -> {novel_dir}')
    return True


def main():
    print('╔══════════════════════════════════════╗')
    print('║    爱丽丝书屋 (ALICESW) 搜索下载工具    ║')
    print('╚══════════════════════════════════════╝')
    print()

    keyword = input('🔍 请输入搜索关键词: ').strip()
    if not keyword:
        print('关键词不能为空')
        return

    print(f'\n正在搜索 "{keyword}" ...\n')

    with DynamicSession(headless=True, timeout=30000) as session:
        books, total_results = search_page(session, keyword, page=1)
        if not books:
            print('未找到任何结果')
            return

        all_books = list(books)
        current_page = 1
        total_pages = show_books(books, 1, total_results)

        while True:
            print('  操作:')
            print('    - 输入编号下载: 1,2,3')
            print(f'    - n 下一页   p 上一页   q 退出')
            cmd = input('  请输入: ').strip().lower()

            if cmd == 'q':
                print('已退出')
                return
            elif cmd == 'n':
                next_page = current_page + 1
                if next_page > total_pages:
                    print('  已经是最后一页了')
                    continue
                books, _ = search_page(session, keyword, page=next_page)
                if books:
                    all_books.extend(books)
                    current_page = next_page
                    show_books(books, current_page, total_results)
                else:
                    print('  没有更多页面')
                continue
            elif cmd == 'p':
                if current_page <= 1:
                    print('  已经是第一页了')
                    continue
                books, _ = search_page(session, keyword, page=current_page - 1)
                if books:
                    current_page -= 1
                    show_books(books, current_page, total_results)
                continue
            elif cmd == '':
                continue

            # 解析数字选择
            selected_indices = set()
            parts = re.split(r'[,，]+', cmd)
            for part in parts:
                part = part.strip()
                if not part: continue
                try:
                    n = int(part)
                    selected_indices.add(n)
                except:
                    pass

            if not selected_indices:
                print('  输入有误，请输入数字编号，逗号分隔，如: 1,2,3')
                continue

            # 检查编号有效性
            valid_indices = [i for i in selected_indices if 1 <= i <= len(all_books)]
            if not valid_indices:
                print(f'  编号超出范围 (1~{len(all_books)})')
                continue

            # 确保需要的页都已加载
            max_idx = max(valid_indices)
            max_page_needed = (max_idx + PAGE_SIZE - 1) // PAGE_SIZE
            for p in range(len(all_books) // PAGE_SIZE + 1, max_page_needed + 1):
                print(f'  加载第 {p} 页数据...')
                more_books, _ = search_page(session, keyword, page=p)
                if more_books:
                    all_books.extend(more_books)
                else:
                    break

            # 下载选中的书
            to_download = [all_books[idx - 1] for idx in valid_indices if idx <= len(all_books)]
            if to_download:
                print(f'\n📚 准备下载 {len(to_download)} 本书...')
                for i, book in enumerate(to_download, 1):
                    print(f'\n[{i}/{len(to_download)}] ', end='')
                    try:
                        download_book(session, book)
                    except Exception as e:
                        print(f'  ❌ 失败: {e}')

    print(f'\n{"="*70}')
    print(f'✅ 完成！文件保存在 {OUTPUT_DIR}/ 目录下')
    print(f'{"="*70}')

if __name__ == '__main__':
    main()
