"""
天安门城楼抢票脚本 - 余票监控模块
定时检测目标日期是否有余票, 有票自动触发抢票
"""
import time
import random
import threading
from datetime import datetime
from typing import Optional, Callable

from playwright.sync_api import sync_playwright
from config import ConfigManager
from bot import BookingBot


class TicketMonitor:
    """余票监控器"""

    def __init__(self, config: ConfigManager, bot: BookingBot,
                 on_log: Callable = print,
                 on_ticket_found: Callable = None):
        self.config = config
        self.bot = bot
        self.on_log = on_log
        self.on_ticket_found = on_ticket_found or (lambda: None)
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._is_monitoring = False
        self._ticket_available = False

    @property
    def is_monitoring(self) -> bool:
        return self._is_monitoring

    @property
    def ticket_available(self) -> bool:
        return self._ticket_available

    def log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.on_log(f"[监控][{ts}] {msg}")

    def start_monitoring(self, target_date: str = "", time_slot: str = ""):
        """启动余票监控(异步)"""
        if self._is_monitoring:
            self.log("⚠️ 监控已在运行中")
            return

        if not target_date:
            target_date = self.config.settings.target_date
        if not time_slot:
            time_slot = self.config.settings.target_time_slots[0] if self.config.settings.target_time_slots else ""

        if not target_date:
            self.log("❌ 请先设置目标日期")
            return

        self._stop_event.clear()
        self._is_monitoring = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            args=(target_date, time_slot),
            daemon=True
        )
        self._monitor_thread.start()
        self.log(f"🔍 开始监控余票: {target_date} {time_slot}")

    def stop_monitoring(self):
        """停止监控"""
        self._stop_event.set()
        self._is_monitoring = False
        self.log("⏹ 监控已停止")

    def _monitor_loop(self, target_date: str, time_slot: str):
        """监控循环"""
        check_count = 0

        while not self._stop_event.is_set():
            check_count += 1
            try:
                has_ticket = self._check_ticket_availability(target_date, time_slot)
                if has_ticket:
                    self.log(f"🎉 检测到余票! (第{check_count}次检查)")
                    self._ticket_available = True
                    self.on_ticket_found()

                    if self.config.settings.auto_book:
                        self.log("⚡ 自动触发抢票...")
                        self._auto_book(target_date, time_slot)
                    else:
                        self.log("ℹ️ 自动下单已关闭, 请手动操作")
                else:
                    if check_count % 6 == 0:  # 每6次打印一次
                        self.log(f"📭 暂无余票 (已检查{check_count}次)")

            except Exception as e:
                self.log(f"⚠️ 检查余票异常: {e}")

            # 等待下一次检查
            interval = self.config.settings.monitor_interval
            # 随机抖动 ±20%
            jitter = interval * random.uniform(0.8, 1.2)
            self._stop_event.wait(jitter)

        self._is_monitoring = False
        self.log("📊 监控结束")

    def _check_ticket_availability(self, target_date: str, time_slot: str) -> bool:
        """
        检测指定日期时段是否有余票
        返回: True=有票, False=无票
        """
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,  # 监控用无头模式
                    args=['--no-sandbox', '--disable-dev-shm-usage']
                )
                context = browser.new_context(
                    user_agent=(
                        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                        'AppleWebKit/537.36 (KHTML, like Gecko) '
                        'Chrome/125.0.0.0 Safari/537.36'
                    ),
                    locale='zh-CN',
                )
                page = context.new_page()

                # 访问预约页面
                page.goto(self.bot.BASE_URL, wait_until='networkidle', timeout=20000)
                time.sleep(2)

                # --- 检测余票逻辑, 需根据网站实际结构调整 ---

                # 方式1: 直接解析页面文本
                has_ticket = self._parse_ticket_status(page, target_date, time_slot)

                context.close()
                browser.close()
                return has_ticket

        except Exception as e:
            self.log(f"⚠️ 检测余票网络异常: {e}")
            return False

    def _parse_ticket_status(self, page, target_date: str, time_slot: str) -> bool:
        """
        解析页面余票状态
        需根据网站实际HTML结构调整
        """
        page_content = page.content()

        # 关键词检测: 有余票的关键词
        available_keywords = ['有票', '可预约', '余票', '预订', '立即预约', '购买', '有余额']
        soldout_keywords = ['无票', '已满', '售罄', '已约满', '无余票', '不可预约']

        # 先检查售罄关键词
        for kw in soldout_keywords:
            if kw in page_content:
                return False

        # 检查有票关键词
        for kw in available_keywords:
            if kw in page_content:
                return True

        # 方式2: 尝试查找按钮状态
        try:
            # 查找"预约"或"预订"按钮
            btn = page.query_selector(
                'button:not([disabled]):has-text("预约"), '
                'button:not([disabled]):has-text("预订"), '
                'button:not([disabled]):has-text("购买"), '
                'a:not(.disabled):has-text("预约")'
            )
            if btn:
                return True
        except Exception:
            pass

        # 默认认为无票
        return False

    def _auto_book(self, target_date: str, time_slot: str):
        """自动触发抢票"""
        enabled_accounts = [
            a for a in self.config.accounts
            if a.enabled and a.status == "已登录"
        ]

        if not enabled_accounts:
            self.log("❌ 没有已登录的账号, 无法自动抢票")
            return

        self.log(f"🚀 启动抢票 ({len(enabled_accounts)}个账号)")

        # 使用bot执行抢票
        results = self.bot.run_batch_booking(target_date, time_slot)

        success_count = sum(1 for v in results.values() if v)
        self.log(f"📊 抢票完成: {success_count}/{len(results)} 成功")

        # 如果有成功的, 重置监控状态
        if success_count > 0:
            self._ticket_available = False
