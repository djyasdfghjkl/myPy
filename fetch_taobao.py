"""Extract structured product data from Taobao SEM page"""
import re
from scrapling.fetchers import DynamicFetcher

url = ('https://uland.taobao.com/sem/tbsearch'
       '?bc_fl_src=tbsite_RfDql8UI'
       '&channelSrp=360Somama'
       '&clk1=236ef486965fd9204685378e416bdd24'
       '&keyword=%E7%94%B5%E8%84%91'
       '&localImgKey=&page=1'
       '&q=%E7%94%B5%E8%84%91'
       '&qhclickid=691509d54ffefc18'
       '&refpid=mm_26632360_8858797_29866178'
       '&spm=tbpc.pc_sem_alimama%2Fa.201867-main.d2_first.7f9f2a898sJHYG'
       '&tab=all')

fetcher = DynamicFetcher()
print('Fetching page...')
resp = fetcher.fetch(url, block_ads=True, timeout=45000, wait=3000, headless=True)
print(f'Status: {resp.status} | Title: {resp.css("title::text").get()}')

cards = resp.css('[id^="item_id_"]')
print(f'\nFound {len(cards)} product cards\n')

products = []
for card in cards:
    # Get all text from the card
    texts = []
    for child in card.css('*'):
        t = (child.text or '').strip()
        if t and len(t) > 1:
            texts.append(t)

    if not texts:
        continue

    # Extract price - find the number pattern after ¥
    price = ''
    price_pattern = re.compile(r'[¥￥]\s*(\d+[\.,]?\d*)')
    for t in texts:
        m = price_pattern.search(t)
        if m:
            price = m.group(0)
            break
    # If no ¥ found, look for standalone number like "1899 .00"
    if not price:
        for i, t in enumerate(texts):
            if re.match(r'^\d+$', t) and i + 1 < len(texts) and texts[i+1] == '.00':
                price = f'¥{t}.00'
                break

    # Title is usually the first long text
    title = ''
    for t in texts:
        if len(t) > 10 and t not in ('固态硬盘(SSD)', 'nvme固态m2', 'windows 10', 'windows 7', 'windows 11'):
            title = t
            break

    # Shop name
    shop = ''
    for t in texts:
        if any(kw in t for kw in ['店铺', '旗舰店', '专营店', '专卖店', '企业店', '商城', '老店']):
            shop = t
            break

    # Sales/Deals
    sales = ''
    for t in texts:
        if any(kw in t for kw in ['人付款', '人收货', '成交', '销量', '回头客']):
            sales = t
            break

    # Extract specs
    specs = [t for t in texts if t not in (title, shop, sales, price) and len(t) < 30]

    products.append({
        'title': title,
        'price': price,
        'shop': shop,
        'sales': sales,
        'specs': specs,
        'all_texts': texts,
    })

# Print results in a clean format
print(f'{"="*70}')
print(f'{"#":>3} | {"Price":>10} | {"Shop":20} | Title')
print(f'{"="*70}')
for i, p in enumerate(products, 1):
    price_str = p['price'][:10] if p['price'] else 'N/A'
    shop_str = p['shop'][:20] if p['shop'] else '-'
    title_str = p['title'][:40] if p['title'] else '(no title)'
    print(f'{i:>3} | {price_str:>10} | {shop_str:20} | {title_str}')

# Save to file
with open('taobao_products.txt', 'w', encoding='utf-8') as f:
    for i, p in enumerate(products, 1):
        f.write(f'Product {i}:\n')
        f.write(f'  Title: {p["title"]}\n')
        f.write(f'  Price: {p["price"]}\n')
        f.write(f'  Shop:  {p["shop"]}\n')
        f.write(f'  Sales: {p["sales"]}\n')
        f.write(f'  Specs: {", ".join(p["specs"][:10])}\n')
        f.write('\n')

print(f'\nTotal: {len(products)} products saved to taobao_products.txt')
