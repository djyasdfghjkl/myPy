"""
小说爬取模块 - 爬取 crazyhome2000.com 的小说内容
"""
import re
import os
import json
import time
from urllib.parse import quote, unquote
from typing import List, Dict, Optional
import requests
from bs4 import BeautifulSoup


class NovelScraper:
    BASE_URL = "https://www.crazyhome2000.com"

    def __init__(self, cache_dir: str = ""):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': (
                'Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 '
                '(KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36'
            ),
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })
        self.cache_dir = cache_dir
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    def _fetch(self, url: str) -> Optional[str]:
        try:
            resp = self.session.get(url, timeout=15)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            print(f"[fail] {url}: {e}")
            return None

    # ===== 章节列表 =====

    def get_chapters_by_tag(self, tag_slug: str) -> List[Dict]:
        """通过tag页获取小说所有章节, 自动翻页"""
        url = f"{self.BASE_URL}/tag/{tag_slug}/"
        chapters = []
        page = 1
        while True:
            page_url = url if page == 1 else f"{url}page/{page}/"
            html_text = self._fetch(page_url)
            if not html_text:
                break
            soup = BeautifulSoup(html_text, 'html.parser')

            # 方式1: 找article标签内的标题
            articles = soup.select('article')
            found = False
            if articles:
                for article in articles:
                    title_el = article.select_one('h2 a, h3 a, .entry-title a')
                    if title_el:
                        chapters.append({
                            'title': title_el.get_text(strip=True),
                            'url': title_el['href'],
                        })
                        found = True

            # 方式2: 没有article时, 找h2/h3里的a链接(指向本站文章)
            if not found:
                for h in soup.find_all(['h2', 'h3']):
                    link = h.find('a', href=True)
                    if link and self.BASE_URL in link['href']:
                        title = link.get_text(strip=True)
                        if title and len(title) > 5:
                            chapters.append({
                                'title': title,
                                'url': link['href'],
                            })
                            found = True

            if not found:
                break
            next_link = soup.select_one('a.next.page-numbers, .nav-previous a')
            if next_link and next_link.get('href'):
                page += 1
            else:
                break
        return self._sort_chapters(chapters)

    def _sort_chapters(self, chapters: List[Dict]) -> List[Dict]:
        def key_fn(ch):
            t = ch['title']
            is_if = 'IF' in t or 'if' in t.lower()
            is_tr = '同人' in t or '续' in t
            m = re.search(r'(\d+)', t)
            num = int(m.group(1)) if m else 999
            if is_if:
                return (1, num)
            elif is_tr:
                return (2, num)
            return (0, num)
        return sorted(chapters, key=key_fn)

    # ===== 获取正文 =====

    def get_chapter_content(self, url: str) -> Dict:
        cache_key = self._url_to_cache_key(url)
        cached = self._load_cache(cache_key)
        if cached:
            return cached

        html_text = self._fetch(url)
        if not html_text:
            return {"title": "", "content": "", "url": url}

        soup = BeautifulSoup(html_text, 'html.parser')

        # 标题
        title = ""
        title_el = soup.select_one('h1.entry-title, h1.post-title, h1')
        if title_el:
            title = title_el.get_text(strip=True)

        # 正文
        content = ""
        for sel in ['.entry-content', '.post-content', '.article-content', '.content', 'article']:
            content_el = soup.select_one(sel)
            if content_el:
                content = self._clean_content(content_el)
                if content:
                    break

        if not content:
            article = soup.select_one('article')
            if article:
                paragraphs = article.find_all('p')
                content = '\n\n'.join(
                    p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)
                )

        result = {"title": title, "content": content, "url": url}
        self._save_cache(cache_key, result)
        return result

    def _clean_content(self, content_el) -> str:
        # 删除无关元素
        for sel in ['script', 'style', 'noscript', '.sharedaddy', '.share-end',
                    '.sd-sharing-enabled', '.wpcnt', '.wpd-rating',
                    '.yarpp-related', '.crp_related', '.navigation',
                    '.nav-links', '.comments-area', '#comments',
                    '.post-navigation', '[class*="bookmark"]',
                    '[class*="share"]', '[class*="social"]',
                    '[class*="related"]', 'div[class*="rating"]',
                    '.sd-block', '.sd-content']:
            for el in content_el.select(sel):
                el.decompose()

        paragraphs = []
        for p in content_el.find_all('p'):
            text = p.get_text(strip=True)
            if text and len(text) > 1:
                paragraphs.append(text)

        if not paragraphs:
            raw = content_el.get_text(separator='\n', strip=True)
            for line in raw.split('\n'):
                line = line.strip()
                if line and len(line) > 1:
                    paragraphs.append(line)

        return '\n\n'.join(paragraphs)

    # ===== 搜索 =====

    def search(self, keyword: str) -> List[Dict]:
        search_url = f"{self.BASE_URL}/?s={quote(keyword)}"
        html_text = self._fetch(search_url)
        if not html_text:
            return []

        soup = BeautifulSoup(html_text, 'html.parser')
        results = []

        # 方式1: article标签
        for article in soup.select('article, .post'):
            title_el = article.select_one('h2 a, h3 a, .entry-title a, h1 a')
            if not title_el:
                continue
            excerpt_el = article.select_one('.entry-summary, .entry-content p, .excerpt')
            excerpt = excerpt_el.get_text(strip=True)[:200] if excerpt_el else ""
            results.append({
                'title': title_el.get_text(strip=True),
                'url': title_el['href'],
                'excerpt': excerpt,
            })

        # 方式2: 没有article时, 从h2/h3中提取
        if not results:
            for h in soup.find_all(['h2', 'h3']):
                link = h.find('a', href=True)
                if link and self.BASE_URL in link['href']:
                    title = link.get_text(strip=True)
                    if title and len(title) > 5:
                        results.append({
                            'title': title,
                            'url': link['href'],
                            'excerpt': '',
                        })
        return results

    # ===== 下载 =====

    def download_novel(self, tag_slug: str, output_dir: str,
                       progress_cb=None) -> str:
        os.makedirs(output_dir, exist_ok=True)
        novel_name = unquote(tag_slug)
        chapters = self.get_chapters_by_tag(tag_slug)
        if not chapters:
            return ""

        filepath = os.path.join(output_dir, f"{novel_name}.txt")
        total = len(chapters)

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"{novel_name}\n\n")
            for i, ch in enumerate(chapters):
                if progress_cb:
                    progress_cb(i, total, ch['title'])
                data = self.get_chapter_content(ch['url'])
                f.write(f"{'='*40}\n")
                f.write(f"  {data['title']}\n")
                f.write(f"{'='*40}\n\n")
                f.write(data['content'])
                f.write("\n\n")
                time.sleep(0.5)
        return filepath

    # ===== 缓存 =====

    def _url_to_cache_key(self, url: str) -> str:
        if not self.cache_dir:
            return ""
        return re.sub(r'[^a-zA-Z0-9]', '_', url)[:200]

    def _load_cache(self, key: str) -> Optional[Dict]:
        if not key or not self.cache_dir:
            return None
        path = os.path.join(self.cache_dir, f"{key}.json")
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return None

    def _save_cache(self, key: str, data: Dict):
        if not key or not self.cache_dir:
            return
        path = os.path.join(self.cache_dir, f"{key}.json")
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass
