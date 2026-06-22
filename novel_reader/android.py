"""
小说阅读器 - 安卓精简版 (兼容 Pydroid3 / QPython)
专为安卓手机优化, 无需Kivy, 纯文本终端UI
"""
import os
import sys
import json
import time
from urllib.parse import quote, unquote
import requests
from bs4 import BeautifulSoup

# ==== 安卓存储路径 ====
BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)) if '__file__' in dir() else '/storage/emulated/0/novel_reader', 'data')
CACHE_DIR = os.path.join(BASE_DIR, 'cache')
DL_DIR = os.path.join(BASE_DIR, 'downloads')
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(DL_DIR, exist_ok=True)


class NovelScraper:
    """小说爬取核心 (精简版)"""

    BASE_URL = "https://www.crazyhome2000.com"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/125.0.0.0 Mobile Safari/537.36',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })

    def _get(self, url, timeout=15):
        try:
            return self.session.get(url, timeout=timeout).text
        except Exception as e:
            print(f"  网络错误: {e}")
            return None

    # ===== 章节列表 =====

    def get_chapters(self, tag_slug):
        url = f"{self.BASE_URL}/tag/{tag_slug}/"
        html = self._get(url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        chapters = []

        for h in soup.find_all(['h2', 'h3']):
            link = h.find('a', href=True)
            if link and self.BASE_URL in link['href']:
                title = link.get_text(strip=True)
                if title and len(title) > 5:
                    chapters.append({'title': title, 'url': link['href']})

        return self._sort(chapters)

    def _sort(self, chapters):
        import re

        def key_fn(ch):
            t = ch['title']
            is_if = 'IF' in t
            is_tr = '\u540c\u4eba' in t
            m = re.search(r'(\d+)', t)
            num = int(m.group(1)) if m else 999
            return (1 if is_if else 2 if is_tr else 0, num)

        return sorted(chapters, key=key_fn)

    # ===== 正文 =====

    def get_content(self, url):
        # 缓存
        cache_key = url.replace('/', '_').replace(':', '_')[:200]
        cache_file = os.path.join(CACHE_DIR, f"{cache_key}.json")
        if os.path.exists(cache_file):
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass

        html = self._get(url)
        if not html:
            return {"title": "", "content": "", "url": url}

        soup = BeautifulSoup(html, 'html.parser')
        title = ""
        title_el = soup.select_one('h1.entry-title, h1')
        if title_el:
            title = title_el.get_text(strip=True)

        content = ""
        for sel in ['.entry-content', '.post-content', 'article']:
            el = soup.select_one(sel)
            if el:
                content = self._clean(el)
                if content:
                    break

        if not content:
            article = soup.select_one('article')
            if article:
                content = '\n\n'.join(p.get_text(strip=True) for p in article.find_all('p') if p.get_text(strip=True))

        result = {"title": title, "content": content, "url": url}
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False)
        except Exception:
            pass

        return result

    def _clean(self, content_el):
        for sel in ['script', 'style', '.sharedaddy', '.share-end', '.wpcnt', '.wpd-rating',
                    '.yarpp-related', '.navigation', '.comments-area', '.post-navigation',
                    '[class*="bookmark"]', '[class*="share"]', '[class*="social"]',
                    '[class*="related"]', '.sd-block']:
            for el in content_el.select(sel):
                el.decompose()

        paras = []
        for p in content_el.find_all('p'):
            t = p.get_text(strip=True)
            if t and len(t) > 1:
                paras.append(t)

        if not paras:
            raw = content_el.get_text(separator='\n', strip=True)
            for line in raw.split('\n'):
                line = line.strip()
                if line and len(line) > 1:
                    paras.append(line)

        return '\n\n'.join(paras)

    # ===== 搜索 =====

    def search(self, keyword):
        url = f"{self.BASE_URL}/?s={quote(keyword)}"
        html = self._get(url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        results = []
        for h in soup.find_all(['h2', 'h3']):
            link = h.find('a', href=True)
            if link and self.BASE_URL in link['href']:
                title = link.get_text(strip=True)
                if title and len(title) > 3:
                    results.append({'title': title, 'url': link['href']})

        return results


# ===== 主程序 =====

scraper = NovelScraper()

current_chapters = []
current_tag = ""


def clear_screen():
    print("\n" * 3)


def read_novel(chapters):
    global current_chapters, current_tag
    if not chapters:
        return

    current_chapters = chapters
    show_chapters(chapters)

    while True:
        print("\n" + "-" * 40)
        print("  [1] 阅读章节  [2] 下载该章txt")
        print("  [3] 下载全本   [0] 返回菜单")
        ch = input("  选择: ").strip()

        if ch == '0':
            return
        elif ch == '1':
            read_chapter(chapters)
        elif ch == '2':
            download_one(chapters)
        elif ch == '3':
            download_book(chapters)
        else:
            pass


def show_chapters(chapters):
    print(f"\n  >>> 共{len(chapters)}章 <<<")
    for i, c in enumerate(chapters):
        print(f"  [{i+1:2d}] {c['title']}")


def read_chapter(chapters):
    try:
        n = input("  章节号: ").strip()
        idx = int(n) - 1
        if idx < 0 or idx >= len(chapters):
            print("  编号无效")
            return
    except ValueError:
        print("  无效输入")
        return

    print(f"  加载中: {chapters[idx]['title']}\n")
    data = scraper.get_content(chapters[idx]['url'])
    print(f"  {data['title']}\n  {'='*40}\n")

    content = data.get('content', '')
    if not content:
        print("  (无内容)")
        return

    # 分页显示
    lines = content.split('\n')
    page = 0
    page_size = 20
    while page * page_size < len(lines):
        for line in lines[page * page_size:(page + 1) * page_size]:
            print(f"  {line}")
        remain = len(lines) - (page + 1) * page_size
        if remain > 0:
            cmd = input(f"\n  --- {remain}行剩余, 回车继续 / q返回 --- ").strip().lower()
            if cmd == 'q':
                break
        page += 1


def download_one(chapters):
    try:
        n = input("  章节号: ").strip()
        idx = int(n) - 1
        if idx < 0 or idx >= len(chapters):
            return
        ch = chapters[idx]
        print(f"  下载中: {ch['title']}...")
        data = scraper.get_content(ch['url'])
        safe = ch['title'].replace('/', '_').replace(':', '_')[:50]
        fpath = os.path.join(DL_DIR, f"{safe}.txt")
        with open(fpath, 'w', encoding='utf-8') as f:
            f.write(f"{data['title']}\n{'='*40}\n\n{data['content']}")
        print(f"  已保存: {fpath}")
    except ValueError:
        print("  无效输入")


def download_book(chapters):
    if not chapters:
        return
    name = chapters[0]['title'].split(' ')[0] if chapters else "novel"
    fpath = os.path.join(DL_DIR, f"{name}({len(chapters)}章).txt")
    print(f"  下载全本: {len(chapters)}章 -> {fpath}")

    with open(fpath, 'w', encoding='utf-8') as f:
        f.write(f"{name}\n\n")
        for i, c in enumerate(chapters):
            print(f"\r  [{i+1}/{len(chapters)}] {c['title'][:20]}...  ", end='', flush=True)
            data = scraper.get_content(c['url'])
            f.write(f"{'='*40}\n  {data['title']}\n{'='*40}\n\n")
            f.write(data['content'] + '\n\n')
            time.sleep(0.3)

    print(f"\n  下载完成!")


def do_search():
    kw = input("  搜索关键词: ").strip()
    if not kw:
        return
    print(f"  搜索中: {kw}...")
    results = scraper.search(kw)
    if not results:
        print("  无结果")
        return

    print(f"\n  搜索结果 ({len(results)}条):")
    for i, r in enumerate(results):
        print(f"  [{i+1:2d}] {r['title'][:60]}")

    print("\n  提示: 选择编号可查看该章")
    try:
        n = input("  编号 (0跳过): ").strip()
        idx = int(n) - 1
        if 0 <= idx < len(results):
            print(f"  加载: {results[idx]['title'][:40]}...")
            data = scraper.get_content(results[idx]['url'])
            print(f"\n  {data['title']}\n  {'='*40}\n  {data['content'][:500]}...\n")
    except (ValueError, IndexError):
        pass


def main():
    global current_chapters, current_tag

    print("=" * 40)
    print("  Novel Reader v1.0")
    print("  小说阅读器 (安卓版)")
    print("=" * 40)

    while True:
        print("\n" + "-" * 40)
        print("  [1] 搜索小说")
        print("  [2] 输入tag获取章节")

        if current_chapters:
            print(f"  [3] 查看已加载的章节 (共{len(current_chapters)}章)")
            print("  [4] 阅读章节 / 下载")

        print("  [0] 退出")

        choice = input("\n  选择: ").strip()

        if choice == '1':
            do_search()
        elif choice == '2':
            tag = input("  tag (如 %e6%88%91%e7%9a%84...): ").strip()
            if tag:
                print("  获取章节中...")
                current_tag = tag
                current_chapters = scraper.get_chapters(tag)
                if current_chapters:
                    read_novel(current_chapters)
                else:
                    print("  未找到章节, 请检查tag")
        elif choice == '3' and current_chapters:
            read_novel(current_chapters)
        elif choice == '4' and current_chapters:
            read_novel(current_chapters)
        elif choice == '0':
            print("  再见!")
            break
        else:
            print("  无效选项")


if __name__ == "__main__":
    main()