"""Complete scraper for alicesw.com - using persistent session to avoid age-gate"""
import time, os, re, random, sys
from scrapling.fetchers import DynamicSession

BASE_URL = 'https://www.alicesw.com'
OUTPUT_DIR = 'txt'
DELAY_BASE = 3        # base seconds between requests
DELAY_RANDOM = 2      # extra random jitter

os.makedirs(OUTPUT_DIR, exist_ok=True)

def random_delay():
    time.sleep(DELAY_BASE + random.random() * DELAY_RANDOM)

def safe_filename(text, max_len=80):
    return re.sub(r'[\\/*?:"<>|]', '', text).strip()[:max_len] or 'untitled'

def extract_text_content(resp):
    """Try multiple strategies to extract readable text from a chapter page."""
    # Strategy 1: Known content wrappers on this site
    for sel in [
        '.read-content', '.j_readContent',
        '.content', '#content', '.content_main',
        '.novel-content', '.article-content',
        '[class*="read-content"]',
    ]:
        els = resp.css(sel)
        if els:
            try:
                p_texts = []
                for p in els[0].css('p'):
                    t = (p.text or '').strip()
                    if t:
                        p_texts.append(t)
                if p_texts:
                    return '\n'.join(p_texts)
                t = els[0].text_content()
                if t and len(t.strip()) > 100:
                    return t.strip()
            except:
                pass

    # Strategy 2: Collect all visible paragraph text (with filtering)
    skip_words = {'首页', '排行', '分类', '书架', '登录', '注册', '搜索', '推荐投票',
                  '加入书架', '返回书页', '直达底部', '友情链接', 'Copyright', '爱丽丝书屋',
                  '跳转', '上一章', '下一章', '全部章节', '最近阅读', '快速导航', '继续阅读',
                  '直达底部', '最后更新', '字数', '分类', '作者'}
    paragraphs = []
    for el in resp.css('body *:not(script):not(style):not(noscript):not(iframe)'):
        t = (el.text or '').strip()
        if t and len(t) > 10 and not any(kw in t for kw in skip_words):
            paragraphs.append(t)
    if paragraphs:
        return '\n\n'.join(paragraphs)

    body = resp.css('body')
    if body:
        return body[0].text_content() or ''
    return resp.text or ''

print('='*60)
print('STEP 1: Fetching book list')
print('='*60)

# Use persistent session
with DynamicSession(headless=True, timeout=30000) as session:
    # Get ranking page
    resp = session.fetch(f'{BASE_URL}/other/rank_hits/order/hits.html', wait=3000)
    print(f'Status: {resp.status}')

    novel_links = []
    seen_ids = set()
    for link in resp.css('a[href]'):
        href = link.attrib.get('href', '')
        text = (link.text or '').strip()
        m = re.search(r'/novel/(\d+)', href)
        if m and text and m.group(1) not in seen_ids:
            seen_ids.add(m.group(1))
            novel_links.append({
                'title': text,
                'url': BASE_URL + href if href.startswith('/') else href,
                'novel_id': m.group(1),
            })

    print(f'Found {len(novel_links)} unique novels\n')

    # Save novel list
    with open(os.path.join(OUTPUT_DIR, 'novel_list.txt'), 'w', encoding='utf-8') as f:
        for i, novel in enumerate(novel_links, 1):
            f.write(f'{i:>3}. {novel["title"]} (ID: {novel["novel_id"]})\n')
            f.write(f'     URL: {novel["url"]}\n')

    print(f'Novel list saved')

    # === CONFIG ===
    MAX_NOVELS = 2  # Change to len(novel_links) for full
    START_INDEX = 0

    for idx, novel in enumerate(novel_links[START_INDEX:START_INDEX+MAX_NOVELS], START_INDEX+1):
        print(f'\n{"="*60}')
        print(f'[{idx}/{len(novel_links)}] {novel["title"]} (ID: {novel["novel_id"]})')
        print(f'{"="*60}')

        novel_dir = os.path.join(OUTPUT_DIR, f'{novel["novel_id"]}_{safe_filename(novel["title"], 50)}')
        os.makedirs(novel_dir, exist_ok=True)

        try:
            # Get chapter list
            random_delay()
            list_url = f'{BASE_URL}/other/chapters/id/{novel["novel_id"]}.html'
            print(f'  Fetching chapters...')
            resp = session.fetch(list_url, wait=2000)

            all_chapters = []
            mulu = resp.css('.mulu_list')
            if mulu:
                for li in mulu[0].css('li a[href]'):
                    href = li.attrib.get('href', '')
                    text = (li.text or '').strip()
                    if '/book/' in href and text:
                        all_chapters.append({
                            'title': text,
                            'url': (BASE_URL + href) if href.startswith('/') else href
                        })

            # Fallback: try novel page
            if not all_chapters:
                print(f'  No chapters from list, trying novel page...')
                resp = session.fetch(novel['url'], wait=2000)
                for link in resp.css('a[href]'):
                    href = link.attrib.get('href', '')
                    text = (link.text or '').strip()
                    if f'/book/{novel["novel_id"]}/' in href and text:
                        all_chapters.append({
                            'title': text,
                            'url': (BASE_URL + href) if href.startswith('/') else href
                        })

            print(f'  Chapters found: {len(all_chapters)}')

            if not all_chapters:
                print(f'  ERROR: No chapters, skipping')
                continue

            # Save index
            with open(os.path.join(novel_dir, '_index.txt'), 'w', encoding='utf-8') as f:
                f.write(f'Book: {novel["title"]}\nID: {novel["novel_id"]}\nTotal: {len(all_chapters)}\n\n')
                for ci, ch in enumerate(all_chapters, 1):
                    f.write(f'{ci:>4}. {ch["title"]}\n')

            # Fetch each chapter
            success = 0
            for ci, chapter in enumerate(all_chapters, 1):
                sys.stdout.write(f'    [{ci}/{len(all_chapters)}] {chapter["title"][:35]} ... ')
                sys.stdout.flush()

                try:
                    random_delay()
                    ch_resp = session.fetch(chapter['url'], wait=1500, timeout=30000)

                    if ch_resp.status != 200:
                        print(f'HTTP {ch_resp.status}')
                        continue

                    content = extract_text_content(ch_resp)

                    if not content or len(content) < 30:
                        print(f'EMPTY')
                        continue

                    ch_title = safe_filename(chapter['title'])
                    ch_file = os.path.join(novel_dir, f'{ci:04d}_{ch_title}.txt')
                    with open(ch_file, 'w', encoding='utf-8') as f:
                        f.write(f'Title: {chapter["title"]}\nBook: {novel["title"]}\n\n{"="*60}\n\n{content}')

                    success += 1
                    print(f'OK ({len(content)}c)')

                except Exception as e:
                    print(f'ERR: {e}')
                    time.sleep(5)

            print(f'  Saved {success}/{len(all_chapters)} chapters')

        except Exception as e:
            print(f'  FATAL: {e}')
            continue

print(f'\n{"="*60}')
print('DONE!')
print(f'{"="*60}')
