"""
天安门城楼抢票脚本 - 配置管理模块
"""
import json
import os
from typing import List, Dict, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime, date


CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_FILE = os.path.join(CONFIG_DIR, "accounts.json")
VISITORS_FILE = os.path.join(CONFIG_DIR, "visitors.json")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")


@dataclass
class Account:
    """账号信息"""
    username: str = ""
    password: str = ""
    enabled: bool = True
    cookie_file: str = ""  # 登录cookie保存路径
    status: str = "待登录"  # 待登录/已登录/登录失败
    last_login: str = ""


@dataclass
class Visitor:
    """参观人信息"""
    name: str = ""
    id_card: str = ""  # 身份证号
    phone: str = ""
    ticket_type: str = "成人票"  # 成人票/优惠票/免费票
    enabled: bool = True


@dataclass
class BookingSettings:
    """预约设置"""
    target_date: str = ""  # 目标日期 YYYY-MM-DD
    target_time_slots: List[str] = field(default_factory=lambda: [
        "08:30-10:30", "10:30-12:30", "12:30-14:30", "14:30-16:30"
    ])
    max_retries: int = 50
    retry_interval: float = 1.5  # 秒
    monitor_interval: float = 10  # 监控间隔(秒)
    headless: bool = False  # 是否无头模式
    concurrent_accounts: int = 3  # 并发账号数
    auto_book: bool = True  # 有票自动下单
    notify_on_book: bool = True  # 下单成功通知
    payment_timeout: int = 1800  # 支付超时(秒), 默认30分钟


class ConfigManager:
    """配置管理器"""

    def __init__(self):
        self.accounts: List[Account] = []
        self.visitors: List[Visitor] = []
        self.settings = BookingSettings()
        self.load_all()

    def load_all(self):
        """加载所有配置"""
        self.accounts = self._load_accounts()
        self.visitors = self._load_visitors()
        self.settings = self._load_settings()

    def save_all(self):
        """保存所有配置"""
        self._save_accounts()
        self._save_visitors()
        self._save_settings()

    # ===== 账号管理 =====
    def _load_accounts(self) -> List[Account]:
        if not os.path.exists(ACCOUNTS_FILE):
            return self._create_default_accounts()
        try:
            with open(ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return [Account(**item) for item in data]
        except Exception:
            return self._create_default_accounts()

    def _create_default_accounts(self) -> List[Account]:
        accounts = [Account(username="", password="", enabled=False)]
        self._save_accounts_to_file(accounts)
        return accounts

    def _save_accounts(self):
        self._save_accounts_to_file(self.accounts)

    def _save_accounts_to_file(self, accounts: List[Account]):
        with open(ACCOUNTS_FILE, 'w', encoding='utf-8') as f:
            json.dump([asdict(a) for a in accounts], f, ensure_ascii=False, indent=2)

    def add_account(self, username: str, password: str) -> Account:
        acct = Account(username=username, password=password)
        # 替换第一个未启用的空账号或追加
        for i, a in enumerate(self.accounts):
            if not a.enabled or (not a.username and not a.password):
                self.accounts[i] = acct
                self._save_accounts()
                return acct
        self.accounts.append(acct)
        self._save_accounts()
        return acct

    def import_accounts_from_csv(self, csv_content: str) -> int:
        """从CSV导入账号, 格式: username,password"""
        count = 0
        for line in csv_content.strip().split('\n'):
            line = line.strip()
            if not line or ',' not in line:
                continue
            parts = line.split(',', 1)
            self.add_account(parts[0].strip(), parts[1].strip())
            count += 1
        return count

    def delete_account(self, index: int):
        if 0 <= index < len(self.accounts):
            self.accounts.pop(index)
            self._save_accounts()

    # ===== 参观人管理 =====
    def _load_visitors(self) -> List[Visitor]:
        if not os.path.exists(VISITORS_FILE):
            return []
        try:
            with open(VISITORS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return [Visitor(**item) for item in data]
        except Exception:
            return []

    def _save_visitors(self):
        with open(VISITORS_FILE, 'w', encoding='utf-8') as f:
            json.dump([asdict(v) for v in self.visitors], f, ensure_ascii=False, indent=2)

    def add_visitor(self, name: str, id_card: str, phone: str = "",
                    ticket_type: str = "成人票") -> Visitor:
        v = Visitor(name=name, id_card=id_card, phone=phone, ticket_type=ticket_type)
        self.visitors.append(v)
        self._save_visitors()
        return v

    def import_visitors_from_csv(self, csv_content: str) -> int:
        """从CSV导入参观人, 格式: name,id_card,phone,ticket_type
        ticket_type可选: 成人票/优惠票/免费票
        """
        count = 0
        for line in csv_content.strip().split('\n'):
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(',')]
            if len(parts) < 2:
                continue
            name, id_card = parts[0], parts[1]
            phone = parts[2] if len(parts) > 2 else ""
            ticket_type = parts[3] if len(parts) > 3 else "成人票"
            self.add_visitor(name, id_card, phone, ticket_type)
            count += 1
        return count

    def delete_visitor(self, index: int):
        if 0 <= index < len(self.visitors):
            self.visitors.pop(index)
            self._save_visitors()

    # ===== 设置管理 =====
    def _load_settings(self) -> BookingSettings:
        if not os.path.exists(SETTINGS_FILE):
            return BookingSettings()
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return BookingSettings(**data)
        except Exception:
            return BookingSettings()

    def _save_settings(self):
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(asdict(self.settings), f, ensure_ascii=False, indent=2)

    def update_settings(self, **kwargs):
        for key, value in kwargs.items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        self._save_settings()

    # ===== 工具方法 =====
    @staticmethod
    def get_available_dates() -> List[str]:
        """获取可预约日期列表(次日起7日内)"""
        today = date.today()
        dates = []
        for i in range(1, 8):  # 次日到7日后
            d = today.replace(day=today.day + i)
            # 周一闭馆
            if d.weekday() != 0:  # 0 = Monday
                dates.append(d.strftime("%Y-%m-%d"))
        return dates

    @staticmethod
    def get_time_slots() -> List[str]:
        """获取可预约时段"""
        return ["08:30-10:30", "10:30-12:30", "12:30-14:30", "14:30-16:30"]
