"""Multi-format offline corpus reader with guarded optional parsers and stdlib fallbacks."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

from .schema_types import LoadedCorpus, MaterialArtifact

# Gate-C strictly guarded optional imports (every fragile import wrapped in try...except ImportError)
try:
    import fitz as _OPT_FITZ  # type: ignore
except ImportError:
    _OPT_FITZ = None

try:
    import pypdf as _OPT_PYPDF  # type: ignore
except ImportError:
    _OPT_PYPDF = None

try:
    import openpyxl as _OPT_OPENPYXL  # type: ignore
except ImportError:
    _OPT_OPENPYXL = None

try:
    import docx as _OPT_DOCX  # type: ignore
except ImportError:
    _OPT_DOCX = None

_SKIP_NAMES = frozenset({"case.json", "input.json", "result.json", "task.md", "task.txt"})
_SS_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MAX_LINES = 360
_MAX_ROWS = 200


def safe_display_name(raw_path: str | Path) -> str:
    """Return a clean POSIX basename/relative label without exposing host OS absolute roots."""
    p = Path(str(raw_path))
    return p.name or "case.json"


def compute_file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            while block := stream.read(65536):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def decode_text_file(path: Path) -> str:
    for codec in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=codec)
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def parse_json_safely(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, f"missing_file:{path.name}"
    raw = decode_text_file(path)
    if not raw.strip():
        return {}, None
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        return None, f"invalid_json:{path.name}:{exc.msg}"
    match parsed:
        case dict():
            return parsed, None
        case _:
            return None, f"non_object_json_root:{path.name}"


def _extract_table_records(grid: list[list[str]]) -> tuple[dict[str, str], ...]:
    cleaned = [[str(c).strip() for c in r] for r in grid if any(str(c).strip() for c in r)]
    if len(cleaned) < 2:
        return ()
    header = cleaned[0]
    counts: dict[str, int] = {}
    cols: list[str] = []
    for idx, cell in enumerate(header):
        base = cell or f"col_{idx + 1}"
        n = counts.get(base, 0)
        counts[base] = n + 1
        cols.append(base if n == 0 else f"{base}_{n}")
    records: list[dict[str, str]] = []
    for row in cleaned[1 : _MAX_ROWS + 1]:
        rec = {col: (row[i] if i < len(row) else "") for i, col in enumerate(cols)}
        if any(rec.values()):
            records.append(rec)
    return tuple(records)


def _read_delimited(path: Path) -> tuple[tuple[str, ...], tuple[dict[str, str], ...]]:
    text = decode_text_file(path)
    non_empty = [ln for ln in text.splitlines() if ln.strip()]
    if not non_empty:
        return (), ()
    sep = "\t" if (path.suffix.lower() == ".tsv" or "\t" in non_empty[0]) else ","
    if sep == "," and "," not in non_empty[0] and ";" in non_empty[0]:
        sep = ";"
    try:
        grid = list(csv.reader(io.StringIO("\n".join(non_empty)), delimiter=sep))
    except csv.Error:
        grid = [ln.split(sep) for ln in non_empty]
    return tuple(non_empty[:_MAX_LINES]), _extract_table_records(grid)


def _xlsx_col_index(ref: str) -> int:
    letters = "".join(ch for ch in (ref or "") if ch.isalpha()).upper()
    acc = 0
    for ch in letters:
        acc = acc * 26 + (ord(ch) - 64)
    return max(0, acc - 1)


def _read_xlsx(path: Path) -> tuple[str, tuple[str, ...], tuple[dict[str, str], ...]]:
    if _OPT_OPENPYXL is not None:
        try:
            wb = _OPT_OPENPYXL.load_workbook(filename=str(path), read_only=True, data_only=True)
            all_rows: list[dict[str, str]] = []
            preview: list[str] = []
            for sheet in wb.worksheets:
                grid = [
                    ["" if cell is None else str(cell) for cell in row]
                    for row in sheet.iter_rows(values_only=True)
                ]
                recs = _extract_table_records(grid)
                for r in recs:
                    r_copy = dict(r)
                    r_copy.setdefault("_sheet", sheet.title)
                    all_rows.append(r_copy)
                preview.extend("\t".join(r) for r in grid[:40])
            wb.close()
            if all_rows or preview:
                return "openpyxl", tuple(preview[:_MAX_LINES]), tuple(all_rows[:_MAX_ROWS])
        except Exception:
            pass

    # Pure-stdlib OOXML zip fallback
    try:
        with zipfile.ZipFile(path) as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                shared = [
                    "".join(t.text or "" for t in si.iter(f"{_SS_NS}t"))
                    for si in sroot.findall(f"{_SS_NS}si")
                ]
            sheet_names = sorted(
                n for n in zf.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
            )
            all_rows = []
            preview = []
            for sname in sheet_names:
                sroot = ET.fromstring(zf.read(sname))
                grid: list[list[str]] = []
                for row_el in sroot.iter(f"{_SS_NS}row"):
                    cells: dict[int, str] = {}
                    for c_el in row_el.findall(f"{_SS_NS}c"):
                        col_i = _xlsx_col_index(c_el.get("r") or "A1")
                        ctype = c_el.get("t") or "n"
                        if ctype == "inlineStr":
                            is_el = c_el.find(f"{_SS_NS}is")
                            val = "".join(t.text or "" for t in is_el.iter(f"{_SS_NS}t")) if is_el is not None else ""
                        else:
                            v_el = c_el.find(f"{_SS_NS}v")
                            raw_v = v_el.text if (v_el is not None and v_el.text is not None) else ""
                            if ctype == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                                val = shared[int(raw_v)]
                            else:
                                val = raw_v
                        cells[col_i] = val
                    if cells:
                        w = max(cells) + 1
                        grid.append([cells.get(i, "") for i in range(w)])
                all_rows.extend(_extract_table_records(grid))
                preview.extend("\t".join(r) for r in grid[:40])
            return "stdlib_ooxml", tuple(preview[:_MAX_LINES]), tuple(all_rows[:_MAX_ROWS])
    except Exception:
        return "unavailable", (), ()


def _read_docx(path: Path) -> tuple[str, tuple[str, ...]]:
    if _OPT_DOCX is not None:
        try:
            doc = _OPT_DOCX.Document(str(path))
            lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
            for tbl in doc.tables:
                for row in tbl.rows:
                    joined = "\t".join(c.text.strip() for c in row.cells)
                    if joined.strip():
                        lines.append(joined)
            if lines:
                return "python_docx", tuple(lines[:_MAX_LINES])
        except Exception:
            pass

    try:
        with zipfile.ZipFile(path) as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        lines: list[str] = []
        body = root.find(f"{_W_NS}body")
        if body is not None:
            for node in body:
                if node.tag == f"{_W_NS}p":
                    txt = "".join(t.text or "" for t in node.iter(f"{_W_NS}t")).strip()
                    if txt:
                        lines.append(txt)
                elif node.tag == f"{_W_NS}tbl":
                    for tr in node.findall(f"{_W_NS}tr"):
                        row_txt = "\t".join(
                            "".join(t.text or "" for t in tc.iter(f"{_W_NS}t")).strip()
                            for tc in tr.findall(f"{_W_NS}tc")
                        )
                        if row_txt.strip():
                            lines.append(row_txt)
        return ("stdlib_docx", tuple(lines[:_MAX_LINES])) if lines else ("unavailable", ())
    except Exception:
        return "unavailable", ()


def _read_pdf(path: Path) -> tuple[str, tuple[str, ...]]:
    if _OPT_FITZ is not None:
        try:
            doc = _OPT_FITZ.open(str(path))
            lines: list[str] = []
            for p_idx, page in enumerate(doc, start=1):
                for ln in (page.get_text("text") or "").splitlines():
                    s = ln.strip()
                    if s:
                        lines.append(f"[p.{p_idx}] {s}")
            doc.close()
            if lines:
                return "pymupdf", tuple(lines[:_MAX_LINES])
        except Exception:
            pass

    if _OPT_PYPDF is not None:
        try:
            reader = _OPT_PYPDF.PdfReader(str(path))
            lines = []
            for p_idx, page in enumerate(reader.pages, start=1):
                for ln in (page.extract_text() or "").splitlines():
                    s = ln.strip()
                    if s:
                        lines.append(f"[p.{p_idx}] {s}")
            if lines:
                return "pypdf", tuple(lines[:_MAX_LINES])
        except Exception:
            pass

    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, "-layout", "-enc", "UTF-8", str(path), "-"],
                capture_output=True,
                timeout=25,
            )
            if proc.returncode == 0:
                text = proc.stdout.decode("utf-8", errors="ignore")
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                if lines:
                    return "pdftotext", tuple(lines[:_MAX_LINES])
        except Exception:
            pass

    # Pure-stdlib Flate stream literal text extractor fallback
    try:
        blob = path.read_bytes()
        extracted: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", blob, re.S):
            chunk = m.group(1)
            for candidate in (chunk,):
                try:
                    buf = zlib.decompress(candidate)
                except zlib.error:
                    buf = candidate
                if b"BT" not in buf:
                    continue
                parts = [
                    p.decode("utf-8", errors="ignore").strip()
                    for p in re.findall(rb"\(([^()\\]{3,200})\)", buf)
                ]
                joined = " ".join(p for p in parts if p and sum(ch.isprintable() for ch in p) / len(p) > 0.8)
                if len(joined) >= 12:
                    extracted.append(joined)
        if extracted:
            return "stdlib_pdf", tuple(extracted[:_MAX_LINES])
    except Exception:
        pass
    return "unavailable", ()


def _ingest_single_material(path: Path, base_dir: Path) -> MaterialArtifact | None:
    rel = path.relative_to(base_dir).as_posix()
    ext = path.suffix.lower()
    match ext:
        case ".csv" | ".tsv":
            lines, rows = _read_delimited(path)
            return MaterialArtifact(rel, "table", "csv", lines, rows)
        case ".xlsx":
            parser, lines, rows = _read_xlsx(path)
            return MaterialArtifact(rel, "table", parser, lines, rows)
        case ".docx":
            parser, lines = _read_docx(path)
            return MaterialArtifact(rel, "document", parser, lines, ())
        case ".pdf":
            parser, lines = _read_pdf(path)
            return MaterialArtifact(rel, "document", parser, lines, ())
        case ".md" | ".markdown" | ".txt" | ".json" | ".jsonl" | ".yaml" | ".yml":
            txt = decode_text_file(path)
            lines = tuple(ln.rstrip() for ln in txt.splitlines() if ln.strip())[:_MAX_LINES]
            return MaterialArtifact(rel, "text", "utf8", lines, ())
        case _:
            return None


def discover_case_file(target: Path) -> tuple[Path, Path]:
    """Resolve (case_file_path, case_directory) from either a file or directory argument."""
    if target.is_file():
        return target, target.parent
    if target.is_dir():
        for name in ("case.json", "input.json"):
            cand = target / name
            if cand.is_file():
                return cand, target
        for sub in sorted(target.rglob("*.json")):
            if sub.name.lower() in ("case.json", "input.json"):
                return sub, sub.parent
        return target / "case.json", target
    return target, target.parent


def _find_environment_siblings(base_dir: Path, primary_case: Path) -> tuple[tuple[str, str], ...]:
    """Locate sibling multi-case files under safe runtime directories only (never climbing host repo)."""
    found: list[tuple[str, str]] = []
    seen = {primary_case.resolve()} if primary_case.exists() else set()
    search_roots = [
        base_dir / "environment" / "cases",
        base_dir.parent / "environment" / "cases",
        Path("/input/environment/cases"),
    ]
    for root in search_roots:
        if not root.is_dir():
            continue
        for cfile in sorted(root.rglob("*.json")):
            if cfile.name.lower() not in ("case.json", "input.json"):
                continue
            rc = cfile.resolve()
            if rc in seen:
                continue
            seen.add(rc)
            found.append((cfile.parent.name, str(cfile)))
    return tuple(found)


def load_case_corpus(case_or_dir: str | Path) -> LoadedCorpus:
    """Load case.json, task.md, sibling materials, and any environment multi-case paths."""
    raw_target = Path(str(case_or_dir))
    case_file, case_dir = discover_case_file(raw_target)
    exists = case_file.is_file()
    parsed, parse_err = parse_json_safely(case_file) if exists else (None, f"case_not_found:{case_file.name}")
    case_data = parsed if isinstance(parsed, dict) else {}

    task_text = ""
    if case_dir.is_dir():
        for tname in ("task.md", "task.txt", "task-instruction.txt"):
            tp = case_dir / tname
            if tp.is_file():
                task_text = decode_text_file(tp).strip()
                break

    materials: list[MaterialArtifact] = []
    if case_dir.is_dir():
        for child in sorted(case_dir.iterdir()):
            if not child.is_file():
                continue
            if child.name.lower() in _SKIP_NAMES or child.name == case_file.name:
                continue
            art = _ingest_single_material(child, case_dir)
            if art is not None:
                materials.append(art)

    siblings = _find_environment_siblings(case_dir, case_file) if case_dir.is_dir() else ()
    return LoadedCorpus(
        case_path=str(case_file),
        case_basename=safe_display_name(case_file),
        case_sha256=compute_file_sha256(case_file),
        case_exists=exists,
        case_parse_error=parse_err,
        case_data=case_data,
        task_text=task_text,
        materials=tuple(materials),
        sibling_cases=siblings,
    )
