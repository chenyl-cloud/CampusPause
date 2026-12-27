"""Start the local planning app. Requires Python 3.9+ and no third-party packages."""

import argparse
import os
from pathlib import Path
import sys
import threading
import webbrowser

from campuspause.agent import Assistant
from campuspause.remote import DeepSeek
from campuspause.service import Service
from campuspause.web import Server


def provider():
    value = os.environ.get("DEEPSEEK_API_KEY")
    config = Path(__file__).resolve().parent / ".env"
    if not value and config.is_file():
        for line in config.read_text(encoding="utf-8-sig").splitlines():
            key, sep, raw = line.partition("=")
            if sep and key.strip() == "DEEPSEEK_API_KEY":
                value = raw.strip().strip('"\x27')
                break
    if not value or not value.isascii() or any(x.isspace() for x in value):
        return None
    return DeepSeek(key=value)


def main():
    cli = argparse.ArgumentParser(description="课间 CampusPause · 本地活动助手")
    cli.add_argument("--port", type=int, default=8765, help="本机端口，0 为系统自动选择")
    cli.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    cli.add_argument(
        "--data-dir", type=Path, default=Path.home() / ".campuspause", help="可选日记存储目录"
    )
    cli.add_argument("--torch", action="store_true", help="使用可选的 PyTorch 推断，需安装训练依赖")
    cli.add_argument("--offline", action="store_true", help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.offline:
        cli.error("--offline 已退役。未启用智能对话时可直接使用表单，不会代聊。")
    if not 0 <= args.port <= 65535:
        cli.error("端口需在 0 到 65535 之间")
    if args.torch:
        try:
            from importlib import import_module

            import_module("torch")
        except ImportError:
            cli.error("--torch 需要先安装 requirements.txt 依赖，可去掉 --torch 直接运行。")
    bot = Assistant(
        provider=provider(), backend="torch" if args.torch else "python"
    )
    app = Service(args.data_dir.expanduser(), assistant=bot)
    try:
        server = Server(app, args.port)
    except OSError:
        cli.error("端口可能被占用。可加 --port 8766 后重试。")
    url = f"http://127.0.0.1:{server.server_port}/"
    print("课间 CampusPause   " + url, flush=True)
    print("智能对话需单独授权，未开启时可使用表单。按 Ctrl+C 停止服务。", flush=True)
    if not args.no_open:
        threading.Timer(0.35, webbrowser.open, args=[url]).start()
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit("需要 Python 3.9 或更高版本。")
    main()
