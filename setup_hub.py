#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Double-click automation console & cross-platform setup orchestrator for Local Literature Hub."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT))
from modules.config_loader import config_path, load_config, resolve_path

WEB_PLIST_LABEL = "com.local-literature-hub.web"


def ok_mark(flag: bool) -> str:
    return "✓" if flag else "✗"


def cmd_init(*, reset: bool = False) -> None:
    print("\n=== 1. 环境检测 ===")
    py_ok = sys.version_info >= (3, 10)
    pdftotext = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"
    pdfinfo = shutil.which("pdfinfo") or "/opt/homebrew/bin/pdfinfo"
    node = shutil.which("node")
    print(f"  [{ok_mark(py_ok)}] Python      : {sys.version.split()[0]} ({sys.executable})")
    print(f"  [{ok_mark(Path(pdftotext).exists())}] pdftotext   : {pdftotext if Path(pdftotext).exists() else '未安装 (建议 brew install poppler)'}")
    print(f"  [{ok_mark(Path(pdfinfo).exists())}] pdfinfo     : {pdfinfo if Path(pdfinfo).exists() else '未安装'}")
    print(f"  [{ok_mark(bool(node))}] Node.js     : {node or '可选（用于发布前 JS 语法自动校验）'}")

    try:
        import pypdf  # noqa: F401
        print("  [✓] pypdf       : 已安装")
    except ImportError:
        print("  [✗] pypdf       : 未安装（建议 pip install pypdf）")

    cfg_file = config_path()
    if cfg_file.exists() and not reset:
        print(f"\n=== 2. 本地配置已存在 ===\n  保留现有配置: {cfg_file}")
    else:
        cfg = load_config()
        cfg_file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n=== 2. 已生成本地配置 ===\n  路径: {cfg_file}")

    cfg = load_config()
    lib_root = resolve_path(cfg["paths"]["pdf_library_root"])
    inbox = resolve_path(cfg["paths"]["inbox_dir"])
    for d in (lib_root, inbox, lib_root / "corrupt" if lib_root else None, lib_root / "figures_ignored" if lib_root else None):
        if d:
            d.mkdir(parents=True, exist_ok=True)
    print(f"\n=== 3. 目录初始化完成 ===\n  统一新文献投放口: {inbox}")

    if platform.system() == "Darwin":
        print("\n=== 4. 检测 macOS Mail.app 账户（只读） ===")
        try:
            from modules.mail_watch.mail_watcher import discover_accounts
            accs = discover_accounts(cfg["mail_watch"].get("macos_mail_version", "V10"))
            if accs:
                for a in accs:
                    print(f"  - GUID: {a['account_guid']}  (Data={'OK' if a['data_dir_found'] else 'Missing'})")
                print("  提示: 如需启用 QQ 邮箱 / 科研通邮件监控，请将对应 GUID 填入 config.local.json 的 mail_watch.account_guid。")
            else:
                print("  未发现 IMAP INBOX（如不使用 Mail.app 监控可忽略）。")
        except Exception as e:
            print(f"  跳过 Mail.app 检测（如未授予完全磁盘访问权限可忽略）: {e}")


def cmd_install_web_service() -> None:
    if platform.system() != "Darwin":
        print("非 macOS 系统请直接运行 `python3 modules/offline_library/library_manager.py serve` 或双击 `start_windows.bat`。")
        return
    cfg = load_config()
    port = int(cfg["web_server"]["port"])
    plist_dir = Path.home() / "Library/LaunchAgents"
    plist_dir.mkdir(parents=True, exist_ok=True)
    plist_path = plist_dir / f"{WEB_PLIST_LABEL}.plist"
    logs_dir = REPO_ROOT / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    plist_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{WEB_PLIST_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{sys.executable}</string>
        <string>{REPO_ROOT / 'modules/offline_library/library_manager.py'}</string>
        <string>serve</string>
        <string>--port</string>
        <string>{port}</string>
        <string>--no-open</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>WorkingDirectory</key>
    <string>{REPO_ROOT}</string>
    <key>StandardOutPath</key>
    <string>{logs_dir / 'web.out.log'}</string>
    <key>StandardErrorPath</key>
    <string>{logs_dir / 'web.err.log'}</string>
</dict>
</plist>
"""
    plist_path.write_text(plist_xml, encoding="utf-8")
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)], capture_output=True, text=True)
    if r.returncode == 0:
        print(f"✓ 已安装并启动常驻检索服务 ({WEB_PLIST_LABEL}): http://127.0.0.1:{port}/")
    else:
        print(f"✗ 启动失败: {r.stderr or r.stdout}")


def cmd_uninstall_web_service() -> None:
    if platform.system() != "Darwin":
        print("仅 macOS 支持 LaunchAgent 卸载。")
        return
    plist_path = Path.home() / f"Library/LaunchAgents/{WEB_PLIST_LABEL}.plist"
    if plist_path.exists():
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True)
        plist_path.unlink(missing_ok=True)
        print(f"✓ 已卸载 {WEB_PLIST_LABEL}")
    else:
        print(f"未找到 {plist_path}")


def cmd_open_search() -> None:
    cfg = load_config()
    port = int(cfg["web_server"]["port"])
    url = f"http://127.0.0.1:{port}/"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.0) as r:
            if json.loads(r.read().decode("utf-8")).get("app") == "hermes-library":
                print(f"✓ 检测到本机检索服务已在运行，正在打开: {url}")
                webbrowser.open(url)
                return
    except Exception:
        pass
    print(f"正在启动本机文献检索服务并打开浏览器 ({url})...")
    subprocess.run([sys.executable, str(REPO_ROOT / "modules/offline_library/library_manager.py"), "serve", "--port", str(port)])


def cmd_check() -> None:
    cfg = load_config()
    port = int(cfg["web_server"]["port"])
    print("\n=== 全链路健康检查 ===")
    # 1. Web server health
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as r:
            print(f"  [✓] 本机检索服务 (:{port}): {r.read().decode('utf-8')}")
    except Exception:
        print(f"  [!] 本机检索服务 (:{port}): 未运行（可执行选项 2 打开）")

    # 2. Library status
    r = subprocess.run([sys.executable, str(REPO_ROOT / "modules/offline_library/library_manager.py"), "status"], capture_output=True, text=True)
    if r.returncode == 0:
        print("  [✓] 离线文献库状态:")
        for line in r.stdout.strip().splitlines():
            print("     ", line)
    else:
        print("  [!] 离线文献库状态读取失败:", (r.stderr or r.stdout)[:200])

    # 3. Inbox scan
    r2 = subprocess.run([sys.executable, str(REPO_ROOT / "modules/metadata/zotero_importer.py"), "scan"], capture_output=True, text=True)
    if r2.returncode == 0:
        items = json.loads(r2.stdout or "[]")
        print(f"  [✓] inbox 待处理新文献: {len(items)} 篇")
    else:
        print("  [!] inbox 扫描提示:", (r2.stderr or r2.stdout)[:200])


def interactive_menu() -> None:
    while True:
        print("\n==============================================")
        print("   Local Literature Hub · 双击自动化控制台")
        print("==============================================")
        print("  1) 一键初始化环境与 config.local.json")
        print("  2) 打开本机文献检索网页 (http://127.0.0.1:8765)")
        print("  3) 一键全链路体检（服务 / 离线库 / inbox 新文献）")
        print("  4) 刷新本机检索网页 (publish-local)")
        print("  5) 安装开机常驻检索服务 (macOS LaunchAgent)")
        print("  6) 卸载开机常驻检索服务 (macOS LaunchAgent)")
        print("  0) 退出")
        choice = input("\n请输入编号并回车: ").strip()
        if choice == "1":
            cmd_init()
        elif choice == "2":
            cmd_open_search()
        elif choice == "3":
            cmd_check()
        elif choice == "4":
            subprocess.run([sys.executable, str(REPO_ROOT / "modules/offline_library/library_manager.py"), "publish-local"])
        elif choice == "5":
            cmd_install_web_service()
        elif choice == "6":
            cmd_uninstall_web_service()
        elif choice == "0":
            break
        else:
            print("无效选项，请重试。")


def main() -> None:
    ap = argparse.ArgumentParser(description="Local Literature Hub Automation Orchestrator")
    ap.add_argument("action", nargs="?", default="menu", choices=["menu", "init", "open", "check", "install-web", "uninstall-web"])
    ap.add_argument("--reset", action="store_true", help="重置 config.local.json")
    a = ap.parse_args()
    if a.action == "menu":
        interactive_menu()
    elif a.action == "init":
        cmd_init(reset=a.reset)
    elif a.action == "open":
        cmd_open_search()
    elif a.action == "check":
        cmd_check()
    elif a.action == "install-web":
        cmd_install_web_service()
    elif a.action == "uninstall-web":
        cmd_uninstall_web_service()


if __name__ == "__main__":
    main()
