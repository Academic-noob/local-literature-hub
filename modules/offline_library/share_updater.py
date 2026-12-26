#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分享包内置「一键更新文献库」脚本（Windows / macOS / Linux 通用，零配置）。

用法:
  1. 把新的 PDF 论文放进同目录的「待入库PDF」文件夹
  2. 双击「一键更新文献库_Windows.bat」或「一键更新文献库_Mac.command」
  3. 自动提取全文、补全标题/作者/期刊/年份/摘要、更新 index.html 与 fulltext_delta.js
"""
from __future__ import annotations

import collections
import hashlib
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX_HTML = ROOT / "index.html"
DELTA_JS = ROOT / "fulltext_delta.js"
PDF_DIR = ROOT / "PDF"
DROP_DIR = ROOT / "待入库PDF"
DONE_DIR = DROP_DIR / "已入库"
CACHE_FILE = ROOT / ".share_sha_cache.json"

UA = {"User-Agent": "offline-library-updater/1.0"}
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"\"“”<>\[\]()]{6,}", re.I)
ARX_RE = re.compile(r"arXiv[:\s]*(\d{4}\.\d{4,5})", re.I)
PLACEHOLDER_DOI = re.compile(r"(nnnnnnn|xxxxxxx|0000000|example\.com|\.nnn|ffffffff)", re.I)
ARX_NS = {"a": "http://www.w3.org/2005/Atom"}
STOP_WORDS = set(
    "the a an and or of for in on to with by from as at is are was were be been being "
    "this that these those we our their its it via using based study analysis review "
    "new novel high low effect effects properties property performance method methods "
    "results show paper work approach system systems model models".split()
)


def norm(s: str | None) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", s or "").casefold())


def clean_markup(s: str | None) -> str:
    if not s:
        return ""
    s = html_mod.unescape(str(s))
    s = re.sub(r"<\s*/?\s*(?:jats:)?[a-zA-Z][^>]*>", " ", s)
    s = re.sub(r"^\s*(?:Abstract|ABSTRACT|Summary|摘要)\s*[:：.\-–—]?\s*", "", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_page(raw: str) -> str:
    if not raw:
        return ""
    s = unicodedata.normalize("NFKC", raw).replace("\x00", "").replace("\xad", "")
    s = re.sub(r"([A-Za-z]{2,})-\r?\n([a-z]{2,})", r"\1\2", s)
    return " ".join(s.split())


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def extract_pages(pdf_path: Path) -> tuple[list[str], dict]:
    """Dual-engine extraction: Poppler pdftotext primary, pypdf fallback."""
    meta_info: dict = {}
    pdftotext = shutil.which("pdftotext") or ("/opt/homebrew/bin/pdftotext" if Path("/opt/homebrew/bin/pdftotext").exists() else None)
    pages: list[str] = []
    if pdftotext:
        try:
            r = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, timeout=90)
            if r.stdout:
                txt = r.stdout.decode("utf-8", errors="replace")
                pages = [clean_page(pg) for pg in txt.rstrip("\f").split("\f")]
        except Exception:
            pages = []

    try:
        from pypdf import PdfReader
        rd = PdfReader(str(pdf_path))
        if rd.is_encrypted:
            rd.decrypt("")
        info = rd.metadata or {}
        meta_info = {
            "title": str(info.get("/Title") or "").strip(),
            "author": str(info.get("/Author") or "").strip(),
        }
        if sum(map(len, pages)) < 180:
            py_pages = []
            for pg in rd.pages:
                try:
                    py_pages.append(clean_page(pg.extract_text() or ""))
                except Exception:
                    py_pages.append("")
            if sum(map(len, py_pages)) > sum(map(len, pages)):
                pages = py_pages
    except ImportError:
        if not pdftotext:
            raise RuntimeError("请先安装 pypdf（终端运行: pip install pypdf）或安装 Poppler（pdftotext）后再更新。")
    except Exception:
        pass

    if not pages or sum(map(len, pages)) < 50:
        raise ValueError("无法提取文字（可能为损坏文件或纯扫描件，需先 OCR）")
    return pages, meta_info


def extract_doi(pages: list[str]) -> str:
    head = "\n".join(pages[:3])
    cands = [m.rstrip(".,;:)]}'\"").lower() for m in DOI_RE.findall(head) if not PLACEHOLDER_DOI.search(m)]
    if cands:
        cands.sort(key=lambda x: (len(x), x))
        return cands[0]
    m_arx = ARX_RE.search(head)
    return f"10.48550/arXiv.{m_arx.group(1)}" if m_arx else ""


def http_json(url: str, timeout: int = 12):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def reconstruct_oa_abstract(inv: dict | None) -> str:
    if not inv or not isinstance(inv, dict):
        return ""
    pos = {i: w for w, idxs in inv.items() for i in idxs}
    return clean_markup(" ".join(pos[i] for i in sorted(pos)))


def fetch_online_meta(doi: str) -> dict:
    if not doi:
        return {}
    if doi.startswith("10.48550/arxiv."):
        aid = doi.split("arxiv.", 1)[1]
        try:
            req = urllib.request.Request(f"https://export.arxiv.org/api/query?id_list={aid}", headers=UA)
            root = ET.fromstring(urllib.request.urlopen(req, timeout=15).read())
            e = root.find("a:entry", ARX_NS)
            if e is not None:
                authors = [a.find("a:name", ARX_NS).text.strip() for a in e.findall("a:author", ARX_NS) if a.find("a:name", ARX_NS) is not None]
                sm = e.find("a:summary", ARX_NS)
                return {
                    "title": clean_markup(e.find("a:title", ARX_NS).text),
                    "authors": ", ".join(authors),
                    "journal": "arXiv preprint",
                    "year": e.find("a:published", ARX_NS).text[:4],
                    "abstract": clean_markup(sm.text if sm is not None else ""),
                    "src": "arXiv · DOI 核验",
                }
        except Exception:
            pass

    out: dict = {}
    try:
        w = http_json("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/"))["message"]
        authors = []
        for a in w.get("author") or []:
            nm = f"{a.get('given', '')} {a.get('family', '')}".strip() or a.get("name", "")
            if nm:
                authors.append(nm)
        yr = (w.get("issued", {}).get("date-parts") or [[""]])[0][0]
        out = {
            "title": clean_markup((w.get("title") or [""])[0]),
            "authors": ", ".join(authors),
            "journal": (w.get("container-title") or [""])[0],
            "year": str(yr or ""),
            "abstract": clean_markup(w.get("abstract") or ""),
            "src": "Crossref · DOI 核验",
        }
    except Exception:
        pass

    if not out.get("title") or not out.get("abstract"):
        try:
            oa = http_json("https://api.openalex.org/works/" + urllib.parse.quote("https://doi.org/" + doi, safe=":/"))
            ab = reconstruct_oa_abstract(oa.get("abstract_inverted_index"))
            if not out.get("title") and oa.get("title"):
                authors = [((au.get("author") or {}).get("display_name") or "").strip() for au in (oa.get("authorships") or [])]
                out = {
                    "title": clean_markup(oa.get("title")),
                    "authors": ", ".join(a for a in authors if a),
                    "journal": ((oa.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
                    "year": str(oa.get("publication_year") or ""),
                    "abstract": ab,
                    "src": "OpenAlex · DOI 核验",
                }
            elif ab and not out.get("abstract"):
                out["abstract"] = ab
                out["src"] = "OpenAlex · DOI 核验"
        except Exception:
            pass
    return out


def extract_pdf_abstract(pages: list[str]) -> str:
    head = " \n ".join(pages[:2])
    m = re.search(
        r"\bABSTRACT\b[:.\s]*([\s\S]{140,2400}?)(?=\b(?:1\.?\s*Introduction|INTRODUCTION|Keywords?|Key\s+words|Index\s+Terms|©\s*20)\b)",
        head,
        re.I,
    )
    if m:
        return clean_markup(m.group(1))
    m_cn = re.search(r"摘\s*要\s*[:：]?\s*([\s\S]{80,1500}?)(?=(?:关键词|关\s*键\s*词|Abstract|ABSTRACT|1\s*引言))", head)
    if m_cn:
        return clean_markup(m_cn.group(1))
    return ""


def auto_keywords(title: str, abstract: str, page1: str) -> list[str]:
    text = f"{title} {title} {abstract} {page1[:1500]}"
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}|[\u4e00-\u9fff]{2,6}", text)]
    counts = collections.Counter(w for w in words if w not in STOP_WORDS and not w.isdigit())
    return [w for w, _ in counts.most_common(7)] or ["literature"]


def load_existing_pdf_shas() -> set[str]:
    cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    shas, dirty = set(), False
    if PDF_DIR.exists():
        for p in PDF_DIR.glob("*.pdf"):
            st = p.stat()
            hit = cache.get(p.name)
            if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
                shas.add(hit[2])
            else:
                h = sha256_file(p)
                cache[p.name] = [st.st_size, st.st_mtime_ns, h]
                shas.add(h)
                dirty = True
    if dirty:
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return shas


def parse_existing_delta() -> dict[str, list]:
    if not DELTA_JS.exists():
        return {}
    txt = DELTA_JS.read_text(encoding="utf-8")
    out: dict[str, list] = {}
    for line in txt.splitlines():
        m = re.match(r"^(\d+):(\[.*\]),?$", line.strip())
        if m:
            try:
                out[m.group(1)] = json.loads(m.group(2))
            except Exception:
                pass
    return out


def save_delta(entries: dict[str, list]) -> None:
    lines = ["Object.assign(window.pdfText=window.pdfText||{},{"]
    for k in sorted(entries.keys(), key=int):
        lines.append(f"{k}:{json.dumps(entries[k], ensure_ascii=False)},")
    lines.append("});")
    tmp = DELTA_JS.with_name(f".{DELTA_JS.name}.{os.getpid()}.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(DELTA_JS)


def main() -> int:
    DROP_DIR.mkdir(exist_ok=True)
    DONE_DIR.mkdir(exist_ok=True)
    PDF_DIR.mkdir(exist_ok=True)

    if not INDEX_HTML.exists():
        print(f"错误: 未找到 {INDEX_HTML}，请先将整个分享包完整解压到一个文件夹再运行。")
        return 1

    new_pdfs = sorted(p for p in DROP_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.startswith("."))
    if not new_pdfs:
        print(f"「{DROP_DIR.name}」文件夹中暂无新 PDF。")
        print("提示: 请把要新增的 PDF 放进「待入库PDF」文件夹后再双击本工具。")
        return 0

    html = INDEX_HTML.read_text(encoding="utf-8")
    pre, rest = html.split("const data=", 1)
    raw_data, post = rest.split(";\nconst $=", 1)
    rows = json.loads(raw_data)

    seen_shas = load_existing_pdf_shas()
    seen_dois = {r["d"].lower() for r in rows if r.get("d")}
    seen_titles = {norm(r["a"]) for r in rows if r.get("a")}
    next_n = max((int(r["n"]) for r in rows), default=0) + 1
    delta_entries = parse_existing_delta()

    added, skipped, failed = [], [], []
    print(f"发现 {len(new_pdfs)} 个待入库 PDF，开始处理...\n")

    for pdf in new_pdfs:
        try:
            h = sha256_file(pdf)
            if h in seen_shas:
                print(f"  [跳过-内容重复] {pdf.name}")
                skipped.append(pdf.name)
                continue
            pages, meta_info = extract_pages(pdf)
            doi = extract_doi(pages)
            if doi and doi in seen_dois:
                print(f"  [跳过-同DOI已存在] {pdf.name} ({doi})")
                skipped.append(pdf.name)
                continue

            online = fetch_online_meta(doi) if doi else {}
            title = online.get("title") or meta_info.get("title") or pdf.stem.replace("_", " ").strip()
            if norm(title) in seen_titles:
                print(f"  [跳过-同标题已存在] {title[:60]}")
                skipped.append(pdf.name)
                continue

            abstract = online.get("abstract") or extract_pdf_abstract(pages)
            src = online.get("src") if online.get("abstract") else ("PDF · 原文自动提取" if abstract else "暂无可靠摘要")
            year = online.get("year") or ""
            if not year:
                my = re.search(r"\b(19\d{2}|20\d{2})\b", pdf.stem + " " + pages[0][:600])
                year = my.group(1) if my else ""

            n_str = str(next_n)
            rel_pdf = f"PDF/{next_n:04d}-1.pdf"
            shutil.copy2(pdf, ROOT / rel_pdf)

            rec = {
                "n": n_str,
                "a": title,
                "d": doi,
                "j": online.get("journal") or "",
                "y": year,
                "u": online.get("authors") or meta_info.get("author") or "",
                "s": abstract,
                "k": auto_keywords(title, abstract, pages[0]),
                "note": "",
                "p": [[rel_pdf, "PDF"]],
                "src": src,
                "type": 1 if abstract else 3,
                "added": True,
            }
            rows.append(rec)
            delta_entries[n_str] = [pages]
            seen_shas.add(h)
            if doi:
                seen_dois.add(doi)
            seen_titles.add(norm(title))
            next_n += 1

            # Move processed PDF to 待入库PDF/已入库/
            dst_done = DONE_DIR / pdf.name
            if dst_done.exists():
                dst_done = DONE_DIR / f"{pdf.stem}_{n_str}{pdf.suffix}"
            shutil.move(str(pdf), str(dst_done))
            added.append((n_str, title))
            print(f"  [✓ 已入库 #{n_str}] {title[:70]}")
        except Exception as e:
            failed.append((pdf.name, str(e)))
            print(f"  [✗ 失败] {pdf.name}: {e}")

    if added:
        save_delta(delta_entries)
        new_html = pre + "const data=" + json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c") + ";\nconst $=" + post
        tmp_html = INDEX_HTML.with_name(f".{INDEX_HTML.name}.{os.getpid()}.tmp")
        tmp_html.write_text(new_html, encoding="utf-8")
        tmp_html.replace(INDEX_HTML)
        # Refresh SHA cache
        load_existing_pdf_shas()

    print(f"\n=== 更新完成：新增 {len(added)} 篇 | 重复跳过 {len(skipped)} 篇 | 失败 {len(failed)} 篇 | 馆藏总数 {len(rows)} 篇 ===")
    if added and os.environ.get("NO_OPEN_BROWSER") != "1":
        webbrowser.open(INDEX_HTML.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
