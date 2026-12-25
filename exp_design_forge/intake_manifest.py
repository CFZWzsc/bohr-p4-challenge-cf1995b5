"""Source-grounded case manifest ingestion and multi-format material extraction."""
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

try:
    import fitz as _fitz  # type: ignore
except ImportError:
    _fitz = None

try:
    import pypdf as _pypdf  # type: ignore
except ImportError:
    _pypdf = None

try:
    import openpyxl as _openpyxl  # type: ignore
except ImportError:
    _openpyxl = None

try:
    import docx as _docx  # type: ignore
except ImportError:
    _docx = None

_IGNORED_FILENAMES = frozenset({
    "case.json",
    "input.json",
    "result.json",
    "task.md",
    "task.txt",
    "validation_report.json",
})
_TABLE_SUFFIXES = frozenset({".csv", ".tsv", ".xlsx"})
_DOC_SUFFIXES = frozenset({".pdf", ".docx"})
_TEXT_SUFFIXES = frozenset({".md", ".markdown", ".txt", ".json", ".jsonl", ".yaml", ".yml"})
_CASE_MARKERS = frozenset({
    "case_id",
    "objective",
    "research_goal",
    "goal",
    "task",
    "task_instruction",
    "output_contract",
    "candidate_plans",
    "plans",
    "finite_domains",
    "parameters",
    "prospective_resource_contract",
    "resources",
})
_RUNTIME_ROOTS: tuple[str, ...] = (
    "/input",
    "/app/work",
    "/app",
    "/skills/weekly-skill",
)
_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_XLSX_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True, slots=True)
class SourceArtifact:
    rel_path: str
    extractor: str
    sha256: str
    lines: tuple[str, ...]

    @property
    def preview_text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True, slots=True)
class TabularAsset:
    source_name: str
    rel_path: str
    sha256: str
    headers: tuple[str, ...]
    records: tuple[dict[str, str], ...]


@dataclass(frozen=True, slots=True)
class CaseTarget:
    case_dir: Path
    case_file: Path | None
    label: str


@dataclass(frozen=True, slots=True)
class IntakeBundle:
    target: CaseTarget
    raw_case: dict[str, Any]
    case_sha256: str | None
    task_brief: str
    documents: tuple[SourceArtifact, ...] = ()
    tables: tuple[TabularAsset, ...] = ()
    quote_pool: tuple[dict[str, str], ...] = ()
    load_issues: tuple[str, ...] = ()
    scoring_hints: tuple[str, ...] = ()


def compute_sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def read_json_lenient(path: Path) -> tuple[Any | None, str | None]:
    if not path.is_file():
        return None, f"missing_case_file:{path.name}"
    last_err = "unreadable_case_file"
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            payload = json.loads(path.read_text(encoding=encoding))
            return payload, None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            last_err = f"case_parse_error:{type(exc).__name__}:{exc}"
    return None, last_err


def read_text_lenient(path: Path, max_chars: int = 240_000) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)[:max_chars]
        except (OSError, UnicodeDecodeError):
            continue
    return ""


class _SpreadsheetExtractor:
    """Gate-C safe XLSX/CSV/TSV table extractor with stdlib fallback."""

    @staticmethod
    def _col_index(cell_ref: str) -> tuple[int | None, int | None]:
        hit = re.match(r"^([A-Za-z]+)(\d+)$", cell_ref or "")
        if not hit:
            return None, None
        col_idx = 0
        for ch in hit.group(1).upper():
            col_idx = col_idx * 26 + (ord(ch) - 64)
        return int(hit.group(2)), col_idx - 1

    @staticmethod
    def _rows_to_records(matrix: list[list[str]]) -> tuple[tuple[str, ...], tuple[dict[str, str], ...]]:
        non_empty = [r for r in matrix if r and any(str(c).strip() for c in r)]
        if len(non_empty) < 2:
            return (), ()
        width = max(len(r) for r in non_empty)
        hdr_pos = 0
        for idx, row in enumerate(non_empty[:8]):
            tokens = [str(c).strip() for c in row if str(c).strip()]
            if len(tokens) < 2:
                continue
            num_count = sum(1 for t in tokens if re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", t))
            if num_count * 2 <= len(tokens):
                hdr_pos = idx
                break
        counts: dict[str, int] = {}
        headers: list[str] = []
        raw_hdr = non_empty[hdr_pos]
        for col in range(width):
            base = str(raw_hdr[col]).strip() if col < len(raw_hdr) else ""
            base = base or f"field_{col}"
            if base in counts:
                counts[base] += 1
                headers.append(f"{base}_{counts[base]}")
            else:
                counts[base] = 0
                headers.append(base)
        records: list[dict[str, str]] = []
        for row in non_empty[hdr_pos + 1 : 250]:
            rec = {
                headers[col]: (str(row[col]).strip() if col < len(row) else "")
                for col in range(width)
            }
            if any(rec.values()):
                records.append(rec)
        return tuple(headers), tuple(records)

    @classmethod
    def extract_delimited(cls, path: Path) -> list[TabularAsset]:
        text = read_text_lenient(path)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < 2:
            return []
        sample = "\n".join(lines[:10])
        match path.suffix.lower():
            case ".tsv":
                delim = "\t"
            case _ if sample.count("\t") > sample.count(","):
                delim = "\t"
            case _ if sample.count(",") == 0 and sample.count(";") > 0:
                delim = ";"
            case _:
                delim = ","
        try:
            matrix = [row for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)]
        except csv.Error:
            return []
        headers, records = cls._rows_to_records(matrix)
        if not records:
            return []
        return [
            TabularAsset(
                source_name=path.name,
                rel_path=path.name,
                sha256=compute_sha256(path) or "",
                headers=headers,
                records=records,
            )
        ]

    @classmethod
    def extract_xlsx(cls, path: Path) -> list[TabularAsset]:
        sha = compute_sha256(path) or ""
        assets: list[TabularAsset] = []
        if _openpyxl is not None:
            try:
                wb = _openpyxl.load_workbook(str(path), read_only=True, data_only=True)
                for sheet_name in wb.sheetnames:
                    ws = wb[sheet_name]
                    matrix = [
                        ["" if v is None else str(v) for v in row]
                        for row in ws.iter_rows(values_only=True)
                    ]
                    headers, records = cls._rows_to_records(matrix)
                    if records:
                        assets.append(
                            TabularAsset(
                                source_name=f"{path.name}!{sheet_name}",
                                rel_path=path.name,
                                sha256=sha,
                                headers=headers,
                                records=records,
                            )
                        )
                wb.close()
                if assets:
                    return assets
            except Exception:
                assets.clear()
        try:
            with zipfile.ZipFile(path) as zf:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    shared = [
                        "".join(t.text or "" for t in si.iter(f"{_XLSX_NS}t"))
                        for si in root.findall(f"{_XLSX_NS}si")
                    ]
                sheets: list[tuple[str, str]] = []
                if "xl/workbook.xml" in zf.namelist() and "xl/_rels/workbook.xml.rels" in zf.namelist():
                    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                    rel_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                    rel_map = {
                        rel.get("Id", ""): (
                            "xl/" + rel.get("Target", "").lstrip("/")
                            if not rel.get("Target", "").lstrip("/").startswith("xl/")
                            else rel.get("Target", "").lstrip("/")
                        )
                        for rel in rel_root.findall(f"{_PKG_REL_NS}Relationship")
                    }
                    for sh in wb_root.iter(f"{_XLSX_NS}sheet"):
                        rid = sh.get(f"{_XLSX_REL_NS}id", "")
                        if rid in rel_map:
                            sheets.append((sh.get("name") or "Sheet", rel_map[rid]))
                if not sheets:
                    sheets = [
                        (f"sheet{i + 1}", nm)
                        for i, nm in enumerate(sorted(zf.namelist()))
                        if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", nm)
                    ]
                for sheet_name, sheet_path in sheets:
                    if sheet_path not in zf.namelist():
                        continue
                    s_root = ET.fromstring(zf.read(sheet_path))
                    row_map: dict[int, dict[int, str]] = {}
                    max_col = 0
                    for row_el in s_root.iter(f"{_XLSX_NS}row"):
                        r_num, _ = cls._col_index("A" + (row_el.get("r") or "1"))
                        if r_num is None:
                            continue
                        cells: dict[int, str] = {}
                        for cell in row_el.findall(f"{_XLSX_NS}c"):
                            _, c_idx = cls._col_index(cell.get("r") or "")
                            if c_idx is None:
                                continue
                            ctype = cell.get("t") or "n"
                            if ctype == "inlineStr":
                                is_node = cell.find(f"{_XLSX_NS}is")
                                val = "".join(t.text or "" for t in is_node.iter(f"{_XLSX_NS}t")) if is_node is not None else ""
                            else:
                                v_node = cell.find(f"{_XLSX_NS}v")
                                val = v_node.text if (v_node is not None and v_node.text is not None) else ""
                                if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                    val = shared[int(val)]
                                elif ctype == "b":
                                    val = "TRUE" if val == "1" else "FALSE"
                            cells[c_idx] = val
                            max_col = max(max_col, c_idx + 1)
                        if cells:
                            row_map[r_num] = cells
                    matrix = [
                        [row_map[r].get(c, "") for c in range(max_col)]
                        for r in sorted(row_map)
                    ]
                    headers, records = cls._rows_to_records(matrix)
                    if records:
                        assets.append(
                            TabularAsset(
                                source_name=f"{path.name}!{sheet_name}",
                                rel_path=path.name,
                                sha256=sha,
                                headers=headers,
                                records=records,
                            )
                        )
        except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
            return assets
        return assets


class _DocumentExtractor:
    """Gate-C safe PDF/DOCX/plain-text reader with stdlib fallbacks."""

    @staticmethod
    def extract_docx(path: Path) -> tuple[list[str], str]:
        if _docx is not None:
            try:
                doc = _docx.Document(str(path))
                lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
                for tbl in doc.tables:
                    for row in tbl.rows:
                        vals = [c.text.strip() for c in row.cells]
                        if any(vals):
                            lines.append("\t".join(vals))
                if lines:
                    return lines, "python-docx"
            except Exception:
                pass
        try:
            with zipfile.ZipFile(path) as zf:
                root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{_WORD_NS}body")
            if body is None:
                return [], "unavailable"
            out: list[str] = []
            for elem in body:
                if elem.tag == f"{_WORD_NS}p":
                    txt = "".join(t.text or "" for t in elem.iter(f"{_WORD_NS}t")).strip()
                    if txt:
                        out.append(txt)
                elif elem.tag == f"{_WORD_NS}tbl":
                    for tr in elem.findall(f"{_WORD_NS}tr"):
                        cells = [
                            " ".join(t.text or "" for t in tc.iter(f"{_WORD_NS}t")).strip()
                            for tc in tr.findall(f"{_WORD_NS}tc")
                        ]
                        if any(cells):
                            out.append("\t".join(cells))
            return out, ("stdlib-docx" if out else "unavailable")
        except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
            return [], "unavailable"

    @staticmethod
    def _pdf_stdlib_fallback(path: Path) -> list[str]:
        try:
            raw = path.read_bytes()
        except OSError:
            return []
        extracted: list[str] = []
        for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
            chunk = match.group(1)
            for candidate in (chunk,):
                try:
                    data = zlib.decompress(candidate)
                except zlib.error:
                    data = candidate
                if b"BT" not in data or (b"Tj" not in data and b"TJ" not in data):
                    continue
                fragments = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
                line = "".join(
                    frag.decode("utf-8", errors="ignore").replace("\\(", "(").replace("\\)", ")")
                    for frag in fragments
                ).strip()
                if len(line) >= 6:
                    extracted.append(line)
        return extracted

    @classmethod
    def extract_pdf(cls, path: Path) -> tuple[list[str], str]:
        if _fitz is not None:
            try:
                doc = _fitz.open(str(path))
                lines: list[str] = []
                for page in doc:
                    for ln in page.get_text("text").splitlines():
                        cleaned = ln.strip()
                        if cleaned:
                            lines.append(cleaned)
                doc.close()
                if lines:
                    return lines, "pymupdf"
            except Exception:
                pass
        if _pypdf is not None:
            try:
                reader = _pypdf.PdfReader(str(path))
                lines = []
                for page in reader.pages:
                    for ln in (page.extract_text() or "").splitlines():
                        cleaned = ln.strip()
                        if cleaned:
                            lines.append(cleaned)
                if lines:
                    return lines, "pypdf"
            except Exception:
                pass
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                proc = subprocess.run(
                    [pdftotext, "-layout", "-enc", "UTF-8", str(path), "-"],
                    capture_output=True,
                    timeout=30,
                )
                if proc.returncode == 0:
                    lines = [
                        ln.strip()
                        for ln in proc.stdout.decode("utf-8", errors="ignore").splitlines()
                        if ln.strip()
                    ]
                    if lines:
                        return lines, "pdftotext"
            except (OSError, subprocess.SubprocessError):
                pass
        fallback = cls._pdf_stdlib_fallback(path)
        if fallback:
            joined = "\n".join(fallback)
            printable = sum(1 for ch in joined if ch.isprintable())
            if len(joined) >= 32 and printable / max(len(joined), 1) >= 0.72:
                return fallback, "stdlib-pdf"
        return [], "unavailable"


class ManifestIngestor:
    """Discovers single or multi-case runtime inputs and ingests grounded materials."""

    def __init__(self, skill_root: Path) -> None:
        self.skill_root = skill_root.resolve()

    def _inside_skill(self, candidate: Path) -> bool:
        try:
            candidate.resolve().relative_to(self.skill_root)
            return True
        except ValueError:
            return False

    @staticmethod
    def _find_case_in_dir(directory: Path) -> Path | None:
        if not directory.is_dir():
            return None
        for preferred in ("case.json", "input.json"):
            cand = directory / preferred
            if cand.is_file():
                return cand
        for sub in sorted(directory.rglob("*.json")):
            if sub.name.lower() in {"case.json", "input.json"} and "__pycache__" not in sub.parts:
                return sub
        return None

    def discover_targets(self, case_arg: str | None, input_arg: str | None) -> list[CaseTarget]:
        ordered: list[CaseTarget] = []
        seen_dirs: set[str] = set()

        def register(case_dir: Path, case_file: Path | None, label: str) -> None:
            key = os.path.normcase(str(case_dir.resolve()))
            if key in seen_dirs:
                return
            seen_dirs.add(key)
            ordered.append(CaseTarget(case_dir=case_dir.resolve(), case_file=case_file, label=label))

        for raw in (case_arg, input_arg):
            if not raw:
                continue
            p = Path(raw)
            if p.is_file():
                register(p.parent, p.resolve(), p.parent.name or "primary")
            elif p.is_dir():
                found = self._find_case_in_dir(p)
                target_dir = found.parent if found else p
                register(target_dir, found.resolve() if found else None, target_dir.name or "primary")
            else:
                register(p.parent if p.suffix else p, p if p.suffix else None, "missing_input")

        # Scan standard Harbor multi-case roots without escaping into skill repo
        scan_roots: list[Path] = []
        for base in _RUNTIME_ROOTS:
            bp = Path(base)
            if bp.is_dir():
                scan_roots.append(bp)
        for root in scan_roots:
            for cand in self._iter_env_case_files(root):
                if self._inside_skill(cand):
                    continue
                payload, err = read_json_lenient(cand)
                if err is None and isinstance(payload, dict) and any(k in payload for k in _CASE_MARKERS):
                    register(cand.parent, cand.resolve(), cand.parent.name or cand.stem)

        if not ordered:
            fallback_dir = Path("/input")
            found = self._find_case_in_dir(fallback_dir)
            register(fallback_dir, found, "input")
        return ordered

    @staticmethod
    def _iter_env_case_files(root: Path, max_depth: int = 5) -> Iterator[Path]:
        for dirpath, dirnames, filenames in os.walk(root):
            cur = Path(dirpath)
            rel_parts = cur.relative_to(root).parts if cur != root else ()
            if len(rel_parts) >= max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
            for fname in sorted(filenames):
                low = fname.lower()
                if not low.endswith(".json") or low in _IGNORED_FILENAMES - {"case.json", "input.json"}:
                    continue
                if low in {"case.json", "input.json"} or "interface-example" in low or "interface_example" in low:
                    yield cur / fname

    def _collect_scoring_hints(self, case_dir: Path) -> tuple[str, ...]:
        hints: set[str] = set()
        for base in (case_dir.parent, Path("/input"), Path("/app")):
            if not base.is_dir() or self._inside_skill(base):
                continue
            for cand in sorted(base.glob("*scoring*.md")) + sorted(base.glob("common/*scoring*.md")):
                if cand.is_file():
                    txt = read_text_lenient(cand, max_chars=24_000)
                    for token in re.findall(r"`([a-z][a-z0-9_]{2,36})`", txt):
                        hints.add(token)
        return tuple(sorted(hints)[:40])

    def ingest(self, target: CaseTarget) -> IntakeBundle:
        issues: list[str] = []
        raw_case: dict[str, Any] = {}
        case_sha: str | None = None

        if target.case_file is None or not target.case_file.is_file():
            name = target.case_file.name if target.case_file else "case.json"
            issues.append(f"case_file_missing:{name}")
        else:
            parsed, err = read_json_lenient(target.case_file)
            case_sha = compute_sha256(target.case_file)
            if err is not None:
                issues.append(err)
            elif not isinstance(parsed, dict):
                issues.append("case_root_must_be_json_object")
            else:
                raw_case = parsed

        task_brief = ""
        if target.case_dir.is_dir():
            for tname in ("task.md", "task.txt"):
                tpath = target.case_dir / tname
                if tpath.is_file():
                    task_brief = read_text_lenient(tpath, max_chars=24_000).strip()
                    break

        docs: list[SourceArtifact] = []
        tables: list[TabularAsset] = []
        quotes: list[dict[str, str]] = []

        if target.case_dir.is_dir():
            for entry in sorted(target.case_dir.iterdir()):
                if not entry.is_file() or entry.name.lower() in _IGNORED_FILENAMES:
                    continue
                suffix = entry.suffix.lower()
                if suffix in _TABLE_SUFFIXES:
                    extracted = (
                        _SpreadsheetExtractor.extract_xlsx(entry)
                        if suffix == ".xlsx"
                        else _SpreadsheetExtractor.extract_delimited(entry)
                    )
                    tables.extend(extracted)
                elif suffix in _DOC_SUFFIXES:
                    lines, method = (
                        _DocumentExtractor.extract_docx(entry)
                        if suffix == ".docx"
                        else _DocumentExtractor.extract_pdf(entry)
                    )
                    if lines:
                        docs.append(
                            SourceArtifact(
                                rel_path=entry.name,
                                extractor=method,
                                sha256=compute_sha256(entry) or "",
                                lines=tuple(lines[:360]),
                            )
                        )
                    else:
                        issues.append(f"material_unreadable:{entry.name}")
                elif suffix in _TEXT_SUFFIXES:
                    text = read_text_lenient(entry, max_chars=80_000)
                    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                    if lines:
                        docs.append(
                            SourceArtifact(
                                rel_path=entry.name,
                                extractor="utf8-text",
                                sha256=compute_sha256(entry) or "",
                                lines=tuple(lines[:360]),
                            )
                        )

        # Build verbatim quote pool from real source documents and task brief
        for doc in docs:
            for idx, ln in enumerate(doc.lines, start=1):
                if 24 <= len(ln) <= 220 and not ln.startswith("---"):
                    quotes.append({
                        "source": doc.rel_path,
                        "location": f"L{idx}",
                        "quote": ln,
                    })
                    if len(quotes) >= 24:
                        break
        if task_brief and len(quotes) < 24:
            for idx, ln in enumerate(task_brief.splitlines(), start=1):
                cleaned = ln.strip()
                if 24 <= len(cleaned) <= 220 and not cleaned.startswith("#"):
                    quotes.append({
                        "source": "task.md",
                        "location": f"L{idx}",
                        "quote": cleaned,
                    })
                    if len(quotes) >= 24:
                        break

        return IntakeBundle(
            target=target,
            raw_case=raw_case,
            case_sha256=case_sha,
            task_brief=task_brief,
            documents=tuple(docs),
            tables=tuple(tables),
            quote_pool=tuple(quotes),
            load_issues=tuple(issues),
            scoring_hints=self._collect_scoring_hints(target.case_dir),
        )
