"""
天安门城楼抢票脚本 - Web管理界面
基于 FastAPI 提供管理页面
"""
import os
import json
import threading
from datetime import datetime
from typing import Optional, List
from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
import uvicorn

from config import ConfigManager
from bot import BookingBot
from monitor import TicketMonitor

# 日志存储
_logs = []
_log_lock = threading.Lock()
MAX_LOG_LINES = 500


def add_log(msg: str):
    with _log_lock:
        _logs.append(msg)
        if len(_logs) > MAX_LOG_LINES:
            _logs[:100] = []


def get_logs(count: int = 100) -> List[str]:
    with _log_lock:
        return _logs[-count:]


class WebUI:
    """Web管理界面"""

    def __init__(self, config: ConfigManager, bot: BookingBot, monitor: TicketMonitor):
        self.config = config
        self.bot = bot
        self.monitor = monitor
        self.app = FastAPI(title="天安门城楼抢票系统")
        self.templates = Jinja2Templates(
            directory=os.path.join(os.path.dirname(__file__), "templates")
        )
        self._setup_routes()

    def _setup_routes(self):
        app = self.app
        config = self.config
        bot = self.bot
        monitor = self.monitor

        @app.get("/", response_class=HTMLResponse)
        async def index(request: Request):
            available_dates = ConfigManager.get_available_dates()
            time_slots = ConfigManager.get_time_slots()
            return self.templates.TemplateResponse(
                "index.html", {
                    "request": request,
                    "accounts": config.accounts,
                    "visitors": config.visitors,
                    "settings": config.settings,
                    "available_dates": available_dates,
                    "time_slots": time_slots,
                    "is_monitoring": monitor.is_monitoring,
                    "ticket_available": monitor.ticket_available,
                    "logs": get_logs(50),
                }
            )

        # ===== API: 账号管理 =====

        @app.post("/api/account/add")
        async def api_add_account(username: str = Form(...), password: str = Form(...)):
            acct = config.add_account(username, password)
            add_log(f"📝 添加账号: {username}")
            return JSONResponse({"success": True, "account": acct})

        @app.post("/api/account/import")
        async def api_import_accounts(file: UploadFile = File(...)):
            content = (await file.read()).decode('utf-8-sig')
            count = config.import_accounts_from_csv(content)
            add_log(f"📥 导入账号: {count}个")
            return JSONResponse({"success": True, "count": count})

        @app.post("/api/account/delete/{index}")
        async def api_delete_account(index: int):
            if 0 <= index < len(config.accounts):
                username = config.accounts[index].username
                config.delete_account(index)
                add_log(f"🗑 删除账号: {username}")
            return JSONResponse({"success": True})

        @app.post("/api/account/login/{index}")
        async def api_login_account(index: int):
            if 0 <= index < len(config.accounts):
                acct = config.accounts[index]
                if acct.username:
                    threading.Thread(target=bot.login_account, args=(acct,), daemon=True).start()
                    return JSONResponse({"success": True, "message": f"开始登录: {acct.username}"})
            return JSONResponse({"success": False, "message": "账号无效"})

        @app.post("/api/account/login-all")
        async def api_login_all():
            threading.Thread(target=bot.run_all_logins, daemon=True).start()
            return JSONResponse({"success": True, "message": "开始批量登录"})

        # ===== API: 参观人管理 =====

        @app.post("/api/visitor/add")
        async def api_add_visitor(
                name: str = Form(...),
                id_card: str = Form(...),
                phone: str = Form(""),
                ticket_type: str = Form("成人票")
        ):
            v = config.add_visitor(name, id_card, phone, ticket_type)
            add_log(f"📝 添加参观人: {name}")
            return JSONResponse({"success": True, "visitor": v})

        @app.post("/api/visitor/import")
        async def api_import_visitors(file: UploadFile = File(...)):
            content = (await file.read()).decode('utf-8-sig')
            count = config.import_visitors_from_csv(content)
            add_log(f"📥 导入参观人: {count}个")
            return JSONResponse({"success": True, "count": count})

        @app.post("/api/visitor/delete/{index}")
        async def api_delete_visitor(index: int):
            if 0 <= index < len(config.visitors):
                name = config.visitors[index].name
                config.delete_visitor(index)
                add_log(f"🗑 删除参观人: {name}")
            return JSONResponse({"success": True})

        @app.post("/api/visitor/toggle/{index}")
        async def api_toggle_visitor(index: int):
            if 0 <= index < len(config.visitors):
                config.visitors[index].enabled = not config.visitors[index].enabled
                config._save_visitors()
            return JSONResponse({"success": True})

        # ===== API: 预约设置 =====

        @app.post("/api/settings/update")
        async def api_update_settings(
                target_date: str = Form(""),
                time_slot: str = Form(""),
                max_retries: int = Form(50),
                retry_interval: float = Form(1.5),
                concurrent_accounts: int = Form(3),
                auto_book: bool = Form(True),
                headless: bool = Form(False),
        ):
            config.update_settings(
                target_date=target_date,
                target_time_slots=[time_slot] if time_slot else config.settings.target_time_slots,
                max_retries=max_retries,
                retry_interval=retry_interval,
                concurrent_accounts=concurrent_accounts,
                auto_book=auto_book,
                headless=headless,
            )
            add_log("⚙️ 设置已更新")
            return JSONResponse({"success": True})

        # ===== API: 操作控制 =====

        @app.post("/api/book/start")
        async def api_start_booking(target_date: str = Form(""), time_slot: str = Form("")):
            if not target_date:
                target_date = config.settings.target_date
            if not time_slot:
                time_slot = config.settings.target_time_slots[0] if config.settings.target_time_slots else ""

            if not target_date:
                return JSONResponse({"success": False, "message": "请先设置目标日期"})

            add_log(f"🚀 启动抢票: {target_date} {time_slot}")
            threading.Thread(
                target=bot.run_batch_booking,
                args=(target_date, time_slot),
                daemon=True
            ).start()
            return JSONResponse({"success": True, "message": "抢票任务已启动"})

        @app.post("/api/monitor/start")
        async def api_start_monitor(target_date: str = Form(""), time_slot: str = Form("")):
            if not target_date:
                target_date = config.settings.target_date
            if not time_slot:
                time_slot = config.settings.target_time_slots[0] if config.settings.target_time_slots else ""

            if not target_date:
                return JSONResponse({"success": False, "message": "请先设置目标日期"})

            monitor.start_monitoring(target_date, time_slot)
            return JSONResponse({"success": True, "message": "监控已启动"})

        @app.post("/api/monitor/stop")
        async def api_stop_monitor():
            monitor.stop_monitoring()
            return JSONResponse({"success": True, "message": "监控已停止"})

        @app.post("/api/stop")
        async def api_stop_all():
            bot.stop()
            monitor.stop_monitoring()
            add_log("⏹ 已停止所有任务")
            return JSONResponse({"success": True, "message": "已停止所有任务"})

        # ===== API: 日志 =====

        @app.get("/api/logs")
        async def api_logs(count: int = 100):
            return JSONResponse({"logs": get_logs(count)})

        @app.get("/api/status")
        async def api_status():
            return JSONResponse({
                "is_monitoring": monitor.is_monitoring,
                "ticket_available": monitor.ticket_available,
                "accounts": [
                    {"username": a.username, "status": a.status, "enabled": a.enabled}
                    for a in config.accounts
                ],
                "visitors_count": len(config.visitors),
                "settings": {
                    "target_date": config.settings.target_date,
                    "concurrent_accounts": config.settings.concurrent_accounts,
                    "auto_book": config.settings.auto_book,
                }
            })

    def run(self, host: str = "0.0.0.0", port: int = 8787):
        add_log(f"🌐 Web管理界面启动: http://{host}:{port}")
        uvicorn.run(self.app, host=host, port=port, log_level="warning")
