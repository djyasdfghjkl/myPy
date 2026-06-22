"""
天安门城楼抢票脚本 - 主入口
"""
import os
import sys
import threading

# 确保能导入当前目录模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import ConfigManager
from bot import BookingBot
from monitor import TicketMonitor
from web import WebUI, add_log

import argparse


def main():
    parser = argparse.ArgumentParser(description="天安门城楼抢票系统")
    parser.add_argument("--host", default="0.0.0.0", help="Web管理界面监听地址")
    parser.add_argument("--port", type=int, default=8787, help="Web管理界面端口")
    parser.add_argument("--headless", action="store_true", help="浏览器无头模式")
    args = parser.parse_args()

    print("=" * 50)
    print("  天安门城楼抢票系统 v1.0")
    print(f"  Web管理界面: http://localhost:{args.port}")
    print("=" * 50)

    # 初始化各模块
    config = ConfigManager()

    # 应用命令行参数
    if args.headless:
        config.update_settings(headless=True)

    bot = BookingBot(config, on_log=add_log)
    monitor = TicketMonitor(config, bot, on_log=add_log, on_ticket_found=lambda: add_log("🎫 余票检测回调触发!"))

    # UI回调中注册bot和monitor的状态更新
    web_ui = WebUI(config, bot, monitor)

    # 启动Web服务
    web_ui.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
