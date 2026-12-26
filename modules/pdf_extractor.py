"""Dual-engine PDF text extractor (Poppler pdftotext + pypdf) with lock-free Zotero WAL snapshot lookup.

Reusable standalone module designed to avoid two classic local-library failure modes:
1. Single-page malformed PDF operators crashing pypdf and marking readable papers as corrupt/failed.
2. Reading a live ~/Zotero/zotero.sqlite directly causing 'database is locked' and silently dropping metadata.
"""
from __future__ import annotations

import atexit
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unicodedata
from pathlib import Path

PDFTOTEXT_BIN = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"
PDFINFO_BIN = shutil.which("pdfinfo") or "/opt/homebrew/bin/pdfinfo"
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"\"“”<>\[\]()]{6,}", re.I)
ARX_RE = re.compile(r"arXiv[:\s]*(\d{4}\.\d{4,5})", re.I)
PLACEHOLDER_DOI = re.compile(r"(nnnnnnn|xxxxxxx|0000000|example\.com|\.nnn|ffffffff)", re.I)

_ZSNAP_LOCK = threading.Lock()
_ZSNAP_STATE: dict[str, object] = {"sig": None, "dir": None, "db": None}


def _cleanup_zsnap() -> None:
    d = _ZSNAP_STATE.get("dir")
    if isinstance(d, str) and Path(d).exists():
        shutil.rmtree(d, ignore_errors=True)


atexit.register(_cleanup_zsnap)


def clean_page_text(raw: str, *, collapse_whitespace: bool = False) -> str:
    """Normalize NFKC, drop NUL & soft hyphens, and rejoin English line-break hyphenation."""
    if not raw:
        return ""
    s = raw.encode("utf-8", "backslashreplace").decode("utf-8").replace("\x00", "").replace("\xad", "")
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"([A-Za-z]{2,})-\r?\n([a-z]{2,})", r"\1\2", s)
    return " ".join(s.split()) if collapse_whitespace else s


def poppler_extract_pages(pdf_path: Path, *, max_pages: int | None = None) -> list[str] | None:
    if not PDFTOTEXT_BIN or not Path(PDFTOTEXT_BIN).exists():
        return None
    cmd = [PDFTOTEXT_BIN]
    if max_pages:
        cmd.extend(["-f", "1", "-l", str(max_pages)])
    cmd.extend([str(pdf_path), "-"])
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=90)
        if r.stdout:
            txt = r.stdout.decode("utf-8", errors="replace")
            return [clean_page_text(pg) for pg in txt.rstrip("\f").split("\f")]
    except Exception:
        pass
    return None


def poppler_page_count(pdf_path: Path) -> int:
    if not PDFINFO_BIN or not Path(PDFINFO_BIN).exists():
        return 0
    try:
        r = subprocess.run([PDFINFO_BIN, str(pdf_path)], capture_output=True, text=True, timeout=15)
        m = re.search(r"^Pages:\s*(\d+)", r.stdout, flags=re.M)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def extract_pages_resilient(
    pdf_path: Path,
    *,
    prefer_poppler: bool = False,
    collapse_whitespace: bool = False,
    min_chars: int = 180,
) -> tuple[list[str], str]:
    """Extract per-page text with automatic fallback between pypdf and Poppler pdftotext."""
    poppler_pages = poppler_extract_pages(pdf_path) if prefer_poppler else None
    if poppler_pages and sum(len(x.strip()) for x in poppler_pages) >= min_chars:
        pages = [clean_page_text(x, collapse_whitespace=collapse_whitespace) for x in poppler_pages]
        return pages, "pdftotext"

    pypdf_pages: list[str] | None = None
    failed_indices: list[int] = []
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("encrypted_pdf")
        pypdf_pages = []
        for idx, page in enumerate(reader.pages):
            try:
                pypdf_pages.append(clean_page_text(page.extract_text() or "", collapse_whitespace=collapse_whitespace))
            except Exception:
                pypdf_pages.append("")
                failed_indices.append(idx)
    except ValueError:
        raise
    except Exception:
        pypdf_pages = None

    pypdf_chars = sum(len(x.strip()) for x in (pypdf_pages or []))
    if pypdf_pages is None or failed_indices or pypdf_chars < min_chars:
        if poppler_pages is None:
            poppler_pages = poppler_extract_pages(pdf_path)
        if poppler_pages is not None:
            poppler_clean = [clean_page_text(x, collapse_whitespace=collapse_whitespace) for x in poppler_pages]
            poppler_chars = sum(len(x.strip()) for x in poppler_clean)
            if pypdf_pages is None:
                if poppler_chars >= min_chars:
                    return poppler_clean, "pdftotext_fallback"
            elif failed_indices and len(poppler_clean) == len(pypdf_pages):
                if poppler_chars > pypdf_chars * 1.15:
                    return poppler_clean, "pdftotext_fallback"
                merged = list(pypdf_pages)
                for idx in failed_indices:
                    merged[idx] = poppler_clean[idx]
                if sum(len(x.strip()) for x in merged) >= min_chars:
                    return merged, "pypdf_with_pdftotext_page_patch"
            elif poppler_chars > pypdf_chars and poppler_chars >= min_chars:
                return poppler_clean, "pdftotext_fallback"

    if pypdf_pages and pypdf_chars >= min_chars:
        return pypdf_pages, "pypdf"
    raise ValueError("no_text_layer_pending_OCR")


def extract_doi_from_pages(pages: list[str], *, max_pages: int = 3) -> str | None:
    head = "\n".join(pages[:max_pages])
    cands = [
        m.rstrip(".,;:)]}'\"")
        for m in DOI_RE.findall(head.replace("\n", " "))
        if not PLACEHOLDER_DOI.search(m)
    ]
    if cands:
        cands.sort(key=lambda x: (len(x), x.lower()))
        return cands[0].lower()
    m_arx = ARX_RE.search(head)
    return f"10.48550/arXiv.{m_arx.group(1)}" if m_arx else None


def _zotero_db_sig(db_path: Path):
    sig = []
    for suf in ("", "-wal"):
        p = Path(str(db_path) + suf)
        if p.exists():
            st = p.stat()
            sig.append((suf, st.st_size, st.st_mtime_ns))
    return tuple(sig)


def get_zotero_snapshot_db(zotero_db: Path) -> Path | None:
    if not zotero_db.exists():
        return None
    sig = _zotero_db_sig(zotero_db)
    with _ZSNAP_LOCK:
        if _ZSNAP_STATE["sig"] == sig and _ZSNAP_STATE["db"] and Path(str(_ZSNAP_STATE["db"])).exists():
            return Path(str(_ZSNAP_STATE["db"]))
        old_dir = _ZSNAP_STATE.get("dir")
        snap_dir = Path(tempfile.mkdtemp(prefix="lithhub_zsnap_"))
        try:
            for suf in ("", "-wal", "-shm"):
                src = Path(str(zotero_db) + suf)
                if src.exists():
                    shutil.copy2(src, snap_dir / src.name)
            snap_db = snap_dir / zotero_db.name
            _ZSNAP_STATE.update({"sig": sig, "dir": str(snap_dir), "db": str(snap_db)})
        except Exception:
            shutil.rmtree(snap_dir, ignore_errors=True)
            return None
        if isinstance(old_dir, str) and Path(old_dir).exists():
            shutil.rmtree(old_dir, ignore_errors=True)
        return Path(str(_ZSNAP_STATE["db"]))


def fetch_zotero_metadata_by_storage_pdf(pdf_path: Path, zotero_db: Path, zotero_storage: Path) -> dict:
    """Read-only, lock-free Zotero metadata lookup by storage/<KEY>/<file>.pdf."""
    try:
        resolved = pdf_path.resolve()
        if not resolved.is_relative_to(zotero_storage.resolve()):
            return {}
        rel = resolved.relative_to(zotero_storage.resolve())
        if len(rel.parts) < 2:
            return {}
        storage_key = rel.parts[0]
    except Exception:
        return {}

    snap_db = get_zotero_snapshot_db(zotero_db)
    if not snap_db:
        return {}

    try:
        con = sqlite3.connect(f"file:{snap_db}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT ia.parentItemID FROM items a JOIN itemAttachments ia ON ia.itemID=a.itemID WHERE a.key=?",
                (storage_key,),
            ).fetchone()
            if not row or not row[0]:
                return {}
            pid = row[0]
            fields = dict(
                con.execute(
                    "SELECT f.fieldName, dv.value FROM itemData d JOIN fields f ON f.fieldID=d.fieldID "
                    "JOIN itemDataValues dv ON dv.valueID=d.valueID WHERE d.itemID=?",
                    (pid,),
                ).fetchall()
            )
            creators = con.execute(
                "SELECT c.firstName, c.lastName, c.fieldMode, ct.creatorType "
                "FROM itemCreators ic JOIN creators c ON c.creatorID=ic.creatorID "
                "JOIN creatorTypes ct ON ct.creatorTypeID=ic.creatorTypeID "
                "WHERE ic.itemID=? ORDER BY ic.orderIndex",
                (pid,),
            ).fetchall()
        finally:
            con.close()
    except Exception:
        return {}

    authors = []
    for first, last, mode, ctype in creators:
        if ctype != "author":
            continue
        name = (last or "").strip() if (mode == 1 or not first) else f"{(first or '').strip()} {(last or '').strip()}".strip()
        if name:
            authors.append(name)

    m_yr = re.search(r"(19|20)\d{2}", str(fields.get("date") or ""))
    return {
        "title": (fields.get("title") or "").strip(),
        "doi": (fields.get("DOI") or "").strip(),
        "year": m_yr.group(0) if m_yr else "",
        "journal": (fields.get("publicationTitle") or fields.get("proceedingsTitle") or "").strip(),
        "authors": ", ".join(authors),
        "abstract_hint": (fields.get("abstractNote") or "").strip(),
    }
