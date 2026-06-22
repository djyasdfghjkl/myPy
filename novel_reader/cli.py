"""
小说阅读器 - 命令行版本 (PC端可直接使用)
功能: 搜索小说 / 查看章节列表 / 阅读正文 / 下载TXT
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scraper import NovelScraper

APP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CACHE_DIR = os.path.join(APP_DIR, "cache")
DOWNLOAD_DIR = os.path.join(APP_DIR, "downloads")
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

scraper = NovelScraper(cache_dir=CACHE_DIR)


def show_chapters(chapters):
    print(f"\n  共 {len(chapters)} 章:")
    for i, ch in enumerate(chapters):
        print(f"  [{i+1:2d}] {ch['title']}")


def read_chapter(chapters):
    while True:
        try:
            idx = input("\n  输入章节编号阅读 (0返回): ").strip()
            if idx == '0' or idx == '':
                return
            idx = int(idx) - 1
            if 0 <= idx < len(chapters):
                print(f"\n  正在加载: {chapters[idx]['title']}...")
                data = scraper.get_chapter_content(chapters[idx]['url'])
                print(f"\n{'='*50}")
                print(f"  {data['title']}")
                print(f"{'='*50}\n")
                # 分页显示
                lines = data['content'].split('\n')
                page_size = 30
                page = 0
                while page * page_size < len(lines):
                    for line in lines[page*page_size:(page+1)*page_size]:
                        print(f"  {line}")
                    remaining = len(lines) - (page+1)*page_size
                    if remaining > 0:
                        cmd = input(f"\n  --- 还有{remaining}行, 回车继续, q返回 --- ")
                        if cmd.strip().lower() == 'q':
                            break
                    page += 1
            else:
                print("  编号无效")
        except ValueError:
            print("  请输入数字")
        except KeyboardInterrupt:
            return


def download_all(chapters, tag_slug):
    novel_name = chapters[0]['title'].rsplit(' ', 1)[0] if chapters else tag_slug
    filepath = os.path.join(DOWNLOAD_DIR, f"{novel_name}.txt")
    print(f"\n  开始下载: {novel_name} ({len(chapters)}章)")
    print(f"  保存到: {filepath}")

    def progress(i, total, title):
        pct = (i+1)/total*100
        bar = '#' * int(pct//5) + '-' * (20-int(pct//5))
        print(f"\r  [{bar}] {pct:.0f}% {title[:30]}    ", end='', flush=True)

    scraper.download_novel(tag_slug, DOWNLOAD_DIR, progress_cb=progress)
    print(f"\n  下载完成! 文件: {filepath}")


def download_single(chapters):
    try:
        idx = input("\n  输入章节编号下载 (0返回): ").strip()
        if idx == '0' or idx == '':
            return
        idx = int(idx) - 1
        if 0 <= idx < len(chapters):
            print(f"  下载中: {chapters[idx]['title']}...")
            path = scraper.download_chapter(chapters[idx]['url'], DOWNLOAD_DIR)
            print(f"  已保存: {path}")
    except ValueError:
        print("  请输入数字")


def search():
    keyword = input("\n  输入搜索关键词: ").strip()
    if not keyword:
        return
    print(f"  搜索中: {keyword}...")
    results = scraper.search(keyword)
    if not results:
        print("  未找到结果")
        return

    print(f"\n  搜索结果 ({len(results)}条):")
    for i, r in enumerate(results):
        print(f"  [{i+1:2d}] {r['title']}")
        if r['excerpt']:
            print(f"       {r['excerpt'][:80]}...")

    print("\n  提示: 复制标题中的tag slug 可在主菜单按2查看全部章节")


def main():
    print("=" * 55)
    print("  Novel Reader v1.0")
    print("  爬取自: crazyhome2000.com")
    print("=" * 55)

    current_chapters = []
    current_tag = ""

    while True:
        print("\n" + "-" * 55)
        print("  [1] 搜索小说")
        print("  [2] 输入tag查看章节列表")
        print("  [3] 阅读章节")
        print("  [4] 下载单章TXT")
        print("  [5] 下载全本TXT")
        print("  [0] 退出")

        if current_chapters:
            print(f"\n  当前已加载: {len(current_chapters)} 章")

        choice = input("\n  选择操作: ").strip()

        if choice == '1':
            search()
        elif choice == '2':
            tag = input("  输入tag slug (如 %e6%88%91%e7%9a%84...): ").strip()
            if tag:
                print(f"  获取章节列表中...")
                current_tag = tag
                current_chapters = scraper.get_chapters_by_tag(tag)
                show_chapters(current_chapters)
        elif choice == '3':
            if current_chapters:
                read_chapter(current_chapters)
            else:
                print("  请先加载章节列表 (按2)")
        elif choice == '4':
            if current_chapters:
                download_single(current_chapters)
            else:
                print("  请先加载章节列表 (按2)")
        elif choice == '5':
            if current_chapters and current_tag:
                download_all(current_chapters, current_tag)
            else:
                print("  请先加载章节列表 (按2)")
        elif choice in ('0', 'q', 'Q'):
            print("  再见!")
            break
        else:
            print("  无效选择")


if __name__ == "__main__":
    main()
