#!/usr/bin/env python3
"""Консольные шахматы для двух компьютеров в локальной сети."""
import argparse
import ipaddress
import json
import socket
import subprocess
import sys

from network import Link
from session import Session


def local_addresses():
    addresses = set()
    try:
        result = subprocess.run(["ip", "-j", "-4", "addr", "show", "up"], capture_output=True,
                                text=True, check=True, timeout=2)
        for interface in json.loads(result.stdout):
            addresses.update(item["local"] for item in interface.get("addr_info", []) if "local" in item)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    try:
        addresses.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(addr for addr in addresses if not ipaddress.ip_address(addr).is_loopback)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="role", required=True)
    host = actions.add_parser("host", help="создать партию и играть белыми")
    join = actions.add_parser("join", help="подключиться и играть чёрными")
    for sub in (host, join):
        sub.add_argument("--port", type=int, default=5050, help="TCP-порт (по умолчанию 5050)")
    host.add_argument("--minutes", type=int, default=0, help="минут на игрока (0 — без таймера)")
    host.add_argument("--increment", type=int, default=0, help="секунд за каждый сделанный ход")
    join.add_argument("address", help="IPv4-адрес или имя компьютера ведущего")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("порт должен быть в диапазоне 1–65535")
    hosting = args.role == "host"
    if hosting and not (0 <= args.minutes <= 1440 and 0 <= args.increment <= 3600):
        parser.error("допустимо 0–1440 минут и 0–3600 секунд добавления")
    if hosting and args.increment and not args.minutes:
        parser.error("--increment требует положительного --minutes")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.exit(1, "Запустите игру в интерактивном терминале.\n")
    try:
        import curses
        from tui import Screen
    except ImportError:
        parser.exit(1, "Нужен Python с модулем curses. В Windows используйте WSL или windows-curses.\n")
    try:
        if hosting:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server.bind(("", args.port))
                server.listen(1)
                print(f"Ожидание второго игрока на TCP-порту {args.port}. Ctrl+C — выход.")
                addresses = local_addresses() or ["IP_ВЕДУЩЕГО"]
                for addr in addresses:
                    join_args = f"join {addr} --port {args.port}"
                    print("Скачать и подключиться со второго компьютера одной командой:")
                    print(f"  git clone https://github.com/utkkat/lan_chess.git && python3 lan_chess/chess_lan.py {join_args}")
                    print("Если игра уже скачана, выполните в её папке:")
                    print(f"  python3 chess_lan.py {join_args}", flush=True)
                sock, _ = server.accept()
        else:
            print("Подключение к ведущему…", flush=True)
            sock = socket.create_connection((args.address, args.port), timeout=8)
        with sock:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            link = Link(sock)
            def play(win):
                game = Session(link, hosting, args.minutes * 60 if hosting else 0,
                               args.increment if hosting else 0)
                Screen(win, game).run()
            curses.wrapper(play)
    except KeyboardInterrupt:
        return 0
    except curses.error as exc:
        print("Не удалось открыть терминальный интерфейс:", exc, file=sys.stderr)
        return 1
    except OSError as exc:
        print("Ошибка соединения:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
