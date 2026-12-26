#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Portable, read-only macOS Mail.app watcher for PDF attachments & AbleSci (科研通) assist links.

Zero hardcoded email addresses or account GUIDs — reads config.local.json and
provides `discover-accounts` to detect local Mail.app IMAP account GUIDs safely.
Never modifies Mail.app cache (uses shutil.copy2 for cached attachments).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime
from email import message_from_bytes, policy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
from modules.config_loader import load_config, resolve_path

CFG = load_config()
MAIL_CFG = CFG["mail_watch"]
STATE_DIR = REPO_ROOT / "logs" / "mail_watch"
PDF_INBOX = resolve_path(CFG["paths"]["inbox_dir"]) or (Path.home() / "Documents/PDF_Library/inbox")
MAIL_ROOT = Path.home() / "Library/Mail"
ASSIST_URL_RE = re.compile(r"https?://(?:www\.)?ablesci\.com/assist/detail\?[^\s\"'<>）)]+")
PDFTOTEXT_BIN = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def sanitize_filename(name: str) -> str:
    name = name.replace("\r", " ").replace("\n", " ")
    name = re.sub(r"[/\\:*?\"<>|\x00-\x1f]", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name[:180]


def unique_inbox_dest(filename: str) -> Path:
    PDF_INBOX.mkdir(parents=True, exist_ok=True)
    dest = PDF_INBOX / filename
    stem, suffix = dest.stem, dest.suffix
    n = 2
    while dest.exists():
        dest = PDF_INBOX / f"{stem} ({n}){suffix}"
        n += 1
    return dest


def open_mail_db(ver: str) -> sqlite3.Connection:
    db = MAIL_ROOT / ver / "MailData" / "Envelope Index"
    for _ in range(3):
        try:
            return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        except sqlite3.OperationalError:
            time.sleep(1.5)
    raise RuntimeError(f"无法打开 Mail.app Envelope Index: {db}")


def discover_accounts(ver: str) -> list[dict]:
    con = open_mail_db(ver)
    try:
        rows = con.execute("SELECT DISTINCT url FROM mailboxes WHERE url LIKE 'imap://%/INBOX'").fetchall()
    finally:
        con.close()
    out = []
    for (url,) in rows:
        m = re.match(r"imap://([^/]+)/INBOX$", url or "")
        if m:
            guid = m.group(1)
            data_ok = any((MAIL_ROOT / ver / guid / "INBOX.mbox").glob("*/Data"))
            out.append({"account_guid": guid, "mailbox_url": url, "data_dir_found": data_ok})
    return out


def find_data_dir(ver: str, guid: str) -> Path | None:
    mbox = MAIL_ROOT / ver / guid / "INBOX.mbox"
    if not mbox.is_dir():
        return None
    for p in mbox.glob("*/Data"):
        if p.is_dir():
            return p
    return None


def find_message_file(data_dir: Path, rowid: int) -> Path | None:
    dirs = [data_dir / "Messages"] + [d / "Messages" for d in data_dir.iterdir() if d.is_dir()]
    for msgs in dirs:
        if not msgs.is_dir():
            continue
        for pat in (f"{rowid}.emlx", f"{rowid}.partial.emlx"):
            p = msgs / pat
            if p.exists():
                return p
    return None


def find_attachment_files(data_dir: Path, rowid: int) -> list[Path]:
    found = []
    roots = [data_dir / "Attachments"] + [d / "Attachments" for d in data_dir.iterdir() if d.is_dir()]
    for root in roots:
        sub = root / str(rowid)
        if sub.is_dir():
            found.extend(p for p in sub.rglob("*") if p.is_file())
    return found


def parse_emlx(path: Path) -> tuple[str, list[tuple[str, bytes]]]:
    raw = path.read_bytes()
    first_nl = raw.index(b"\n")
    body = raw[first_nl + 1:]
    if body[:8] == b"bplist00" or body[:5] == b"<?xml":
        try:
            body = body[int(raw[:first_nl].strip()):]
        except ValueError:
            pass
    msg = message_from_bytes(body, policy=policy.default)
    texts, atts = [], []
    for part in msg.walk():
        fn = part.get_filename()
        if fn and part.get_content_maintype() != "multipart":
            atts.append((fn, part.get_payload(decode=True) or b""))
        elif part.get_content_type() in ("text/plain", "text/html"):
            try:
                texts.append(part.get_content())
            except Exception:
                pass
    return "\n".join(texts), atts


def scan_attachments(ver: str, guid: str, hours: int) -> dict:
    state_file = STATE_DIR / "attachments_state.json"
    state = load_json(state_file, {"processed": {}, "hashes": {}})
    data_dir = find_data_dir(ver, guid)
    if not data_dir:
        raise RuntimeError("找不到 Mail.app INBOX Data 目录，请先运行 discover-accounts 配置 account_guid")

    since = int(time.time()) - hours * 3600
    con = open_mail_db(ver)
    try:
        rows = con.execute(
            """
            SELECT m.ROWID, sub.subject, m.date_received
            FROM messages m
            JOIN subjects sub ON sub.ROWID = m.subject
            JOIN mailboxes mb ON mb.ROWID = m.mailbox
            WHERE mb.url = ? AND m.deleted = 0 AND m.date_received >= ?
              AND EXISTS (SELECT 1 FROM attachments a WHERE a.message = m.ROWID)
            ORDER BY m.date_received
            """,
            (f"imap://{guid}/INBOX", since),
        ).fetchall()
    finally:
        con.close()

    saved = []
    for rowid, subject, _ in rows:
        rid = str(rowid)
        if rid in state["processed"]:
            continue
        sources = [(p, sanitize_filename(p.name), False) for p in find_attachment_files(data_dir, rowid) if p.suffix.lower() == ".pdf"]
        emlx = find_message_file(data_dir, rowid)
        if not sources and emlx:
            _, mime_atts = parse_emlx(emlx)
            for fn, content in mime_atts:
                if fn.lower().endswith(".pdf") and content:
                    tmp = PDF_INBOX / f".tmp_{rid}.pdf"
                    PDF_INBOX.mkdir(parents=True, exist_ok=True)
                    tmp.write_bytes(content)
                    sources.append((tmp, sanitize_filename(fn), True))
        for src, name, is_tmp in sources:
            digest = sha256_file(src)
            if digest in state["hashes"]:
                if is_tmp:
                    src.unlink(missing_ok=True)
                continue
            dest = unique_inbox_dest(name)
            if is_tmp:
                shutil.move(str(src), str(dest))
            else:
                shutil.copy2(str(src), str(dest))  # Read-only on Mail.app cache!
            state["hashes"][digest] = str(dest)
            state["processed"][rid] = {"subject": subject, "file": str(dest), "sha256": digest}
            saved.append(str(dest))
    save_json(state_file, state)
    return {"downloaded": saved, "count": len(saved)}


def scan_ablesci(ver: str, guid: str, hours: int) -> dict:
    state_file = STATE_DIR / "ablesci_state.json"
    state = load_json(state_file, {"items": {}, "hashes": {}})
    data_dir = find_data_dir(ver, guid)
    if not data_dir:
        raise RuntimeError("找不到 Mail.app INBOX Data 目录，请先配置 account_guid")

    since = int(time.time()) - hours * 3600
    con = open_mail_db(ver)
    try:
        rows = con.execute(
            """
            SELECT m.ROWID, sub.subject, m.date_received
            FROM messages m
            JOIN subjects sub ON sub.ROWID = m.subject
            JOIN mailboxes mb ON mb.ROWID = m.mailbox
            WHERE mb.url = ? AND m.deleted = 0 AND m.date_received >= ?
              AND (sub.subject LIKE '%科研通%已有人应助%' OR sub.subject LIKE '%科研通%求助已完结%' OR sub.subject LIKE '%科研通%文献求助进展汇总%')
            ORDER BY m.date_received
            """,
            (f"imap://{guid}/INBOX", since),
        ).fetchall()
    finally:
        con.close()

    discovered = {}
    for rowid, subject, _ in rows:
        emlx = find_message_file(data_dir, rowid)
        if not emlx:
            continue
        text, _ = parse_emlx(emlx)
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()
        urls = ASSIST_URL_RE.findall(text)
        m_title = re.search(r"文献求助[：:]\s*(.+?)\s*(?:最新状态|提示|更新时间|查看这条求助|$)", plain)
        title_hint = m_title.group(1).strip()[:200] if (m_title and len(set(urls)) <= 1) else ""
        for u in urls:
            aid = (urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("id") or [""])[0].strip()
            if aid:
                cur = discovered.setdefault(aid, {"assist_id": aid, "url": f"https://www.ablesci.com/assist/detail?id={aid}", "title_hint": ""})
                if len(title_hint) > len(cur["title_hint"]):
                    cur["title_hint"] = title_hint

    pending = [v for k, v in sorted(discovered.items()) if state["items"].get(k, {}).get("status") not in ("downloaded", "expired", "skipped", "needs_login")]
    return {"pending": pending, "needs_login_count": sum(1 for v in state["items"].values() if v.get("status") == "needs_login")}


def validate_and_accept_pdf(assist_id: str, file_path: str, title_hint: str = "") -> dict:
    src = Path(file_path).expanduser().resolve()
    if not src.exists() or src.stat().st_size < 1024 or not src.open("rb").read(8).startswith(b"%PDF-"):
        raise ValueError("不是有效的 PDF 文件（可能为登录页 HTML 或损坏文件）")
    state_file = STATE_DIR / "ablesci_state.json"
    state = load_json(state_file, {"items": {}, "hashes": {}})
    digest = sha256_file(src)
    if digest in state["hashes"]:
        src.unlink(missing_ok=True)
        state["items"][assist_id] = {"status": "downloaded", "duplicate": True, "sha256": digest}
        save_json(state_file, state)
        return {"ok": True, "assist_id": assist_id, "duplicate": True}
    fname = sanitize_filename(f"ablesci_{assist_id}_{(title_hint or src.stem)[:90]}.pdf")
    dest = unique_inbox_dest(fname)
    shutil.move(str(src), str(dest))
    state["hashes"][digest] = str(dest)
    state["items"][assist_id] = {"status": "downloaded", "inbox_path": str(dest), "sha256": digest, "updated_at": datetime.now().isoformat(timespec="seconds")}
    save_json(state_file, state)
    return {"ok": True, "assist_id": assist_id, "inbox_path": str(dest)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Portable Read-Only Mail & AbleSci Watcher")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover-accounts")
    p_att = sub.add_parser("scan-attachments")
    p_att.add_argument("--hours", type=int, default=int(MAIL_CFG.get("window_hours", 48)))
    p_ab = sub.add_parser("scan-ablesci")
    p_ab.add_argument("--hours", type=int, default=int(MAIL_CFG.get("window_hours", 48)))
    p_acc = sub.add_parser("accept-download")
    p_acc.add_argument("assist_id")
    p_acc.add_argument("file_path")
    p_acc.add_argument("--title-hint", default="")

    a = ap.parse_args()
    ver = MAIL_CFG.get("macos_mail_version", "V10")
    guid = MAIL_CFG.get("account_guid", "")
    if a.cmd == "discover-accounts":
        print(json.dumps(discover_accounts(ver), ensure_ascii=False, indent=2))
    elif a.cmd == "scan-attachments":
        print(json.dumps(scan_attachments(ver, guid, a.hours), ensure_ascii=False, indent=2))
    elif a.cmd == "scan-ablesci":
        print(json.dumps(scan_ablesci(ver, guid, a.hours), ensure_ascii=False, indent=2))
    elif a.cmd == "accept-download":
        print(json.dumps(validate_and_accept_pdf(a.assist_id, a.file_path, a.title_hint), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
