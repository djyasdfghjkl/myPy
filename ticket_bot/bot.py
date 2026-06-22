"""
天安门城楼抢票脚本 - 核心抢票引擎
基于 Playwright 浏览器自动化
"""
import os
import json
import time
import random
import asyncio
import threading
from datetime import datetime
from typing import Optional, List, Callable

from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext

from config import ConfigManager, Account, Visitor, BookingSettings

# ========== 回调类型 ==========
LogCallback = Callable[[str], None]
StatusCallback = Callable[[str, str], None]  # (account_name, status)


class BookingBot:
    """天安门城楼抢票机器人"""

    BASE_URL = "https://www.tiananmenchenglou.com"
    LOGIN_URL = f"{BASE_URL}/page/login"
    BOOK_URL = f"{BASE_URL}/page/book"  # 预约页面(需确认实际路径)

    def __init__(self, config: ConfigManager,
                 on_log: LogCallback = print,
                 on_status: StatusCallback = None):
        self.config = config
        self.on_log = on_log
        self.on_status = on_status or (lambda a, s: None)
        self._stop_event = threading.Event()
        self._running = False

        # Cookie 存储目录
        self.cookie_dir = os.path.join(os.path.dirname(__file__), "cookies")
        os.makedirs(self.cookie_dir, exist_ok=True)

    def stop(self):
        """停止所有任务"""
        self._stop_event.set()
        self._running = False
        self.log("⏹ 收到停止信号")

    def log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.on_log(f"[{ts}] {msg}")

    def get_cookie_path(self, username: str) -> str:
        return os.path.join(self.cookie_dir, f"{username}.json")

    # ==================== 核心浏览器操作 ====================

    def _create_context(self, playwright) -> BrowserContext:
        """创建浏览器上下文(带反检测配置)"""
        browser: Browser = playwright.chromium.launch(
            headless=self.config.settings.headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-dev-shm-usage',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process',
            ]
        )
        context = browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent=(
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/125.0.0.0 Safari/537.36'
            ),
            locale='zh-CN',
            timezone_id='Asia/Shanghai',
            ignore_https_errors=True,
        )
        # 注入反检测脚本
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh']});
        """)
        return context

    def login_account(self, account: Account) -> bool:
        """登录单个账号, 返回是否成功"""
        self.log(f"🔑 正在登录账号: {account.username}")
        self.on_status(account.username, "登录中...")

        try:
            with sync_playwright() as p:
                context = self._create_context(p)
                page = context.new_page()

                # 尝试加载已保存的 cookie
                cookie_path = self.get_cookie_path(account.username)
                if os.path.exists(cookie_path):
                    try:
                        with open(cookie_path, 'r') as f:
                            cookies = json.load(f)
                        context.add_cookies(cookies)
                        self.log(f"📦 已加载Cookie: {account.username}")
                    except Exception as e:
                        self.log(f"⚠️ Cookie加载失败: {e}")

                # 访问登录页面
                page.goto(self.LOGIN_URL, wait_until='networkidle', timeout=30000)
                self._random_delay(2, 4)

                # 检查是否已登录(通过Cookie)
                current_url = page.url
                if '/login' not in current_url:
                    self.log(f"✅ Cookie有效, 已登录: {account.username}")
                    self._save_cookies(context, account.username)
                    context.close()
                    browser = context.browser
                    browser.close()
                    account.status = "已登录"
                    account.last_login = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self.config._save_accounts()
                    self.on_status(account.username, "已登录(Cookie)")
                    return True

                # 执行登录操作
                success = self._do_login(page, account)
                if success:
                    self._save_cookies(context, account.username)
                    account.status = "已登录"
                    account.last_login = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self.config._save_accounts()
                    self.on_status(account.username, "已登录")
                else:
                    account.status = "登录失败"
                    self.config._save_accounts()
                    self.on_status(account.username, "登录失败")

                context.close()
                browser.close()
                return success

        except Exception as e:
            self.log(f"❌ 登录异常 [{account.username}]: {e}")
            account.status = "登录异常"
            self.on_status(account.username, "登录异常")
            return False

    def _do_login(self, page: Page, account: Account) -> bool:
        """执行表单登录 - 需根据网站实际表单结构调整"""
        self.log(f"📝 填写登录表单: {account.username}")
        try:
            # 等待表单加载
            page.wait_for_selector('input[type="text"], input[name="username"], input[name="account"]',
                                   timeout=10000)
            self._random_delay(1, 2)

            # --- 以下选择器需根据网站实际HTML调整 ---
            # 用户名输入框
            username_selector = 'input[type="text"], input[name="username"], input[name="account"], input[placeholder*="账号"], input[placeholder*="手机"]'
            page.wait_for_selector(username_selector, timeout=5000)
            username_input = page.query_selector(username_selector)
            if username_input:
                username_input.click()
                page.keyboard.type(account.username, delay=random.randint(30, 80))
                self._random_delay(0.5, 1)

            # 密码输入框
            pwd_selector = 'input[type="password"], input[name="password"]'
            pwd_input = page.query_selector(pwd_selector)
            if pwd_input:
                pwd_input.click()
                page.keyboard.type(account.password, delay=random.randint(30, 80))
                self._random_delay(0.5, 1)

            # 验证码处理（如果有）
            # 检测是否有验证码
            captcha_img = page.query_selector('img[src*="captcha"], img[src*="verify"], img[class*="captcha"]')
            if captcha_img:
                self.log("⚠️ 检测到验证码, 需要手动处理! (等待15秒)")
                # 截屏显示验证码
                page.screenshot(path=os.path.join(os.path.dirname(__file__), "captcha.png"))
                self.log("📸 验证码截图已保存: captcha.png")
                # 等待用户手动输入
                time.sleep(15)

            # 点击登录按钮
            login_btn_selector = 'button[type="submit"], button:has-text("登录"), input[type="submit"], .login-btn, .submit-btn'
            login_btn = page.query_selector(login_btn_selector)
            if login_btn:
                login_btn.click()
            else:
                # 尝试按回车
                page.keyboard.press('Enter')

            self._random_delay(3, 5)

            # 检查是否登录成功(URL跳转)
            current_url = page.url
            if '/login' not in current_url and 'login' not in current_url.lower():
                self.log(f"✅ 登录成功! 跳转到: {current_url}")
                return True
            else:
                # 检查错误提示
                error_text = self._get_error_message(page)
                if error_text:
                    self.log(f"❌ 登录失败: {error_text}")
                else:
                    self.log("❌ 登录失败, 仍在登录页面")
                return False

        except Exception as e:
            self.log(f"❌ 登录过程异常: {e}")
            return False

    def _get_error_message(self, page: Page) -> str:
        """获取页面错误提示"""
        for sel in ['.error', '.error-message', '.el-message', '.alert',
                    '[class*="error"]', '[class*="message"]']:
            el = page.query_selector(sel)
            if el:
                text = el.text_content()
                if text and len(text.strip()) > 0:
                    return text.strip()
        return ""

    def _save_cookies(self, context: BrowserContext, username: str):
        """保存cookie"""
        try:
            cookies = context.cookies()
            cookie_path = self.get_cookie_path(username)
            with open(cookie_path, 'w') as f:
                json.dump(cookies, f)
            self.log(f"💾 Cookie已保存: {username}")
        except Exception as e:
            self.log(f"⚠️ Cookie保存失败: {e}")

    # ==================== 预约流程 ====================

    def book_tickets(self, account: Account, visitors: List[Visitor],
                     target_date: str, time_slot: str) -> Optional[str]:
        """
        执行预约流程
        返回: 支付链接 or None
        """
        self.log(f"🎯 [{account.username}] 开始预约: {target_date} {time_slot}")
        self.on_status(account.username, f"预约中 {target_date}")

        try:
            with sync_playwright() as p:
                context = self._create_context(p)

                # 加载Cookie
                cookie_path = self.get_cookie_path(account.username)
                if os.path.exists(cookie_path):
                    with open(cookie_path, 'r') as f:
                        context.add_cookies(json.load(f))

                page = context.new_page()

                # 1. 先访问首页确保登录状态
                page.goto(self.BASE_URL, wait_until='networkidle', timeout=30000)
                self._random_delay(1, 2)

                # 2. 导航到预约页面
                page.goto(self.BOOK_URL, wait_until='networkidle', timeout=30000)
                self._random_delay(2, 3)

                # 3. 检查登录状态
                if '/login' in page.url:
                    self.log(f"⚠️ [{account.username}] 登录已失效, 重新登录")
                    if not self._do_login(page, account):
                        return None
                    self._save_cookies(context, account.username)
                    # 重新导航到预约页
                    page.goto(self.BOOK_URL, wait_until='networkidle', timeout=30000)
                    self._random_delay(2, 3)

                # 4. 选择日期 (需根据网站实际结构调整)
                self.log(f"📅 [{account.username}] 选择日期: {target_date}")
                date_selected = self._select_date(page, target_date)
                if not date_selected:
                    self.log(f"❌ [{account.username}] 日期选择失败")
                    return None
                self._random_delay(1, 2)

                # 5. 选择时段
                self.log(f"⏰ [{account.username}] 选择时段: {time_slot}")
                slot_selected = self._select_time_slot(page, time_slot)
                if not slot_selected:
                    self.log(f"❌ [{account.username}] 时段选择失败")
                    return None
                self._random_delay(1, 2)

                # 6. 添加参观人
                self.log(f"👤 [{account.username}] 添加参观人({len(visitors)}人)")
                for v in visitors:
                    self._add_visitor(page, v)
                    self._random_delay(0.5, 1)

                # 7. 提交订单
                self.log(f"📤 [{account.username}] 提交订单...")
                payment_url = self._submit_order(page, account)

                if payment_url:
                    self.log(f"🎉 [{account.username}] 预约成功! 支付链接已获取")
                    self.on_status(account.username, "预约成功")
                else:
                    self.log(f"❌ [{account.username}] 预约失败")
                    self.on_status(account.username, "预约失败")

                context.close()
                browser = context.browser
                browser.close()
                return payment_url

        except Exception as e:
            self.log(f"❌ [{account.username}] 预约异常: {e}")
            self.on_status(account.username, "预约异常")
            return None

    def _select_date(self, page: Page, target_date: str) -> bool:
        """选择日期 - 需根据网站实际结构调整"""
        try:
            # 多种选择器尝试
            selectors = [
                f'//div[contains(@class,"date")]//*[text()="{target_date}"]',
                f'//div[contains(@class,"calendar")]//*[contains(text(),"{target_date.split("-")[2]}")]',  # 仅日
                f'.calendar-day[data-date="{target_date}"]',
                f'.date-item:has-text("{target_date}")',
                f'button:has-text("{target_date.split("-")[2]}")',
            ]
            for sel in selectors:
                try:
                    el = page.wait_for_selector(sel, timeout=3000)
                    if el:
                        el.click()
                        self._random_delay(0.5, 1)
                        return True
                except Exception:
                    continue

            # 如果都没找到, 截屏帮助调试
            page.screenshot(path=os.path.join(os.path.dirname(__file__), "debug_date.png"))
            self.log(f"📸 日期选择失败, 截图已保存: debug_date.png")
            return False

        except Exception as e:
            self.log(f"⚠️ 选择日期异常: {e}")
            return False

    def _select_time_slot(self, page: Page, time_slot: str) -> bool:
        """选择时段 - 需根据网站实际结构调整"""
        try:
            selectors = [
                f'//div[contains(@class,"time-slot")]//*[text()="{time_slot}"]',
                f'//label[contains(text(),"{time_slot.split("-")[0]}")]',
                f'.time-item:has-text("{time_slot.split("-")[0]}")',
                f'button:has-text("{time_slot.split("-")[0]}")',
            ]
            for sel in selectors:
                try:
                    el = page.wait_for_selector(sel, timeout=3000)
                    if el:
                        el.click()
                        self._random_delay(0.5, 1)
                        return True
                except Exception:
                    continue

            page.screenshot(path=os.path.join(os.path.dirname(__file__), "debug_slot.png"))
            self.log(f"📸 时段选择失败, 截图已保存: debug_slot.png")
            return False

        except Exception as e:
            self.log(f"⚠️ 选择时段异常: {e}")
            return False

    def _add_visitor(self, page: Page, visitor: Visitor):
        """添加参观人 - 需根据网站实际结构调整"""
        try:
            # 点击"添加参观人"或"添加游客"按钮
            add_btn_selectors = [
                'button:has-text("添加"), button:has-text("新增"), .add-visitor, .add-btn',
                '//button[contains(text(),"添加")]',
                '//button[contains(text(),"新增")]',
            ]
            for sel in add_btn_selectors:
                try:
                    btn = page.query_selector(sel)
                    if btn:
                        btn.click()
                        self._random_delay(0.5, 1)
                        break
                except Exception:
                    continue

            # 输入姓名
            name_selectors = [
                'input[placeholder*="姓名"], input[name="name"], input[placeholder*="名字"]',
            ]
            for sel in name_selectors:
                inp = page.query_selector(sel)
                if inp:
                    inp.click()
                    page.keyboard.type(visitor.name, delay=random.randint(30, 80))
                    break

            # 输入身份证
            id_selectors = [
                'input[placeholder*="身份证"], input[name="idCard"], input[name="id_card"], input[placeholder*="证件"]',
            ]
            for sel in id_selectors:
                inp = page.query_selector(sel)
                if inp:
                    inp.click()
                    page.keyboard.type(visitor.id_card, delay=random.randint(30, 80))
                    break

            # 输入手机号
            if visitor.phone:
                phone_selectors = [
                    'input[placeholder*="手机"], input[name="phone"], input[type="tel"]',
                ]
                for sel in phone_selectors:
                    inp = page.query_selector(sel)
                    if inp:
                        inp.click()
                        page.keyboard.type(visitor.phone, delay=random.randint(30, 80))
                        break

            self.log(f"  ✅ 已添加参观人: {visitor.name}")

        except Exception as e:
            self.log(f"  ⚠️ 添加参观人异常 [{visitor.name}]: {e}")

    def _submit_order(self, page: Page, account: Account) -> Optional[str]:
        """提交订单并获取支付链接"""
        try:
            # 提交按钮
            submit_selectors = [
                'button:has-text("提交")',
                'button:has-text("下单")',
                'button:has-text("确认")',
                'button:has-text("预约")',
                '.submit-btn', '.order-btn',
                '//button[contains(text(),"提交")]',
                '//button[contains(text(),"下单")]',
                '//button[contains(text(),"确认")]',
                '//button[contains(text(),"预约")]',
            ]

            submitted = False
            for sel in submit_selectors:
                try:
                    btn = page.wait_for_selector(sel, timeout=3000)
                    if btn:
                        btn.click()
                        self._random_delay(2, 4)
                        submitted = True
                        break
                except Exception:
                    continue

            if not submitted:
                self.log("⚠️ 未找到提交按钮")
                return None

            # 等待订单结果
            # 可能跳转到支付页面, 或显示成功信息
            self._random_delay(3, 5)

            # 尝试获取支付链接或跳转
            current_url = page.url
            self.log(f"📎 当前URL: {current_url}")

            # 检查是否出现支付相关内容
            payment_keywords = ['pay', 'payment', 'alipay', 'wechat', '支付', '微信', '支付宝']
            for kw in payment_keywords:
                if kw.lower() in current_url.lower():
                    self.log(f"💳 已跳转到支付页面: {current_url}")
                    return current_url

            # 检查页面中是否包含支付链接
            pay_links = page.query_selector_all('a[href*="pay"], a[href*="alipay"], a[href*="weixin"]')
            for link in pay_links:
                href = link.get_attribute('href')
                if href:
                    full_url = href if href.startswith('http') else f"{self.BASE_URL}{href}"
                    self.log(f"💳 发现支付链接: {full_url}")
                    return full_url

            # 检查成功提示
            success_texts = ['成功', '下单成功', '预约成功', '订单已提交']
            for text in success_texts:
                try:
                    el = page.query_selector(f'text="{text}"')
                    if el:
                        self.log(f"✅ 订单提交成功! 请在订单页面查看支付")
                        # 返回当前页面地址(可能是订单页面)
                        return current_url
                except Exception:
                    continue

            # 截屏帮助调试
            page.screenshot(path=os.path.join(os.path.dirname(__file__), "debug_order.png"))
            self.log(f"📸 订单提交后截图: debug_order.png (URL: {current_url})")
            return current_url

        except Exception as e:
            self.log(f"⚠️ 提交订单异常: {e}")
            return None

    def _random_delay(self, min_s: float = 1, max_s: float = 3):
        """随机延迟模拟人类操作"""
        time.sleep(random.uniform(min_s, max_s))

    # ==================== 批量运行 ====================

    def run_all_logins(self):
        """批量登录所有启用的账号"""
        results = {}
        for acct in self.config.accounts:
            if acct.enabled and acct.username and acct.password:
                success = self.login_account(acct)
                results[acct.username] = success
                self._random_delay(2, 4)
        return results

    def run_batch_booking(self, target_date: str = "", time_slot: str = ""):
        """
        批量抢票: 多账号并发预约
        返回: {username: payment_url or None}
        """
        if not target_date:
            target_date = self.config.settings.target_date
        if not time_slot:
            time_slot = self.config.settings.target_time_slots[0] if self.config.settings.target_time_slots else ""

        enabled_accounts = [a for a in self.config.accounts if a.enabled and a.status == "已登录"]
        enabled_visitors = [v for v in self.config.visitors if v.enabled]

        if not enabled_accounts:
            self.log("⚠️ 没有已登录的账号, 请先登录")
            return {}
        if not enabled_visitors:
            self.log("⚠️ 没有参观人信息, 请先导入名单")
            return {}

        self.log(f"🚀 启动批量抢票: {len(enabled_accounts)}个账号 x {len(enabled_visitors)}个参观人")
        self.log(f"📅 日期: {target_date}  时段: {time_slot}")

        results = {}
        max_concurrent = self.config.settings.concurrent_accounts

        # 使用信号量控制并发
        sem = threading.Semaphore(max_concurrent)

        def _book(acct: Account):
            sem.acquire()
            try:
                payment_url = self.book_tickets(acct, enabled_visitors, target_date, time_slot)
                results[acct.username] = payment_url
            finally:
                sem.release()

        threads = []
        for acct in enabled_accounts:
            if self._stop_event.is_set():
                break
            t = threading.Thread(target=_book, args=(acct,))
            t.start()
            threads.append(t)
            time.sleep(1)  # 错开启动时间

        for t in threads:
            t.join()

        return results
