"""Portable local, append-only offline literature library manager.

Reads all paths from config.local.json (falling back to config.example.json).
Zero hardcoded user paths; works on macOS, Linux, and Windows.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
from modules.config_loader import load_config, resolve_path
from modules.offline_library.ui_template import normalize_row_for_ui, render_fulltext_delta_js, render_html
from modules.pdf_extractor import extract_pages_resilient, fetch_zotero_metadata_by_storage_pdf

CFG = load_config()
PATHS = CFG["paths"]
OUT_DIR = resolve_path(PATHS["offline_library_outputs"]) or (REPO_ROOT / "outputs")
WORK_DIR = OUT_DIR / "HermesUpdate"
BASE_ZIP = OUT_DIR / "Library_v4.zip"
LOCAL_BASE_HTML = OUT_DIR / "本机文献检索_v4.html"
LOCAL_LATEST_HTML = OUT_DIR / "本机文献检索_最新.html"
LOCAL_DELTA_JS = OUT_DIR / "fulltext_delta.js"
ZOTERO_DB = resolve_path(PATHS["zotero_db"]) or (Path.home() / "Zotero/zotero.sqlite")
ZOTERO_STORAGE = resolve_path(PATHS["zotero_storage"]) or (Path.home() / "Zotero/storage")
DAILY_ROOT = resolve_path(PATHS["daily_literature_dir"]) or (Path.home() / "Desktop/DailyLiterature")
ACTIVE_RAG = resolve_path(PATHS.get("rag_active_library_json"))
CACHE_DIR = WORK_DIR / ".cache"
LOCK_FILE = WORK_DIR / ".lock"
OVERRIDES_FILE = WORK_DIR / "overrides.json"
SHARE_UPDATER_PY = Path(__file__).resolve().parent / "share_updater.py"
SHA_RE = re.compile(r"^[a-f0-9]{64}$")
NODE_BIN = shutil.which("node")

SHARE_BAT = '@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\npython 一键更新文献库.py\r\npause\r\n'
SHARE_COMMAND = '#!/bin/zsh\nset -e\nexport PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"\nDIR="$(cd "$(dirname "$0")" && pwd)"\ncd "$DIR"\npython3 "$DIR/一键更新文献库.py"\n'
SHARE_USAGE_TXT = (
    '离线文献库 · 使用与一键更新说明\n'
    '====================================\n\n'
    '【1. 浏览与检索文献（Windows / macOS 均无需安装任何软件）】\n'
    '  - 完整解压压缩包后双击 index.html 即可全文检索、查摘要、复制 BibTeX 并点击打开 PDF。\n\n'
    '【2. 后续自行新增论文（一键更新）】\n'
    '  - 把新 PDF 放进「待入库PDF」文件夹。\n'
    '  - Windows 双击「一键更新文献库_Windows.bat」；macOS 双击「一键更新文献库_Mac.command」。\n'
)


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def save_json(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def save_text(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


@contextlib.contextmanager
def update_lock():
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("a+") as lf:
        if fcntl is not None:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        elif msvcrt is not None:
            msvcrt.locking(lf.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                try:
                    lf.seek(0)
                    msvcrt.locking(lf.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass


def norm(t: str | None) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", t or "").casefold())


def norm_tokens(t: str | None) -> list[str]:
    s = unicodedata.normalize("NFKC", t or "").casefold()
    return [tok for tok in re.findall(r"[a-z0-9\u4e00-\u9fff]+", s) if len(tok) >= 2]


def sha256_file(p: Path) -> str:
    d = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(4194304):
            d.update(b)
    return d.hexdigest()


def report(d) -> None:
    print(json.dumps(d, ensure_ascii=False, indent=2))


def validate_sha(h: str) -> str:
    h = (h or "").strip().lower()
    if not SHA_RE.fullmatch(h):
        raise ValueError("完整 64 位小写 SHA-256 必填")
    return h


def _parse_html_rows(html: str) -> list[dict]:
    _, r = html.split("const data=", 1)
    raw, _ = r.split(";\nconst $=", 1)
    return json.loads(raw)


def load_base_rows() -> list[dict]:
    if not BASE_ZIP.exists():
        return []
    st = BASE_ZIP.stat()
    cache_file = CACHE_DIR / "base_rows_cache.json"
    if cache_file.exists():
        try:
            c = read_json(cache_file)
            if c.get("size") == st.st_size and c.get("mtime_ns") == st.st_mtime_ns:
                return c["rows"]
        except Exception:
            pass
    with zipfile.ZipFile(BASE_ZIP) as z:
        rows = _parse_html_rows(z.read("index.html").decode("utf-8"))
    try:
        save_json(cache_file, {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "rows": rows})
    except Exception:
        pass
    return rows


def load_local_base_rows() -> list[dict]:
    if not LOCAL_BASE_HTML.exists():
        return load_base_rows()
    st = LOCAL_BASE_HTML.stat()
    cache_file = CACHE_DIR / "local_base_rows_cache.json"
    if cache_file.exists():
        try:
            c = read_json(cache_file)
            if c.get("size") == st.st_size and c.get("mtime_ns") == st.st_mtime_ns:
                return c["rows"]
        except Exception:
            pass
    rows = _parse_html_rows(LOCAL_BASE_HTML.read_text(encoding="utf-8"))
    try:
        save_json(cache_file, {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "rows": rows})
    except Exception:
        pass
    return rows


def load_overrides() -> dict[str, dict]:
    if not OVERRIDES_FILE.exists():
        return {}
    data = read_json(OVERRIDES_FILE)
    return data if isinstance(data, dict) else {}


def apply_overrides(rows: list[dict]) -> list[dict]:
    ov = load_overrides()
    if not ov:
        return rows
    allowed_fields = {"a", "d", "j", "y", "u", "s", "k", "note", "src", "type", "ext_url", "broken_pdf"}
    out = []
    for r in rows:
        patch = ov.get(str(r.get("n")))
        if isinstance(patch, dict):
            nr = dict(r)
            for k, val in patch.items():
                if k in allowed_fields:
                    nr[k] = val
            out.append(nr)
        else:
            out.append(r)
    return out


def load_accepted_items() -> list[tuple[int, str, dict]]:
    dest = WORK_DIR / "accepted"
    if not dest.exists():
        return []
    out = []
    for p in dest.glob("*.json"):
        if p.name.endswith(".local.json"):
            continue
        r = read_json(p)
        out.append((int(r["n"]), p.stem, r))
    return sorted(out, key=lambda x: x[0])


def active_docs() -> tuple[str, list[dict]]:
    if ACTIVE_RAG and ACTIVE_RAG.exists():
        a = read_json(ACTIVE_RAG)
        docs = list(read_json(Path(a["manifest"]))["docs"].values())
        return a["generation"], docs
    # Fallback: directly scan Zotero storage PDFs when no RAG index is configured
    docs = []
    if ZOTERO_STORAGE.exists():
        for pdf in sorted(ZOTERO_STORAGE.rglob("*.pdf")):
            if pdf.is_symlink():
                continue
            h = sha256_file(pdf)
            zm = fetch_zotero_metadata_by_storage_pdf(pdf, ZOTERO_DB, ZOTERO_STORAGE)
            docs.append({
                "path": str(pdf),
                "status": "done",
                "sha256": h,
                "title": zm.get("title") or pdf.stem,
                "DOI": zm.get("doi") or "",
                "year": zm.get("year") or "",
                "journal": zm.get("journal") or "",
            })
    return "zotero-direct", docs


def scan() -> list[dict]:
    gen, docs = active_docs()
    base_json = WORK_DIR / "base.json"
    excl_json = WORK_DIR / "excluded.json"
    seen = set(read_json(base_json) if base_json.exists() else {}) | set(read_json(excl_json) if excl_json.exists() else {})
    rows = list(load_base_rows())
    for _, h, r in load_accepted_items():
        seen.add(h)
        rows.append(r)
    doi_map = {r["d"].lower(): r["n"] for r in rows if r.get("d")}
    title_map = {norm(r["a"]): r["n"] for r in rows if r.get("a")}
    out = []
    for x in docs:
        if x.get("status") != "done":
            continue
        p = Path(x["path"]).resolve()
        h = (x.get("sha256") or "").lower()
        if p.suffix.lower() != ".pdf" or h in seen or not SHA_RE.fullmatch(h):
            continue
        if not (p.is_relative_to(ZOTERO_STORAGE.resolve()) or (DAILY_ROOT.exists() and p.is_relative_to(DAILY_ROOT.resolve()))):
            continue
        seen.add(h)
        match = doi_map.get((x.get("DOI") or "").lower()) or title_map.get(norm(x.get("title")))
        out.append({
            "sha": h,
            "title": x.get("title"),
            "doi": x.get("DOI"),
            "possible_version_of": match,
            "path": str(p),
            "has_draft": (WORK_DIR / "drafts" / h / "review.json").exists(),
            "generation": gen,
        })
    return out


def prepare(h: str) -> None:
    h = validate_sha(h)
    a = next((x for x in scan() if x["sha"] == h), None)
    if a is None:
        raise ValueError("未在候选列表中找到该 SHA")
    p = Path(a["path"])
    if sha256_file(p) != h:
        raise ValueError("源文件已变化")
    f = WORK_DIR / "drafts" / h
    f.mkdir(parents=True, exist_ok=True)
    if (f / "review.json").exists():
        raise ValueError(f"已有待核对草稿: {f / 'review.json'}")
    shutil.copyfile(p, f / "paper.pdf")
    pages, engine = extract_pages_resilient(f / "paper.pdf", prefer_poppler=True, collapse_whitespace=True)
    zmeta = fetch_zotero_metadata_by_storage_pdf(p, ZOTERO_DB, ZOTERO_STORAGE)
    save_json(f / "pages.json", pages)
    save_json(f / "source.json", {"sha": h, "path": str(p.resolve()), "generation": a["generation"], "extract_engine": engine})
    review = {
        "title": zmeta.get("title") or a.get("title") or "",
        "doi": zmeta.get("doi") or a.get("doi") or "",
        "year": zmeta.get("year") or "",
        "journal": zmeta.get("journal") or "",
        "authors": zmeta.get("authors") or "",
        "abstract": "",
        "keywords": [],
        "possible_version_of": a["possible_version_of"],
        "allow_duplicate_version": False,
        "version_note": "",
        "decision": "review",
    }
    if zmeta.get("abstract_hint"):
        review["zotero_abstract_hint"] = zmeta["abstract_hint"]
    save_json(f / "review.json", review)
    report({"review_json": str(f / "review.json"), "extract_engine": engine, "pages_count": len(pages)})


def _node_check_js(js_text: str, label: str) -> bool:
    if not NODE_BIN or not Path(NODE_BIN).exists():
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(js_text)
        tmp_path = Path(tf.name)
    try:
        r = subprocess.run([NODE_BIN, "--check", str(tmp_path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Node JS 语法校验失败 ({label}): {(r.stderr or r.stdout)[:400]}")
        return True
    finally:
        tmp_path.unlink(missing_ok=True)


def publish_local() -> None:
    with update_lock():
        rows = [normalize_row_for_ui(r, added=False) for r in apply_overrides(load_local_base_rows())]
        items = load_accepted_items()
        delta_entries: list[tuple[str, list[str]]] = []
        for n, h, r in items:
            d = WORK_DIR / "drafts" / h
            src_meta = d / "source.json"
            pdf_uri = Path(read_json(src_meta)["path"]).resolve().as_uri() if src_meta.exists() else (d / "paper.pdf").resolve().as_uri()
            local_r = dict(r, p=[[pdf_uri, "PDF"]])
            rows.append(normalize_row_for_ui(local_r, added=True))
            delta_entries.append((str(n), read_json(d / "pages.json")))

        delta_js = render_fulltext_delta_js(delta_entries)
        html = render_html(rows)
        _node_check_js(delta_js, "fulltext_delta.js")
        m = re.search(r"<script>\n?(.*?)\n?</script>", html, flags=re.S)
        if m:
            _node_check_js(m.group(1), "index.html")
        save_text(LOCAL_DELTA_JS, delta_js)
        save_text(LOCAL_LATEST_HTML, html)
        report({
            "mode": "publish_local",
            "html": str(LOCAL_LATEST_HTML),
            "delta_js": str(LOCAL_DELTA_JS),
            "total_papers": len(rows),
            "added_papers": len(items),
        })


def _check_existing_server(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.0) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "hermes-library"
    except Exception:
        return False


def _pick_port(preferred: int) -> tuple[int, bool]:
    if _check_existing_server(preferred):
        return preferred, True
    for port in range(preferred, preferred + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port, False
            if _check_existing_server(port):
                return port, True
    raise RuntimeError(f"端口 {preferred}–{preferred + 29} 均被占用")


def _build_pdf_route_table(html_path: Path) -> dict[tuple[str, int], Path]:
    rows = _parse_html_rows(html_path.read_text(encoding="utf-8"))
    table: dict[tuple[str, int], Path] = {}
    for r in rows:
        n = str(r.get("n"))
        for idx, entry in enumerate(r.get("p") or [], start=1):
            raw_url = entry[0] if isinstance(entry, list) and entry else ""
            if raw_url.startswith("file://"):
                table[(n, idx)] = Path(urllib.parse.unquote(urllib.parse.urlparse(raw_url).path))
    return table


def serve(*, port: int | None = None, open_browser: bool = True) -> None:
    port = port or int(CFG["web_server"]["port"])
    if not LOCAL_LATEST_HTML.exists() or not LOCAL_DELTA_JS.exists():
        publish_local()

    chosen_port, already_running = _pick_port(port)
    url = f"http://127.0.0.1:{chosen_port}/"
    if already_running:
        print(f"本机文献检索服务已在运行: {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        return

    route_lock = threading.Lock()
    route_state: dict[str, object] = {"mtime_ns": -1, "routes": {}}

    def get_routes() -> dict[tuple[str, int], Path]:
        try:
            st = LOCAL_LATEST_HTML.stat().st_mtime_ns
        except OSError:
            return route_state["routes"]  # type: ignore[return-value]
        if st != route_state["mtime_ns"]:
            with route_lock:
                if st != route_state["mtime_ns"]:
                    route_state["routes"] = _build_pdf_route_table(LOCAL_LATEST_HTML)
                    route_state["mtime_ns"] = st
        return route_state["routes"]  # type: ignore[return-value]

    init_routes = get_routes()
    static_files = {
        "/": (LOCAL_LATEST_HTML, "text/html; charset=utf-8"),
        "/index.html": (LOCAL_LATEST_HTML, "text/html; charset=utf-8"),
        "/fulltext4.js": (OUT_DIR / "fulltext4.js", "application/javascript; charset=utf-8"),
        "/fulltext_delta.js": (LOCAL_DELTA_JS, "application/javascript; charset=utf-8"),
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_file(self, fp: Path, ctype: str, inline_name: str | None = None, head_only: bool = False):
            if not fp.exists() or not fp.is_file():
                self.send_error(404, "Not found")
                return
            size = fp.stat().st_size
            range_hdr = self.headers.get("Range")
            start, end, status = 0, size - 1, 200
            if range_hdr and range_hdr.startswith("bytes="):
                m = re.match(r"bytes=(\d*)-(\d*)", range_hdr)
                if m:
                    s_str, e_str = m.group(1), m.group(2)
                    if s_str:
                        start = int(s_str)
                        end = int(e_str) if e_str else size - 1
                    elif e_str:
                        start = max(size - int(e_str), 0)
                    if start > end or start >= size:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.end_headers()
                        return
                    end = min(end, size - 1)
                    status = 206
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-cache")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if inline_name:
                self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{urllib.parse.quote(inline_name)}")
            self.end_headers()
            if head_only:
                return
            with fp.open("rb") as f:
                f.seek(start)
                rem = length
                while rem > 0:
                    chunk = f.read(min(262144, rem))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    rem -= len(chunk)

        def _dispatch(self, head_only: bool = False):
            path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
            if path == "/health":
                payload = json.dumps({"ok": True, "app": "hermes-library", "pdfs": len(get_routes())}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(payload)
                return
            if path in static_files:
                fp, ctype = static_files[path]
                self._send_file(fp, ctype, head_only=head_only)
                return
            m = re.fullmatch(r"/pdf/([^/]+)/(\d+)\.pdf", path)
            if m:
                fp = get_routes().get((m.group(1), int(m.group(2))))
                if fp is None:
                    self.send_error(404, "PDF not found")
                    return
                self._send_file(fp, "application/pdf", inline_name=fp.name, head_only=head_only)
                return
            self.send_error(404, "Not found")

        def do_GET(self):
            self._dispatch(False)

        def do_HEAD(self):
            self._dispatch(True)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", chosen_port), Handler)
    print(f"本机文献检索服务已启动（127.0.0.1:{chosen_port}，映射 {len(init_routes)} 份只读 PDF，支持热重载）: {url}", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def _write_share_extras(out: zipfile.ZipFile) -> set[str]:
    names: set[str] = set()
    if SHARE_UPDATER_PY.exists():
        out.writestr("一键更新文献库.py", SHARE_UPDATER_PY.read_text(encoding="utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        names.add("一键更新文献库.py")
    out.writestr("一键更新文献库_Windows.bat", SHARE_BAT, compress_type=zipfile.ZIP_DEFLATED)
    names.add("一键更新文献库_Windows.bat")
    ci = zipfile.ZipInfo("一键更新文献库_Mac.command")
    ci.compress_type = zipfile.ZIP_DEFLATED
    ci.external_attr = 0o100755 << 16
    out.writestr(ci, SHARE_COMMAND.encode("utf-8"))
    names.add("一键更新文献库_Mac.command")
    out.writestr("使用说明.txt", SHARE_USAGE_TXT, compress_type=zipfile.ZIP_DEFLATED)
    names.add("使用说明.txt")
    out.writestr("待入库PDF/把新PDF放这里再双击一键更新.txt", "将新的 PDF 拖到此文件夹，然后返回上一级双击「一键更新文献库」。\n", compress_type=zipfile.ZIP_DEFLATED)
    names.add("待入库PDF/把新PDF放这里再双击一键更新.txt")
    return names


def publish_share(*, patch_only: bool = False, force: bool = False) -> None:
    """Build a clean recipient share ZIP containing ONLY: PDF library + web search + one-click updater."""
    with update_lock():
        items = load_accepted_items()
        if not items and not force:
            print("无已批准新增记录（如需刷新分享包界面可加 --force）")
            return
        rows = [normalize_row_for_ui(r, added=False) for r in apply_overrides(load_base_rows())]
        delta_entries: list[tuple[str, list[str]]] = []
        for n, h, r in items:
            d = WORK_DIR / "drafts" / h
            rows.append(normalize_row_for_ui(r, added=True))
            delta_entries.append((str(n), read_json(d / "pages.json")))
        delta_js = render_fulltext_delta_js(delta_entries)
        html = render_html(rows)
        _node_check_js(delta_js, "fulltext_delta.js")
        m = re.search(r"<script>\n?(.*?)\n?</script>", html, flags=re.S)
        if m:
            _node_check_js(m.group(1), "index.html")

        stamp = time.strftime("%Y%m%d_%H%M%S")
        target = OUT_DIR / f"{'Library_patch_' if patch_only else 'Library_'}{stamp}.zip"
        tmp = target.with_suffix(".partial")
        try:
            with zipfile.ZipFile(tmp, "x") as out:
                if not patch_only and BASE_ZIP.exists():
                    with zipfile.ZipFile(BASE_ZIP) as src:
                        for info in src.infolist():
                            if info.filename.startswith("PDF/") or info.filename == "fulltext4.js":
                                dst_info = zipfile.ZipInfo(info.filename, info.date_time)
                                dst_info.compress_type = info.compress_type
                                dst_info.external_attr = info.external_attr
                                dst_info.flag_bits = info.flag_bits & ~0x08
                                with src.open(info, "r") as a, out.open(dst_info, "w") as b:
                                    while blk := a.read(4194304):
                                        b.write(blk)
                for n, h, r in items:
                    out.write(WORK_DIR / "drafts" / h / "paper.pdf", r["p"][0][0], compress_type=zipfile.ZIP_STORED)
                out.writestr("fulltext_delta.js", delta_js, compress_type=zipfile.ZIP_DEFLATED)
                out.writestr("index.html", html, compress_type=zipfile.ZIP_DEFLATED)
                _write_share_extras(out)
            tmp.rename(target)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        report({"mode": "publish_patch" if patch_only else "publish_full", "zip": str(target), "total_papers": len(rows), "bundled_one_click_updater": True})


def main() -> None:
    ap = argparse.ArgumentParser(description="Portable Offline Literature Library Manager")
    ap.add_argument("action", choices=["status", "scan", "prepare", "publish-local", "publish", "serve"])
    ap.add_argument("sha", nargs="?")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--patch-only", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.action == "status":
        report({
            "outputs_dir": str(OUT_DIR),
            "base_v4_papers": len(load_base_rows()),
            "accepted_count": len(load_accepted_items()),
            "overrides_count": len(load_overrides()),
            "local_latest_html_exists": LOCAL_LATEST_HTML.exists(),
        })
    elif a.action == "scan":
        report(scan())
    elif a.action == "prepare":
        prepare(a.sha or "")
    elif a.action == "publish-local":
        publish_local()
    elif a.action == "publish":
        publish_share(patch_only=a.patch_only, force=a.force)
    elif a.action == "serve":
        serve(port=a.port, open_browser=not a.no_open)


if __name__ == "__main__":
    main()
