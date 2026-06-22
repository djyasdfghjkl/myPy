"""
淘宝商品爬虫 - 搜索 + 多规格SKU抓取

功能:
1. 搜索淘宝商品，提取列表信息
2. 访问商品详情页，提取完整SKU规格和价格
3. 输出结构化数据供AI比价

依赖:
  - scrapling (DynamicFetcher)
  - Python 3.8+
"""
import re
import json
import time
import urllib.parse
from typing import Optional
from scrapling.fetchers import DynamicFetcher


# ===================== 搜索爬虫 =====================

def build_search_url(keyword: str, page: int = 1) -> str:
    """构建淘宝SEM搜索URL"""
    encoded = urllib.parse.quote(keyword)
    return (
        'https://uland.taobao.com/sem/tbsearch'
        f'?keyword={encoded}'
        f'&page={page}'
        '&refpid=mm_26632360_8858797_29866178'
        '&tab=all'
        '&bc_fl_src=tbsite_RfDql8UI'
        '&channelSrp=360Somama'
        '&spm=tbpc.pc_sem_alimama%2Fa.201867-main.d2_first.7f9f2a898sJHYG'
    )


def parse_price(price_elem) -> dict:
    """
    从价格元素中提取价格信息
    返回: {"min_price": float, "max_price": Optional[float], "display": str}
    """
    try:
        # 搜索页通常显示单个价格 ¥628.00 或范围 ¥200.00 - ¥500.00
        price_text = price_elem.text_content().strip()
        # 查找所有价格数字
        prices = re.findall(r'[\d,]+\.?\d*', price_text.replace(',', ''))
        prices = [float(p) for p in prices if p]

        if len(prices) == 0:
            return {"min_price": 0, "max_price": None, "display": price_text}
        elif len(prices) == 1:
            return {"min_price": prices[0], "max_price": prices[0], "display": price_text}
        else:
            return {"min_price": min(prices), "max_price": max(prices), "display": price_text}
    except Exception:
        return {"min_price": 0, "max_price": None, "display": ""}


def extract_shop_category(shop_name: str) -> str:
    """判断店铺类型"""
    if not shop_name:
        return "unknown"
    if "天猫" in shop_name or "旗舰店" in shop_name:
        return "天猫旗舰店"
    elif "专卖店" in shop_name:
        return "天猫专卖店"
    elif "专营店" in shop_name:
        return "天猫专营店"
    else:
        return "淘宝店"


def scrape_search_results(keyword: str, max_pages: int = 1) -> list:
    """
    爬取淘宝搜索结果

    参数:
        keyword: 搜索关键词
        max_pages: 最大页数（每页约40-60个商品）

    返回:
        [{
            "item_id": "商品ID",
            "title": "商品标题",
            "price_min": 最低价,
            "price_max": 最高价或None,
            "price_display": "显示价格",
            "shop_name": "店铺名",
            "shop_category": "店铺类型",
            "sales": "销量信息",
            "rank": "排行榜信息",
            "tags": ["标签1", "退货宝", "包邮"],
            "sku_hint": "从标题/标签提取的规格线索",
            "detail_url": "详情页链接"
        }]
    """
    fetcher = DynamicFetcher()
    all_products = []

    for page in range(1, max_pages + 1):
        url = build_search_url(keyword, page)
        print(f"📄 正在搜索第 {page} 页: {keyword}")

        try:
            resp = fetcher.fetch(url, block_ads=True, timeout=60000, wait=3000, headless=True)
            if resp.status != 200:
                print(f"  ⚠️ 搜索页返回状态码: {resp.status}")
                continue

            cards = resp.css('[id^="item_id_"]')
            print(f"  找到 {len(cards)} 个商品卡片")

            for card in cards:
                try:
                    product = _parse_search_card(card)
                    if product and product.get("title"):
                        all_products.append(product)
                except Exception as e:
                    continue

            print(f"  ✅ 第 {page} 页提取 {len(all_products)} 个商品 (累计)")
            time.sleep(2)  # 页间延迟

        except Exception as e:
            print(f"  ❌ 搜索页 {page} 失败: {e}")
            continue

    print(f"\n📊 总共获取到 {len(all_products)} 个商品")
    return all_products


def _parse_search_card(card) -> Optional[dict]:
    """解析单个搜索结果卡片"""
    texts = []
    for child in card.css('*'):
        t = (child.text or '').strip()
        if t and len(t) > 1:
            texts.append(t)

    if not texts:
        return None

    # --- 提取标题 ---
    title_el = card.css('.Title--title--wJY8TeA')
    title = ""
    if title_el:
        title = title_el[0].text_content().strip()
    if not title:
        for t in texts:
            if len(t) > 10 and '¥' not in t:
                title = t
                break

    # --- 提取价格 ---
    price_el = card.css('.Price--priceWrapper--sQKRJAz')
    price_info = parse_price(price_el[0]) if price_el else {"min_price": 0, "max_price": None, "display": ""}

    # --- 提取店铺 ---
    shop_el = card.css('.ShopInfo--shopNameText--kxQC2cC')
    shop_name = shop_el[0].text_content().strip() if shop_el else ""
    if not shop_name:
        for t in texts:
            if any(kw in t for kw in ['旗舰店', '专营店', '专卖店', '企业店']):
                shop_name = t
                break

    # --- 提取销量/回头客 ---
    sales = ""
    sales_el = card.css('.ShopInfo--shopTagText--mgZyMDA')
    if sales_el:
        sales = sales_el[0].text_content().strip()
    if not sales:
        for t in texts:
            if any(kw in t for kw in ['人付款', '人收货', '成交', '回头客']):
                sales = t
                break

    # --- 提取标签 ---
    tags = []
    tag_els = card.css('.SalesPoint--subIconWrapper--qJH48u6 span')
    for el in tag_els:
        t = el.text_content().strip()
        if t:
            tags.append(t)

    # --- 排行榜 ---
    rank = ""
    rank_el = card.css('.Abstract--rankTitle--jmPcgCc')
    if rank_el:
        rank = rank_el[0].text_content().strip()

    # --- 提取可能的规格线索 ---
    # 从标题中提取规格关键词（内存、容量、尺寸等）
    spec_keywords = ['GB', 'TB', 'G', '寸', '英寸', 'cm', 'ml', 'L', 'g', 'kg']
    sku_hints = []
    for t in texts:
        for kw in spec_keywords:
            if kw in t and len(t) < 30:
                sku_hints.append(t)
                break

    # --- 提取 item_id ---
    item_id = ""
    for attr in ['id', 'data-spm']:
        val = card.attrib.get(attr, '')
        if val:
            m = re.search(r'item_id_(\d+)', val)
            if m:
                item_id = m.group(1)
                break

    # --- 提取详情页 URL ---
    # 从 href 中提取 item_id 对应的链接
    detail_url = ""
    parent = card
    # 卡片本身是一个 <a> 标签，其 href 就是详情链接
    href = card.attrib.get('href', '')
    if href:
        detail_url = href

    return {
        "item_id": item_id,
        "title": title,
        "price_min": price_info["min_price"],
        "price_max": price_info["max_price"],
        "price_display": price_info["display"],
        "shop_name": shop_name,
        "shop_category": extract_shop_category(shop_name),
        "sales": sales,
        "rank": rank,
        "tags": tags,
        "sku_hints": sku_hints,
        "detail_url": detail_url,
    }


# ===================== 商品详情页SKU爬虫 =====================

def scrape_product_skus(detail_url: str, retries: int = 2) -> list:
    """
    爬取商品详情页的SKU规格和价格

    淘宝商品详情页通常会内嵌 SKU 数据在 JS 变量中:
      - `skuMap` JSON: SKU ID 到 价格/库存 的映射
      - `skuList` JSON: SKU 属性列表
      - `data-sku` 属性: 部分页面

    参数:
        detail_url: 商品详情页链接

    返回:
        [{"sku_id": "", "specs": "规格描述", "price": 0.0, "stock": 0}]
    """
    if not detail_url:
        return []

    fetcher = DynamicFetcher()
    skus = []

    for attempt in range(retries + 1):
        try:
            print(f"    🔍 访问详情页 (尝试 {attempt + 1})...")
            resp = fetcher.fetch(detail_url, timeout=45000, wait=5000, headless=True)

            html = resp.body.decode('utf-8', errors='replace')

            # --- 尝试方法1: 提取 window.skuMap ---
            sku_data = _extract_sku_from_js(html)
            if sku_data:
                skus.extend(sku_data)
                print(f"    ✅ 从 JS 变量提取到 {len(sku_data)} 个SKU")
                return skus

            # --- 尝试方法2: 提取 data-sku 属性 ---
            sku_data = _extract_sku_from_data_attr(html)
            if sku_data:
                skus.extend(sku_data)
                print(f"    ✅ 从 data-sku 提取到 {len(sku_data)} 个SKU")
                return skus

            # --- 尝试方法3: 解析页面中的规格选择器 ---
            sku_data = _extract_sku_from_dom(resp)
            if sku_data:
                skus.extend(sku_data)
                print(f"    ✅ 从 DOM 提取到 {len(sku_data)} 个SKU")
                return skus

            print(f"    ⚠️ 未找到SKU数据")

        except Exception as e:
            print(f"    ❌ 详情页抓取失败: {e}")
            time.sleep(3)

    return skus


def _extract_sku_from_js(html: str) -> list:
    """从页面内嵌JS变量提取SKU"""
    skus = []

    # 模式1: window.skuMap = {...}
    patterns = [
        r'skuMap\s*=\s*({.*?});',
        r'data-sku\s*=\s*\'({.*?})\'',
        r'"skuMap":\s*({.*?})[,}]',
        r'valItemInfo\s*:\s*({.*?}}),',
    ]

    for pat in patterns:
        m = re.search(pat, html, re.DOTALL)
        if m:
            try:
                raw = m.group(1)
                # 修复可能的 JS 不规范 JSON
                raw = re.sub(r"'", '"', raw)
                raw = re.sub(r',(\s*[}\]])', r'\1', raw)
                data = json.loads(raw)
                if isinstance(data, dict):
                    for sku_id, info in data.items():
                        if isinstance(info, dict):
                            price = info.get('price', info.get('skuPrice', 0))
                            names = info.get('names', info.get('skuName', ''))
                            stock = info.get('stock', info.get('quantity', 0))
                            skus.append({
                                "sku_id": str(sku_id),
                                "specs": str(names),
                                "price": float(price) if price else 0,
                                "stock": int(stock) if stock else 0,
                            })
                    if skus:
                        return skus
            except:
                continue

    return skus


def _extract_sku_from_data_attr(html: str) -> list:
    """从 HTML data-sku 属性提取"""
    skus = []
    # 匹配 <... data-sku="..."> 或 data-sku='...'
    for m in re.finditer(r'data-sku\s*=\s*["\']({.*?})["\']', html):
        try:
            raw = m.group(1)
            raw = re.sub(r"'", '"', raw)
            data = json.loads(raw)
            if isinstance(data, dict):
                skus.append({
                    "sku_id": data.get("skuId", ""),
                    "specs": data.get("spec", ""),
                    "price": float(data.get("price", 0)),
                    "stock": int(data.get("stock", 0)),
                })
        except:
            continue
    return skus


def _extract_sku_from_dom(resp) -> list:
    """从页面DOM中的规格选择器提取（兜底方案）"""
    skus = []
    try:
        # 尝试找规格选择区域
        sku_selectors = resp.css('.sku-selector, .sku-area, [class*="sku"]')
        if not sku_selectors:
            return skus

        # 找价格显示区域
        price_text = resp.css('.tm-price, .tb-rmb-num, .price-content')
        # 这是一个兜底方法，可靠性有限
        pass
    except:
        pass
    return skus


# ===================== 综合爬取 =====================

def search_and_scrape(keyword: str, max_pages: int = 1,
                      scrape_detail: bool = False, max_details: int = 5) -> dict:
    """
    完整爬取流程：搜索 → (可选)详情页SKU

    参数:
        keyword: 搜索关键词
        max_pages: 搜索页数
        scrape_detail: 是否爬取详情页获取SKU
        max_details: 最多爬取多少详情页

    返回:
        {
            "keyword": "搜索词",
            "products": [...],  # 搜索列表
            "skus": { "item_id_xxx": [...SKU数组...] }  # 详情页SKU
        }
    """
    print(f"\n{'='*60}")
    print(f"  淘宝比价 - 搜索: {keyword}")
    print(f"{'='*60}")

    # 1. 搜索
    products = scrape_search_results(keyword, max_pages)

    # 2. 可选：爬取详情页SKU
    all_skus = {}
    if scrape_detail and products:
        # 只爬取前N个，按销量排序
        top_products = sorted(products,
                              key=lambda p: p.get("price_min", 0) or 0)[:max_details]

        print(f"\n{'='*60}")
        print(f"  爬取 {len(top_products)} 个商品详情页的SKU数据...")
        print(f"{'='*60}")

        for i, prod in enumerate(top_products):
            item_id = prod.get("item_id", f"item_{i}")
            title_short = prod.get("title", "?")[:30]

            print(f"\n  [{i+1}/{len(top_products)}] {title_short}...")
            skus = scrape_product_skus(prod.get("detail_url", ""))
            if skus:
                all_skus[item_id] = skus
                print(f"    SKU数量: {len(skus)}")
                for sku in skus[:5]:
                    print(f"      - {sku['specs']}: ¥{sku['price']}")
                if len(skus) > 5:
                    print(f"      ... 还有 {len(skus)-5} 个SKU")

    return {
        "keyword": keyword,
        "products": products,
        "skus": all_skus,
    }


# ===================== 主函数（测试用） =====================

if __name__ == "__main__":
    import sys
    keyword = sys.argv[1] if len(sys.argv) > 1 else "笔记本电脑"
    result = search_and_scrape(keyword, max_pages=1, scrape_detail=False)

    # 简单打印
    print(f"\n{'='*60}")
    print(f"结果: {result['keyword']} - {len(result['products'])} 个商品")
    print(f"{'='*60}")
    for i, p in enumerate(result['products'][:10], 1):
        price_range = f"¥{p['price_min']:.0f}"
        if p['price_max'] and p['price_max'] != p['price_min']:
            price_range += f" - ¥{p['price_max']:.0f}"
        print(f"{i:>3}. {price_range:>15} | {p['shop_name'][:12]:12} | {p['title'][:40]}")
