"""
AI淘宝比价助手 - 主入口

功能流程:
  1. 用户输入搜索关键词 + 需求描述
  2. 爬虫搜索淘宝 → 获取商品列表
  3. (可选) 提取详情页SKU规格 + 价格
  4. AI引擎分析 → 智能比价 → 过滤低价陷阱 → 推荐最佳选择

用法:
  python app.py "香薰" "想买香薰机搭配香薰液" --pages 1 --deep
  python app.py "笔记本电脑" --pages 2
  python app.py --interactive  交互模式
"""
import sys
import json
import argparse
from taobao_scraper import search_and_scrape
from ai_engine import ai_compare, ai_compare_simple
from prompts import COMPARISON_PROMPT, build_custom_prompt


def format_products_for_ai(data: dict) -> str:
    """将爬虫数据格式化为AI可以分析的文本"""
    lines = []
    lines.append(f"搜索词: {data['keyword']}")
    lines.append(f"共 {len(data['products'])} 个商品\n")

    for i, p in enumerate(data['products'], 1):
        price_range = f"¥{p['price_min']:.0f}"
        if p['price_max'] and p['price_max'] != p['price_min']:
            price_range += f" ~ ¥{p['price_max']:.0f}"

        lines.append(f"--- 商品 {i} ---")
        lines.append(f"标题: {p['title']}")
        lines.append(f"价格: {price_range}")
        lines.append(f"店铺: {p['shop_name']} ({p['shop_category']})")
        lines.append(f"销量: {p['sales']}")
        lines.append(f"榜单: {p['rank']}")
        lines.append(f"标签: {', '.join(p['tags']) if p['tags'] else '无'}")

        # 如果有SKU数据
        item_id = p.get('item_id', '')
        if item_id and item_id in data.get('skus', {}):
            skus = data['skus'][item_id]
            lines.append(f"SKU规格 ({len(skus)}种):")
            for sku in skus[:10]:
                lines.append(f"  - {sku['specs']}: ¥{sku['price']:.2f}")
            if len(skus) > 10:
                lines.append(f"  ... 还有 {len(skus)-10} 个规格")

        lines.append("")

    return '\n'.join(lines)


def format_products_as_json(data: dict) -> str:
    """将爬虫数据格式化为JSON供AI分析"""
    products_simple = []
    for p in data['products']:
        item_id = p.get('item_id', '')
        skus = data.get('skus', {}).get(item_id, [])

        prod = {
            "标题": p['title'],
            "最低价": p['price_min'],
            "最高价": p['price_max'],
            "价格显示": p['price_display'],
            "店铺": p['shop_name'],
            "店铺类型": p['shop_category'],
            "销量": p['sales'],
            "榜单": p['rank'],
            "标签": p['tags'],
        }
        if skus:
            prod["所有规格"] = [
                {"规格": s['specs'], "价格": s['price'], "库存": s['stock']}
                for s in skus[:15]
            ]
        products_simple.append(prod)

    return json.dumps({
        "搜索词": data['keyword'],
        "商品数量": len(data['products']),
        "商品列表": products_simple,
    }, ensure_ascii=False, indent=2)


def run_single(keyword: str, user_notes: str = "",
               max_pages: int = 1, scrape_detail: bool = False,
               use_json: bool = True):
    """单次搜索+比价流程"""
    # 1. 爬取数据
    data = search_and_scrape(
        keyword=keyword,
        max_pages=max_pages,
        scrape_detail=scrape_detail,
        max_details=5,
    )

    if not data['products']:
        print("❌ 没有搜索到任何商品")
        return

    # 2. 格式化数据
    if use_json:
        product_text = format_products_as_json(data)
    else:
        product_text = format_products_for_ai(data)

    # 3. 构建提示词
    prompt = build_custom_prompt(keyword, user_notes)

    # 4. AI比价
    print(f"\n{'='*60}")
    print(f"  AI 智能比价分析中...")
    print(f"{'='*60}\n")

    result = ai_compare_simple(prompt, product_text)

    # 5. 输出结果
    print(f"\n{'='*60}")
    print(f"  📊 比价结果 (模型: {result['model_used']})")
    print(f"{'='*60}\n")

    # 尝试解析JSON结果
    raw = result['result']
    try:
        # 去掉可能的 ```json ... ``` 包裹
        cleaned = raw.strip()
        if cleaned.startswith('```'):
            cleaned = cleaned.split('\n', 1)[1]
            cleaned = cleaned.rsplit('\n', 1)[0]
            if cleaned.endswith('```'):
                cleaned = cleaned[:-3]
        parsed = json.loads(cleaned)
        print(json.dumps(parsed, ensure_ascii=False, indent=2))
    except (json.JSONDecodeError, IndexError):
        print(raw)

    # 6. 保存结果到文件
    output = {
        "keyword": keyword,
        "user_notes": user_notes,
        "model_used": result['model_used'],
        "fallback_chain": result['fallback_chain'],
        "ai_analysis": result['result'],
        "product_count": len(data['products']),
        "products": data['products'],
        "skus": {k: v for k, v in data.get('skus', {}).items()},
    }

    filename = f"compare_result_{keyword}.json"
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"\n📁 结果已保存到: {filename}")


def run_interactive():
    """交互模式"""
    print("\n" + "★" * 50)
    print("  AI 淘宝智能比价助手")
    print("  多模型级联 + 低价陷阱过滤")
    print("★" * 50)

    while True:
        print()
        keyword = input("🔍 搜索商品 (输入 q 退出): ").strip()
        if keyword.lower() in ('q', 'quit', 'exit'):
            break
        if not keyword:
            continue

        notes = input("📝 你的需求 (如'要带蓝牙功能的', 直接回车跳过): ").strip()

        pages_str = input("📄 搜索页数 (默认1页, 直接回车=1): ").strip()
        pages = int(pages_str) if pages_str.isdigit() else 1

        detail_str = input("🔬 爬取详情页SKU? (y/n, 默认n): ").strip().lower()
        scrape_detail = detail_str == 'y'

        run_single(keyword, notes, max_pages=pages, scrape_detail=scrape_detail)

    print("\n👋 再见!")


# ===================== 命令行入口 =====================

def main():
    parser = argparse.ArgumentParser(
        description="AI淘宝比价助手 - 智能识别商品规格，过滤低价陷阱",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python app.py "香薰"                           # 简单搜索+AI比价
  python app.py "香薰" "想买香薰机"              # 带需求描述
  python app.py "笔记本" --pages 2                # 多页搜索
  python app.py "笔记本" --deep                   # 爬取详情页SKU
  python app.py --interactive                     # 交互模式
        """
    )
    parser.add_argument("keyword", nargs="?", default="", help="搜索关键词")
    parser.add_argument("notes", nargs="?", default="", help="用户需求描述")
    parser.add_argument("--pages", type=int, default=1, help="搜索页数")
    parser.add_argument("--deep", action="store_true", help="爬取详情页SKU")
    parser.add_argument("--interactive", "-i", action="store_true", help="交互模式")
    parser.add_argument("--text", action="store_true", help="使用文本格式而非JSON")

    args = parser.parse_args()

    if args.interactive or not args.keyword:
        run_interactive()
    else:
        run_single(
            keyword=args.keyword,
            user_notes=args.notes,
            max_pages=args.pages,
            scrape_detail=args.deep,
            use_json=not args.text,
        )


if __name__ == "__main__":
    main()
