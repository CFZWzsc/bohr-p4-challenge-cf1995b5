"""Source-grounded ingestion for experimental protocol cases and scientific materials."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    import fitz  # type: ignore[import-not-found]
except ImportError:
    fitz = None

try:
    import pypdf  # type: ignore[import-not-found]
except ImportError:
    pypdf = None

try:
    import openpyxl  # type: ignore[import-not-found]
except ImportError:
    openpyxl = None

try:
    import docx  # type: ignore[import-not-found]
except ImportError:
    docx = None

try:
    import yaml  # type: ignore[import-not-found]
except ImportError:
    yaml = None


def _load_optional_pandas() -> Any:
    try:
        import pandas  # type: ignore[import-not-found]
    except ImportError:
        pandas = None
    return pandas


TEXT_SUFFIXES = frozenset({".md", ".txt", ".rst", ".tex"})
TABLE_SUFFIXES = frozenset({".csv", ".tsv"})
YAML_SUFFIXES = frozenset({".yaml", ".yml"})
OFFICE_SUFFIXES = frozenset({".xlsx", ".docx"})

CONTRACT_META_KEYS = frozenset(
    {"required_fields", "required_keys", "required", "properties", "schema", "format", "version", "description", "type"}
)

OBJECTIVE_FIELD_ORDER = (
    "objective",
    "research_goal",
    "goal",
    "research_question",
    "problem_statement",
    "question",
    "task_instruction",
    "prompt",
    "scenario",
    "title",
)

DOMAIN_CONTAINER_KEYS = (
    "finite_domains",
    "finite_parameter_domains",
    "parameter_domains",
    "parameter_specs",
    "parameters",
    "parameter_ranges",
    "design_space",
    "allowed_parameters",
)

PLAN_CONTAINER_KEYS = (
    "candidate_plans",
    "plan_versions",
    "plans",
    "versions",
    "revisions",
    "candidates",
)

RESOURCE_CONTAINER_KEYS = (
    "resources",
    "resource_contract",
    "pricing_contract",
    "booking_contract",
    "materials",
    "equipment",
    "consumables",
    "reagents",
    "inventory",
    "catalog",
)

VARIABLE_CONTAINER_KEYS = (
    "variables",
    "experimental_variables",
    "factors",
    "endpoints",
    "measurements",
)


SUBSTANTIVE_RULE_RE = re.compile(
    r"(ceiling|limit|exceed|must\s+not|require|calibrat|control|blank|benchmark|positive|negative|exclusion|safety|hazard|budget|booking|rate|unpriced|prospective|not_reported|>=|<=|\d+(?:\.\d+)?\s*(?:m|mg|ml|h|hr|degc|°c|mw|mv|v|ohm|usd|cny|wt%|vol%)|上限|下限|对照|校准|安全|互斥|预算|机时|未定价|前瞻)",
    re.IGNORECASE,
)


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", name.lower())


def truncate_word_safe(text: str, max_chars: int = 260) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= max_chars:
        return clean
    cut = clean[: max_chars - 3]
    boundary = max(
        cut.rfind(" "),
        cut.rfind(";"),
        cut.rfind(","),
        cut.rfind("。"),
        cut.rfind("；"),
        cut.rfind("，"),
    )
    if boundary >= int(max_chars * 0.60):
        cut = cut[:boundary].rstrip(" ,;:-")
    return cut + "..."


@dataclass(frozen=True)
class SourceSnippet:
    source_file: str
    locator: str
    text: str


@dataclass(frozen=True)
class SourceDocument:
    rel_path: str
    kind: str
    sha256: str
    size_bytes: int
    parser: str
    text_preview: str
    snippets: tuple[SourceSnippet, ...] = ()
    tables: tuple[dict[str, Any], ...] = ()
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "rel_path": self.rel_path,
            "kind": self.kind,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "parser": self.parser,
            "snippet_count": len(self.snippets),
            "table_count": len(self.tables),
            "warnings": list(self.warnings),
            "snippets": [
                {"source_file": s.source_file, "locator": s.locator, "text": s.text}
                for s in self.snippets[:8]
            ],
        }


@dataclass(frozen=True)
class ParameterDomainSpec:
    name: str
    unit: str | None
    min_value: Any
    max_value: Any
    step: Any
    allowed_values: tuple[Any, ...]
    default_value: Any
    equipment_ceiling: Any
    source: str
    locator: str
    ceilings: tuple[tuple[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "unit": self.unit,
            "min": self.min_value,
            "max": self.max_value,
            "step": self.step,
            "allowed_values": list(self.allowed_values) if self.allowed_values else None,
            "default": self.default_value,
            "equipment_ceiling": self.equipment_ceiling,
            "source": self.source,
            "locator": self.locator,
        }
        if self.ceilings:
            out["ceilings"] = {k: v for k, v in self.ceilings}
        return out


@dataclass(frozen=True)
class ResourceLineSpec:
    item_id: str
    name: str
    category: str
    unit: str
    quantity: Any
    unit_price: Any
    hours: Any
    setup_hours: Any
    teardown_hours: Any
    max_booking_hours: Any
    available_stock: Any
    substitutable: bool | None
    equipment_model: str | None
    spec_range: str | None
    source: str
    locator: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "name": self.name,
            "category": self.category,
            "unit": self.unit,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "hours": self.hours,
            "setup_hours": self.setup_hours,
            "teardown_hours": self.teardown_hours,
            "max_booking_hours": self.max_booking_hours,
            "available_stock": self.available_stock,
            "substitutable": self.substitutable,
            "equipment_model": self.equipment_model,
            "spec_range": self.spec_range,
            "source": self.source,
            "locator": self.locator,
        }


@dataclass(frozen=True)
class CandidateVersionSpec:
    version_id: str
    order_index: int
    label: str
    parameters: dict[str, Any]
    replicates: Any
    runs: Any
    duration_h: Any
    booking_hours: Any
    parallel_channels: Any
    steps: tuple[dict[str, Any], ...]
    resource_overrides: tuple[dict[str, Any], ...]
    notes: str
    locator: str
    sample_count: Any = None
    controls_specified: tuple[str, ...] = ()
    safety_prerequisites: tuple[str, ...] = ()
    equipment_status: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "order_index": self.order_index,
            "label": self.label,
            "parameters": dict(self.parameters),
            "replicates": self.replicates,
            "runs": self.runs,
            "sample_count": self.sample_count,
            "duration_h": self.duration_h,
            "booking_hours": self.booking_hours,
            "parallel_channels": self.parallel_channels,
            "controls_specified": list(self.controls_specified),
            "safety_prerequisites": list(self.safety_prerequisites),
            "equipment_status": dict(self.equipment_status),
            "steps": list(self.steps),
            "resource_overrides": list(self.resource_overrides),
            "notes": self.notes,
            "locator": self.locator,
        }


@dataclass
class IngestedCaseBundle:
    input_state: str  # ok | missing_input | empty_input | corrupted_input
    case_id: str
    case_path: str | None
    case_sha256: str | None
    raw_case: dict[str, Any]
    task_text: str
    objective: str
    objective_locator: str
    output_contract_keys: tuple[str, ...]
    output_contract_raw: Any
    parameter_domains: tuple[ParameterDomainSpec, ...]
    variables: tuple[dict[str, Any], ...]
    controls_declared: tuple[dict[str, Any], ...]
    hypotheses_declared: tuple[dict[str, Any], ...]
    candidate_versions: tuple[CandidateVersionSpec, ...]
    resources: tuple[ResourceLineSpec, ...]
    constraints: dict[str, Any]
    documents: tuple[SourceDocument, ...]
    ingestion_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_state": self.input_state,
            "case_id": self.case_id,
            "case_path": self.case_path,
            "case_sha256": self.case_sha256,
            "objective": self.objective,
            "objective_locator": self.objective_locator,
            "output_contract_keys": list(self.output_contract_keys),
            "parameter_domains": [p.to_dict() for p in self.parameter_domains],
            "variables": list(self.variables),
            "controls_declared": list(self.controls_declared),
            "hypotheses_declared": list(self.hypotheses_declared),
            "candidate_versions": [c.to_dict() for c in self.candidate_versions],
            "resources": [r.to_dict() for r in self.resources],
            "constraints": dict(self.constraints),
            "documents": [d.to_dict() for d in self.documents],
            "ingestion_warnings": list(self.ingestion_warnings),
        }


class ProtocolSourceIngestor:
    """Reads case JSON, task markdown, and heterogeneous scientific source files."""

    def __init__(self) -> None:
        self._dispatch: dict[str, Callable[[Path, str], SourceDocument]] = {
            ".md": self._read_text_document,
            ".txt": self._read_text_document,
            ".rst": self._read_text_document,
            ".tex": self._read_text_document,
            ".csv": self._read_table_document,
            ".tsv": self._read_table_document,
            ".json": self._read_json_document,
            ".yaml": self._read_yaml_document,
            ".yml": self._read_yaml_document,
            ".pdf": self._read_pdf_document,
            ".xlsx": self._read_xlsx_document,
            ".docx": self._read_docx_document,
        }

    def ingest(self, input_path: Path) -> IngestedCaseBundle:
        if not input_path.exists():
            return self._empty_bundle("missing_input", f"Input path does not exist: {input_path.name}")

        if input_path.is_file():
            case_file = input_path
            root_dir = input_path.parent
        else:
            root_dir = input_path
            case_file = self._locate_case_json(root_dir)

        raw_case: dict[str, Any] = {}
        case_sha: str | None = None
        warnings: list[str] = []

        if case_file is not None and case_file.is_file():
            raw_bytes = case_file.read_bytes()
            case_sha = hashlib.sha256(raw_bytes).hexdigest()
            parsed = self._decode_json_bytes(raw_bytes)
            if parsed is None:
                warnings.append(f"Invalid JSON syntax in {case_file.name}")
                return self._empty_bundle(
                    "corrupted_input",
                    f"Malformed JSON in {case_file.name}",
                    case_path=case_file.name,
                    case_sha=case_sha,
                    warnings=warnings,
                )
            raw_case = parsed
        else:
            warnings.append("No case.json or input.json found under input directory.")

        docs = self._scan_supporting_documents(root_dir, exclude_path=case_file)
        task_text = self._extract_task_text(root_dir, docs)

        if not raw_case and not task_text and not docs:
            return self._empty_bundle(
                "empty_input",
                "Input directory or case JSON is empty with no objective or supporting materials.",
                case_path=case_file.name if case_file else None,
                case_sha=case_sha,
                warnings=warnings,
            )

        if case_file is not None and raw_case == {} and not task_text and not docs:
            return self._empty_bundle(
                "empty_input",
                "case.json contains an empty object '{}' and no supporting sources.",
                case_path=case_file.name,
                case_sha=case_sha,
                warnings=warnings,
            )

        case_id = self._resolve_case_id(raw_case, case_file, root_dir)
        contract_keys, contract_raw = self._extract_output_contract(raw_case)
        objective, obj_loc = self._extract_objective(raw_case, task_text)
        domains = self._extract_parameter_domains(raw_case)
        variables = self._extract_variables(raw_case, domains)
        controls = self._extract_declared_list(raw_case, ("controls", "control_groups", "control_chain"))
        hypotheses = self._extract_declared_list(raw_case, ("hypotheses", "scientific_hypotheses"))
        versions = self._extract_candidate_versions(raw_case)
        resources = self._extract_resources(raw_case, docs)
        constraints = self._extract_constraints(raw_case, docs)

        if not objective and not domains and not versions and not resources and not docs:
            return self._empty_bundle(
                "empty_input",
                "Case JSON lacks objective, domains, versions, resources, and source materials.",
                case_id=case_id,
                case_path=case_file.name if case_file else None,
                case_sha=case_sha,
                contract_keys=contract_keys,
                contract_raw=contract_raw,
                warnings=warnings,
            )

        return IngestedCaseBundle(
            input_state="ok",
            case_id=case_id,
            case_path=case_file.name if case_file else None,
            case_sha256=case_sha,
            raw_case=raw_case,
            task_text=task_text,
            objective=objective,
            objective_locator=obj_loc,
            output_contract_keys=contract_keys,
            output_contract_raw=contract_raw,
            parameter_domains=domains,
            variables=variables,
            controls_declared=controls,
            hypotheses_declared=hypotheses,
            candidate_versions=versions,
            resources=resources,
            constraints=constraints,
            documents=tuple(docs),
            ingestion_warnings=warnings,
        )

    def _empty_bundle(
        self,
        state: str,
        reason: str,
        *,
        case_id: str = "unknown-case",
        case_path: str | None = None,
        case_sha: str | None = None,
        contract_keys: tuple[str, ...] = (),
        contract_raw: Any = None,
        warnings: list[str] | None = None,
    ) -> IngestedCaseBundle:
        w = list(warnings or [])
        if reason not in w:
            w.append(reason)
        return IngestedCaseBundle(
            input_state=state,
            case_id=case_id,
            case_path=case_path,
            case_sha256=case_sha,
            raw_case={},
            task_text="",
            objective="",
            objective_locator="not_reported",
            output_contract_keys=contract_keys,
            output_contract_raw=contract_raw,
            parameter_domains=(),
            variables=(),
            controls_declared=(),
            hypotheses_declared=(),
            candidate_versions=(),
            resources=(),
            constraints={},
            documents=(),
            ingestion_warnings=w,
        )

    @staticmethod
    def _locate_case_json(root_dir: Path) -> Path | None:
        for candidate in ("case.json", "input.json", "problem.json"):
            target = root_dir / candidate
            if target.is_file():
                return target
        json_files = sorted(root_dir.glob("*.json"))
        return json_files[0] if json_files else None

    @staticmethod
    def _decode_json_bytes(raw_bytes: bytes) -> dict[str, Any] | None:
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                obj = json.loads(raw_bytes.decode(encoding))
                return obj if isinstance(obj, dict) else None
            except (UnicodeDecodeError, ValueError):
                continue
        return None

    def _scan_supporting_documents(
        self, root_dir: Path, exclude_path: Path | None
    ) -> list[SourceDocument]:
        docs: list[SourceDocument] = []
        if not root_dir.is_dir():
            return docs
        resolved_excl = exclude_path.resolve() if exclude_path is not None else None
        for file_path in sorted(root_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if "__pycache__" in file_path.parts or file_path.name.startswith("."):
                continue
            if resolved_excl is not None and file_path.resolve() == resolved_excl:
                continue
            suffix = file_path.suffix.lower()
            reader = self._dispatch.get(suffix)
            if reader is None:
                continue
            rel = file_path.relative_to(root_dir).as_posix()
            docs.append(reader(file_path, rel))
        return docs

    @staticmethod
    def _sha256_path(path: Path) -> tuple[str, int]:
        raw = path.read_bytes()
        return hashlib.sha256(raw).hexdigest(), len(raw)

    @staticmethod
    def _read_decoded_text(path: Path) -> str:
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def _read_text_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        text = self._read_decoded_text(path)
        snippets = self._slice_line_snippets(rel, text)
        return SourceDocument(
            rel_path=rel,
            kind="text",
            sha256=digest,
            size_bytes=size,
            parser="stdlib_text",
            text_preview=text[:1800],
            snippets=snippets,
        )

    def _read_table_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        text = self._read_decoded_text(path)
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
        rows: list[dict[str, str]] = []
        headers: list[str] = []
        try:
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            headers = [h.strip() for h in (reader.fieldnames or []) if h]
            for idx, row in enumerate(reader, start=2):
                cleaned = {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None}
                cleaned["_row_locator"] = f"{rel}#row{idx}"
                rows.append(cleaned)
        except csv.Error:
            pass
        # Prioritize high-signal rows (unpriced rows, equipment/booking rows, and primary rows)
        scored_rows: list[tuple[int, int, dict[str, str]]] = []
        for idx, r in enumerate(rows):
            low_vals = " ".join(f"{k}={v}" for k, v in r.items() if k != "_row_locator").lower()
            price_empty = any(
                ("price" in k.lower() or "rate" in k.lower() or "单价" in k) and not v.strip()
                for k, v in r.items()
                if k != "_row_locator"
            )
            score = 0
            if price_empty or "unpriced" in low_vals:
                score += 6
            if any(tok in low_vals for tok in ("equipment", "booking", "potentiostat", "reactor", "max_booking", "hours")):
                score += 3
            if idx < 3:
                score += 1
            scored_rows.append((-score, idx, r))
        scored_rows.sort(key=lambda t: (t[0], t[1]))
        snippets = tuple(
            SourceSnippet(
                source_file=rel,
                locator=r.get("_row_locator", f"{rel}#row{idx + 2}"),
                text=truncate_word_safe(
                    "; ".join(f"{k}={v}" for k, v in r.items() if k != "_row_locator" and v), 260
                ),
            )
            for _, idx, r in scored_rows[:12]
        )
        return SourceDocument(
            rel_path=rel,
            kind="table",
            sha256=digest,
            size_bytes=size,
            parser="stdlib_csv",
            text_preview=text[:1500],
            snippets=snippets,
            tables=({"name": rel, "headers": headers, "rows": rows},),
        )

    def _read_json_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        text = self._read_decoded_text(path)
        warnings: list[str] = []
        snippets: list[SourceSnippet] = []
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                for key, val in list(obj.items())[:10]:
                    val_str = json.dumps(val, ensure_ascii=False)[:180]
                    snippets.append(SourceSnippet(rel, f"{rel}#{key}", f"{key}: {val_str}"))
            elif isinstance(obj, list):
                for idx, item in enumerate(obj[:8]):
                    val_str = json.dumps(item, ensure_ascii=False)[:180]
                    snippets.append(SourceSnippet(rel, f"{rel}[{idx}]", val_str))
        except ValueError as exc:
            warnings.append(f"JSON decode warning: {exc}")
        return SourceDocument(
            rel_path=rel,
            kind="json",
            sha256=digest,
            size_bytes=size,
            parser="stdlib_json",
            text_preview=text[:1500],
            snippets=tuple(snippets),
            warnings=tuple(warnings),
        )

    def _read_yaml_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        text = self._read_decoded_text(path)
        parser = "pyyaml" if yaml is not None else "stdlib_yaml_fallback"
        warnings: list[str] = []
        if yaml is not None:
            try:
                yaml.safe_load(text)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"YAML parse note: {exc}")
        snippets = self._slice_line_snippets(rel, text)
        return SourceDocument(
            rel_path=rel,
            kind="yaml",
            sha256=digest,
            size_bytes=size,
            parser=parser,
            text_preview=text[:1500],
            snippets=snippets,
            warnings=tuple(warnings),
        )

    def _read_pdf_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        pages: list[tuple[int, str]] = []
        parser = "stdlib_pdf_stream_fallback"
        warnings: list[str] = []

        if fitz is not None:
            try:
                doc = fitz.open(str(path))
                for idx in range(len(doc)):
                    pages.append((idx + 1, doc[idx].get_text("text")))
                doc.close()
                parser = "pymupdf"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"pymupdf fallback triggered: {exc}")

        if not pages and pypdf is not None:
            try:
                reader = pypdf.PdfReader(str(path))
                for idx, page in enumerate(reader.pages, start=1):
                    pages.append((idx, page.extract_text() or ""))
                parser = "pypdf"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"pypdf fallback triggered: {exc}")

        if not pages and shutil.which("pdftotext"):
            try:
                proc = subprocess.run(
                    ["pdftotext", str(path), "-"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    for idx, chunk in enumerate(proc.stdout.split("\f"), start=1):
                        if chunk.strip():
                            pages.append((idx, chunk))
                    parser = "pdftotext"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"pdftotext fallback triggered: {exc}")

        if not pages:
            extracted = self._stdlib_pdf_fallback(path.read_bytes())
            if extracted:
                pages.append((1, extracted))
            else:
                warnings.append("PDF text layer empty or requires OCR/external reader.")

        snippets = tuple(
            SourceSnippet(rel, f"{rel}#p{pno}", truncate_word_safe(txt, 260))
            for pno, txt in pages[:12]
            if txt.strip()
        )
        preview = "\n".join(txt for _, txt in pages)[:2000]
        return SourceDocument(
            rel_path=rel,
            kind="pdf",
            sha256=digest,
            size_bytes=size,
            parser=parser,
            text_preview=preview,
            snippets=snippets,
            warnings=tuple(warnings),
        )

    @staticmethod
    def _stdlib_pdf_fallback(raw: bytes) -> str:
        chunks: list[str] = []
        for match in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", raw, flags=re.S):
            blob = match.group(1)
            try:
                data = zlib.decompress(blob)
            except zlib.error:
                data = blob
            for lit in re.findall(rb"\(([^()]{3,200})\)", data):
                decoded = lit.decode("latin-1", errors="ignore").strip()
                if any(ch.isalnum() for ch in decoded):
                    chunks.append(decoded)
        return " ".join(chunks)[:4000]

    def _read_xlsx_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        tables: list[dict[str, Any]] = []
        snippets: list[SourceSnippet] = []
        warnings: list[str] = []
        parser = "stdlib_xlsx_zip"

        if openpyxl is not None:
            try:
                wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
                for sheet_name in wb.sheetnames:
                    ws = wb[sheet_name]
                    raw_rows = [list(r) for r in ws.iter_rows(values_only=True)]
                    if not raw_rows:
                        continue
                    headers = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(raw_rows[0])]
                    row_dicts: list[dict[str, str]] = []
                    for r_idx, vals in enumerate(raw_rows[1:], start=2):
                        if all(v is None or str(v).strip() == "" for v in vals):
                            continue
                        row_map = {
                            headers[i]: ("" if i >= len(vals) or vals[i] is None else str(vals[i]).strip())
                            for i in range(len(headers))
                        }
                        row_map["_row_locator"] = f"{rel}#{sheet_name}!R{r_idx}"
                        row_dicts.append(row_map)
                    tables.append({"name": f"{rel}#{sheet_name}", "headers": headers, "rows": row_dicts})
                wb.close()
                parser = "openpyxl"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"openpyxl fallback triggered: {exc}")

        if not tables:
            tables, z_warn = self._stdlib_xlsx_fallback(path, rel)
            warnings.extend(z_warn)

        for tbl in tables:
            for row in tbl["rows"][:8]:
                loc = row.get("_row_locator", tbl["name"])
                summary = "; ".join(f"{k}={v}" for k, v in row.items() if k != "_row_locator" and v)
                if summary:
                    snippets.append(SourceSnippet(rel, loc, summary[:220]))

        preview = "\n".join(s.text for s in snippets[:10])
        return SourceDocument(
            rel_path=rel,
            kind="xlsx",
            sha256=digest,
            size_bytes=size,
            parser=parser,
            text_preview=preview,
            snippets=tuple(snippets[:12]),
            tables=tuple(tables),
            warnings=tuple(warnings),
        )

    @staticmethod
    def _stdlib_xlsx_fallback(path: Path, rel: str) -> tuple[list[dict[str, Any]], list[str]]:
        tables: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            with zipfile.ZipFile(path, "r") as zf:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in root.iter():
                        if si.tag.endswith("}si") or si.tag == "si":
                            parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                            shared.append("".join(parts))
                sheet_files = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
                for s_idx, s_name in enumerate(sheet_files, start=1):
                    s_root = ET.fromstring(zf.read(s_name))
                    grid: list[list[str]] = []
                    for row_el in s_root.iter():
                        if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                            continue
                        vals: list[str] = []
                        for cell in row_el:
                            c_type = cell.attrib.get("t", "")
                            v_el = next((ch for ch in cell if ch.tag.endswith("}v") or ch.tag == "v"), None)
                            if v_el is None or v_el.text is None:
                                vals.append("")
                            elif c_type == "s" and v_el.text.isdigit() and int(v_el.text) < len(shared):
                                vals.append(shared[int(v_el.text)].strip())
                            else:
                                vals.append(v_el.text.strip())
                        if any(vals):
                            grid.append(vals)
                    if not grid:
                        continue
                    headers = [h or f"col_{i}" for i, h in enumerate(grid[0])]
                    row_dicts: list[dict[str, str]] = []
                    for r_idx, row_vals in enumerate(grid[1:], start=2):
                        rmap = {headers[i]: (row_vals[i] if i < len(row_vals) else "") for i in range(len(headers))}
                        rmap["_row_locator"] = f"{rel}#Sheet{s_idx}!R{r_idx}"
                        row_dicts.append(rmap)
                    tables.append({"name": f"{rel}#Sheet{s_idx}", "headers": headers, "rows": row_dicts})
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"stdlib xlsx reader failed: {exc}")
        return tables, warnings

    def _read_docx_document(self, path: Path, rel: str) -> SourceDocument:
        digest, size = self._sha256_path(path)
        paragraphs: list[str] = []
        warnings: list[str] = []
        parser = "stdlib_docx_zip"

        if docx is not None:
            try:
                document = docx.Document(str(path))
                paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
                parser = "python_docx"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"python-docx fallback triggered: {exc}")

        if not paragraphs:
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    if "word/document.xml" in zf.namelist():
                        root = ET.fromstring(zf.read("word/document.xml"))
                        for p_el in root.iter():
                            if p_el.tag.endswith("}p") or p_el.tag == "p":
                                text = "".join(t.text or "" for t in p_el.iter() if t.tag.endswith("}t") or t.tag == "t").strip()
                                if text:
                                    paragraphs.append(text)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"stdlib docx reader failed: {exc}")

        snippets = tuple(
            SourceSnippet(rel, f"{rel}#para{i}", truncate_word_safe(para, 260))
            for i, para in enumerate(paragraphs[:12], start=1)
        )
        return SourceDocument(
            rel_path=rel,
            kind="docx",
            sha256=digest,
            size_bytes=size,
            parser=parser,
            text_preview="\n".join(paragraphs)[:1800],
            snippets=snippets,
            warnings=tuple(warnings),
        )

    @staticmethod
    def _slice_line_snippets(rel: str, text: str) -> tuple[SourceSnippet, ...]:
        substantive: list[tuple[int, int, SourceSnippet]] = []
        fallback: list[SourceSnippet] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if len(stripped) < 10:
                continue
            if re.match(r"^[-=|_:\s]+$", stripped):
                continue
            snip = SourceSnippet(rel, f"{rel}#L{idx}", truncate_word_safe(stripped, 260))
            if stripped.startswith("#"):
                fallback.append(snip)
                continue
            hits = len(SUBSTANTIVE_RULE_RE.findall(stripped))
            score = 1 + min(hits, 6) * 2
            if stripped.startswith(">") and hits == 0:
                score = 0
            substantive.append((-score, idx, snip))
        if substantive:
            substantive.sort(key=lambda t: (t[0], t[1]))
            return tuple(item[2] for item in substantive[:12])
        return tuple(fallback[:8])

    @staticmethod
    def _extract_task_text(root_dir: Path, docs: list[SourceDocument]) -> str:
        task_md = root_dir / "task.md"
        if task_md.is_file():
            return ProtocolSourceIngestor._read_decoded_text(task_md).strip()
        for doc in docs:
            if doc.rel_path.lower().endswith("task.md"):
                return doc.text_preview
        return ""

    @staticmethod
    def _resolve_case_id(raw_case: dict[str, Any], case_file: Path | None, root_dir: Path) -> str:
        for key in ("case_id", "caseId", "id", "name"):
            val = raw_case.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        if case_file is not None and case_file.stem not in {"case", "input"}:
            return case_file.stem
        return root_dir.name or "unnamed-case"

    @staticmethod
    def _extract_output_contract(raw_case: dict[str, Any]) -> tuple[tuple[str, ...], Any]:
        contract = raw_case.get("output_contract")
        if isinstance(contract, list):
            keys = tuple(str(x).strip() for x in contract if isinstance(x, str) and x.strip())
            return keys, contract
        if isinstance(contract, dict):
            top_keys = [str(k).strip() for k in contract.keys() if str(k).strip()]
            if top_keys and set(top_keys).issubset(CONTRACT_META_KEYS):
                nested: list[str] = []
                for req_k in ("required_fields", "required_keys", "required"):
                    val = contract.get(req_k)
                    if isinstance(val, list):
                        nested.extend(str(x).strip() for x in val if isinstance(x, str) and x.strip())
                props = contract.get("properties")
                if isinstance(props, dict):
                    nested.extend(str(k).strip() for k in props.keys() if str(k).strip())
                schema = contract.get("schema")
                if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
                    nested.extend(str(k).strip() for k in schema["properties"].keys() if str(k).strip())
                dedup = tuple(dict.fromkeys(nested))
                return dedup, contract
            return tuple(top_keys), contract
        return (), None

    @staticmethod
    def _extract_objective(raw_case: dict[str, Any], task_text: str) -> tuple[str, str]:
        for key in OBJECTIVE_FIELD_ORDER:
            val = raw_case.get(key)
            if isinstance(val, str) and val.strip():
                return " ".join(val.split()), f"case.json#{key}"
            if isinstance(val, dict):
                for sub in ("objective", "goal", "question", "description", "summary"):
                    sub_v = val.get(sub)
                    if isinstance(sub_v, str) and sub_v.strip():
                        return " ".join(sub_v.split()), f"case.json#{key}.{sub}"
        if task_text:
            first_para = next((ln.strip().lstrip("# ") for ln in task_text.splitlines() if len(ln.strip()) > 12), "")
            if first_para:
                return first_para[:400], "task.md#L1"
        return "", "not_reported"

    @staticmethod
    def _coerce_named_items(container: Any) -> list[dict[str, Any]]:
        if isinstance(container, list):
            return [item for item in container if isinstance(item, dict)]
        if isinstance(container, dict):
            items: list[dict[str, Any]] = []
            for key, val in container.items():
                if isinstance(val, dict):
                    merged = dict(val)
                    merged.setdefault("name", str(key))
                    items.append(merged)
                else:
                    items.append({"name": str(key), "value": val})
            return items
        return []

    def _extract_parameter_domains(self, raw_case: dict[str, Any]) -> tuple[ParameterDomainSpec, ...]:
        specs: list[ParameterDomainSpec] = []
        seen: set[str] = set()
        for key in DOMAIN_CONTAINER_KEYS:
            raw_container = raw_case.get(key)
            if not raw_container:
                continue
            for idx, entry in enumerate(self._coerce_named_items(raw_container)):
                name = str(entry.get("name") or entry.get("parameter") or entry.get("key") or "").strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                allowed = entry.get("allowed_values") or entry.get("values") or entry.get("levels") or entry.get("enum")
                allowed_tuple = tuple(allowed) if isinstance(allowed, list) else ()
                min_v = self._first_present(entry, ("min", "min_val", "minimum", "lower", "range_min"))
                max_v = self._first_present(entry, ("max", "max_val", "maximum", "upper", "range_max"))
                step_v = self._first_present(entry, ("step", "step_size", "granularity", "increment"))
                ceil_pairs: list[tuple[str, Any]] = []
                for c_key in ("equipment_ceiling", "instrument_max", "hardware_ceiling", "material_ceiling", "safety_ceiling"):
                    if entry.get(c_key) is not None:
                        ceil_pairs.append((c_key, entry[c_key]))
                primary_ceil = ceil_pairs[0][1] if ceil_pairs else None
                source_txt = str(
                    entry.get("source") or entry.get("basis") or entry.get("constraint_basis") or "case.json"
                ).strip()
                specs.append(
                    ParameterDomainSpec(
                        name=name,
                        unit=str(entry.get("unit") or entry.get("units")).strip() if entry.get("unit") or entry.get("units") else None,
                        min_value=min_v,
                        max_value=max_v,
                        step=step_v,
                        allowed_values=allowed_tuple,
                        default_value=self._first_present(entry, ("default", "nominal", "default_value")),
                        equipment_ceiling=primary_ceil,
                        source=source_txt,
                        locator=f"case.json#{key}[{idx}]",
                        ceilings=tuple(ceil_pairs),
                    )
                )
        return tuple(specs)

    @staticmethod
    def _first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
        for k in keys:
            if k in mapping and mapping[k] is not None:
                return mapping[k]
        return None

    def _extract_variables(
        self, raw_case: dict[str, Any], domains: tuple[ParameterDomainSpec, ...]
    ) -> tuple[dict[str, Any], ...]:
        domain_by_norm = {_norm_key(d.name): d for d in domains}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for key in VARIABLE_CONTAINER_KEYS:
            container = raw_case.get(key)
            if not container:
                continue
            for idx, item in enumerate(self._coerce_named_items(container)):
                name = str(item.get("name") or item.get("variable") or item.get("label") or "").strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                role_raw = str(item.get("role") or item.get("type") or "dependent").strip().lower()
                role = role_raw if role_raw in {"independent", "dependent", "controlled", "confounder"} else "dependent"
                dom_match = domain_by_norm.get(_norm_key(name))
                d_min = self._first_present(item, ("min", "min_val", "lower"))
                d_max = self._first_present(item, ("max", "max_val", "upper"))
                d_step = self._first_present(item, ("step", "step_size"))
                d_allowed = item.get("allowed_values") or item.get("values")
                if dom_match is not None:
                    if d_min is None:
                        d_min = dom_match.min_value
                    if d_max is None:
                        d_max = dom_match.max_value
                    if d_step is None:
                        d_step = dom_match.step
                    if not d_allowed and dom_match.allowed_values:
                        d_allowed = list(dom_match.allowed_values)
                dom_dict: dict[str, Any] = {}
                if d_min is not None:
                    dom_dict["min"] = d_min
                if d_max is not None:
                    dom_dict["max"] = d_max
                if d_step is not None:
                    dom_dict["step"] = d_step
                if d_allowed:
                    dom_dict["allowed_values"] = list(d_allowed) if isinstance(d_allowed, (list, tuple)) else d_allowed
                if dom_match is not None and dom_match.ceilings:
                    for c_key, c_val in dom_match.ceilings:
                        dom_dict[c_key] = c_val
                if not dom_dict:
                    dom_dict["evidence_state"] = "not_reported"
                out.append(
                    {
                        "name": name,
                        "role": role,
                        "unit": item.get("unit") or item.get("units") or (dom_match.unit if dom_match else None),
                        "operational_definition": item.get("operational_definition")
                        or item.get("definition")
                        or f"Operationalized per protocol specification ({name})",
                        "measurement": item.get("measurement") or item.get("assay") or item.get("method") or "not_reported",
                        "domain": dom_dict,
                        "locator": f"case.json#{key}[{idx}]",
                    }
                )
        if not out and domains:
            for dom in domains:
                dom_dict = {}
                if dom.min_value is not None:
                    dom_dict["min"] = dom.min_value
                if dom.max_value is not None:
                    dom_dict["max"] = dom.max_value
                if dom.step is not None:
                    dom_dict["step"] = dom.step
                if dom.allowed_values:
                    dom_dict["allowed_values"] = list(dom.allowed_values)
                for c_key, c_val in dom.ceilings:
                    dom_dict[c_key] = c_val
                out.append(
                    {
                        "name": dom.name,
                        "role": "independent",
                        "unit": dom.unit,
                        "operational_definition": f"Controlled within finite domain from {dom.locator}",
                        "measurement": "Instrument setpoint logged per experimental run",
                        "domain": dom_dict or {"evidence_state": "not_reported"},
                        "locator": dom.locator,
                    }
                )
        return tuple(out)

    @staticmethod
    def _extract_declared_list(raw_case: dict[str, Any], keys: tuple[str, ...]) -> tuple[dict[str, Any], ...]:
        items: list[dict[str, Any]] = []
        for key in keys:
            val = raw_case.get(key)
            if isinstance(val, list):
                for entry in val:
                    if isinstance(entry, dict):
                        items.append(dict(entry))
                    elif isinstance(entry, str) and entry.strip():
                        items.append({"description": entry.strip(), "locator": f"case.json#{key}"})
        return tuple(items)

    def _extract_candidate_versions(self, raw_case: dict[str, Any]) -> tuple[CandidateVersionSpec, ...]:
        specs: list[CandidateVersionSpec] = []
        for key in PLAN_CONTAINER_KEYS:
            container = raw_case.get(key)
            if not container:
                continue
            raw_list = self._coerce_named_items(container)
            for idx, entry in enumerate(raw_list):
                ver_raw = entry.get("version_id") or entry.get("version") or entry.get("id") or entry.get("name") or f"v{idx + 1}"
                ver_id = str(ver_raw).strip()
                if ver_id.isdigit():
                    ver_id = f"v{ver_id}"
                order_num = self._parse_version_order(ver_id, idx + 1)
                params_obj = entry.get("parameters") or entry.get("params") or entry.get("settings")
                if isinstance(params_obj, dict):
                    params_map = dict(params_obj)
                else:
                    reserved = {
                        "version", "version_id", "id", "name", "label", "notes", "summary",
                        "replicates", "runs", "sample_count", "duration_h", "booking_hours",
                        "parallel_channels", "steps", "resource_overrides", "resources",
                    }
                    params_map = {k: v for k, v in entry.items() if k not in reserved and not isinstance(v, (dict, list))}
                steps_raw = entry.get("steps")
                steps = tuple(s for s in steps_raw if isinstance(s, dict)) if isinstance(steps_raw, list) else ()
                res_raw = entry.get("resource_overrides") or entry.get("resources")
                res_ov = tuple(r for r in res_raw if isinstance(r, dict)) if isinstance(res_raw, list) else ()
                ctrls_raw = entry.get("controls_specified") or entry.get("controls")
                ctrls_tuple = (
                    tuple(str(c).strip() for c in ctrls_raw if isinstance(c, str) and c.strip())
                    if isinstance(ctrls_raw, list)
                    else ()
                )
                safety_raw = entry.get("safety_prerequisites") or entry.get("safety_checks")
                safety_tuple = (
                    tuple(str(s).strip() for s in safety_raw if isinstance(s, str) and s.strip())
                    if isinstance(safety_raw, list)
                    else ()
                )
                eq_stat_raw = entry.get("equipment_status")
                eq_stat = (
                    {str(k): str(v) for k, v in eq_stat_raw.items()}
                    if isinstance(eq_stat_raw, dict)
                    else {}
                )
                sample_cnt = entry.get("sample_count")
                runs_val = entry.get("runs") if entry.get("runs") is not None else sample_cnt
                specs.append(
                    CandidateVersionSpec(
                        version_id=ver_id,
                        order_index=order_num,
                        label=str(entry.get("label") or entry.get("title") or ver_id),
                        parameters=params_map,
                        replicates=entry.get("replicates") if entry.get("replicates") is not None else entry.get("biological_replicates"),
                        runs=runs_val,
                        duration_h=entry.get("duration_h") if entry.get("duration_h") is not None else entry.get("total_duration_h"),
                        booking_hours=entry.get("booking_hours") if entry.get("booking_hours") is not None else entry.get("equipment_hours"),
                        parallel_channels=entry.get("parallel_channels"),
                        steps=steps,
                        resource_overrides=res_ov,
                        notes=str(entry.get("notes") or entry.get("rationale") or "").strip(),
                        locator=f"case.json#{key}[{idx}]",
                        sample_count=sample_cnt,
                        controls_specified=ctrls_tuple,
                        safety_prerequisites=safety_tuple,
                        equipment_status=eq_stat,
                    )
                )
            if specs:
                break
        specs.sort(key=lambda item: (item.order_index, item.version_id))
        return tuple(specs)

    @staticmethod
    def _parse_version_order(ver_id: str, fallback: int) -> int:
        match = re.search(r"(\d+)", ver_id)
        return int(match.group(1)) if match else fallback

    def _extract_resources(
        self, raw_case: dict[str, Any], docs: list[SourceDocument]
    ) -> tuple[ResourceLineSpec, ...]:
        items: list[ResourceLineSpec] = []
        seen: set[str] = set()

        for key in RESOURCE_CONTAINER_KEYS:
            container = raw_case.get(key)
            if not container:
                continue
            for idx, entry in enumerate(self._coerce_named_items(container)):
                name = str(entry.get("name") or entry.get("item") or entry.get("resource") or "").strip()
                if not name:
                    continue
                dedup_key = name.lower()
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                items.append(self._build_resource_spec(entry, f"R{len(items) + 1:02d}", f"case.json#{key}[{idx}]"))

        for doc in docs:
            for tbl in doc.tables:
                if not self._looks_like_resource_table(tbl.get("headers") or []):
                    continue
                for row in tbl.get("rows") or []:
                    mapped = self._map_table_row_to_resource(row)
                    name = str(mapped.get("name") or "").strip()
                    if not name or name.lower() in seen:
                        continue
                    seen.add(name.lower())
                    items.append(
                        self._build_resource_spec(
                            mapped,
                            f"R{len(items) + 1:02d}",
                            row.get("_row_locator") or doc.rel_path,
                            default_source=doc.rel_path,
                        )
                    )
        return tuple(items)

    @staticmethod
    def _looks_like_resource_table(headers: list[str]) -> bool:
        joined = " ".join(h.lower() for h in headers)
        has_item = any(tok in joined for tok in ("name", "item", "resource", "reagent", "equipment", "material", "名称", "设备", "试剂"))
        has_metric = any(tok in joined for tok in ("price", "cost", "rate", "hour", "booking", "qty", "quantity", "单价", "机时", "数量"))
        return has_item and has_metric

    @staticmethod
    def _map_table_row_to_resource(row: dict[str, str]) -> dict[str, Any]:
        lower_map = {k.lower(): v for k, v in row.items() if k != "_row_locator"}

        def pick(*aliases: str) -> str | None:
            for alias in aliases:
                for k, v in lower_map.items():
                    if alias in k and v != "":
                        return v
            return None

        sub_raw = pick("substitut", "replaceable", "可替代")
        sub_bool: bool | None = None
        if sub_raw is not None:
            low = sub_raw.lower()
            if low in {"true", "yes", "1", "y", "是"}:
                sub_bool = True
            elif low in {"false", "no", "0", "n", "否"}:
                sub_bool = False

        return {
            "item_id": pick("item_id", "code", "sku", "id"),
            "name": pick("name", "item", "resource", "reagent", "equipment", "名称"),
            "category": pick("category", "kind", "type", "类别") or "consumable",
            "unit": pick("unit", "uom", "单位") or "unit",
            "quantity": pick("quantity", "qty", "count", "数量"),
            "unit_price": pick("unit_price", "price", "rate", "cost", "单价"),
            "hours": pick("hours", "booking_hours", "duration_h", "机时"),
            "setup_hours": pick("setup_h", "setup_hours"),
            "teardown_hours": pick("teardown_h", "teardown_hours"),
            "max_booking_hours": pick("max_booking", "slot_limit", "max_hours"),
            "available_stock": pick("stock", "available", "inventory", "库存"),
            "substitutable": sub_bool,
            "equipment_model": pick("model", "instrument", "型号"),
            "spec_range": pick("spec", "range", "量程", "规格"),
        }

    @staticmethod
    def _build_resource_spec(
        entry: dict[str, Any], fallback_id: str, locator: str, default_source: str = "case.json"
    ) -> ResourceLineSpec:
        raw_cat = str(entry.get("category") or entry.get("kind") or entry.get("type") or "consumable").strip().lower()
        cat = raw_cat if raw_cat in {"reagent", "consumable", "equipment", "booking", "service"} else "consumable"
        sub = entry.get("substitutable")
        if not isinstance(sub, bool):
            sub = None
        return ResourceLineSpec(
            item_id=str(entry.get("item_id") or entry.get("id") or fallback_id),
            name=str(entry.get("name") or entry.get("item") or "").strip(),
            category=cat,
            unit=str(entry.get("unit") or "unit").strip(),
            quantity=entry.get("quantity") if entry.get("quantity") is not None else entry.get("qty"),
            unit_price=entry.get("unit_price") if entry.get("unit_price") is not None else entry.get("rate"),
            hours=entry.get("hours") if entry.get("hours") is not None else entry.get("booking_hours"),
            setup_hours=entry.get("setup_hours"),
            teardown_hours=entry.get("teardown_hours"),
            max_booking_hours=entry.get("max_booking_hours"),
            available_stock=entry.get("available_stock"),
            substitutable=sub,
            equipment_model=str(entry.get("equipment_model") or entry.get("model")).strip() if entry.get("equipment_model") or entry.get("model") else None,
            spec_range=str(entry.get("spec_range") or entry.get("range")).strip() if entry.get("spec_range") or entry.get("range") else None,
            source=str(entry.get("source") or default_source),
            locator=locator,
        )

    @staticmethod
    def _extract_constraints(raw_case: dict[str, Any], docs: list[SourceDocument]) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        nested = raw_case.get("constraints")
        if isinstance(nested, dict):
            merged.update(nested)
        prc = raw_case.get("prospective_resource_contract")
        if isinstance(prc, dict):
            merged["prospective_resource_contract"] = dict(prc)
            for p_key in (
                "currency",
                "budget_limit",
                "schedule_limit_hours",
                "max_booking_windows",
                "samples_per_window",
                "instrument_rate_per_hour",
                "hours_per_sample",
                "reagent_gas_per_sample",
                "consumable_per_sample",
                "setup_fee",
            ):
                if p_key in prc and prc[p_key] is not None and p_key not in merged:
                    merged[p_key] = prc[p_key]
        for direct_key in (
            "budget_limit",
            "max_budget",
            "currency",
            "time_window_h",
            "schedule_limit_hours",
            "max_duration_h",
            "max_booking_hours",
            "max_booking_windows",
            "samples_per_window",
            "min_replicates",
            "max_replicates",
            "max_runs",
            "mutual_exclusions",
            "forbidden_combinations",
        ):
            if direct_key in raw_case and raw_case[direct_key] is not None and direct_key not in merged:
                merged[direct_key] = raw_case[direct_key]
        if "budget_limit" not in merged and "max_budget" in merged:
            merged["budget_limit"] = merged["max_budget"]
        if "time_window_h" not in merged:
            if "schedule_limit_hours" in merged:
                merged["time_window_h"] = merged["schedule_limit_hours"]
            elif "max_duration_h" in merged:
                merged["time_window_h"] = merged["max_duration_h"]
        merged.setdefault("currency", "CNY")
        merged["prospective_contract_notice"] = (
            "Organizer prospective planning contract; not a live lab run, confirmed vendor quote, or formal safety/ethics approval."
        )
        merged["supporting_doc_count"] = len(docs)
        return merged


def write_protocol_brief(
    bundle: IngestedCaseBundle,
    feasibility_dict: dict[str, Any],
    work_dir: Path,
) -> tuple[Path, Path]:
    """Write ingested_facts.json and compact protocol_brief.md into /app/work."""
    work_dir.mkdir(parents=True, exist_ok=True)
    facts_path = work_dir / "ingested_facts.json"
    brief_path = work_dir / "protocol_brief.md"

    facts_payload = {
        "bundle": bundle.to_dict(),
        "feasibility": feasibility_dict,
    }
    facts_path.write_text(json.dumps(facts_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines: list[str] = [
        f"# Experimental Protocol Intake Brief ({bundle.case_id})",
        "",
        f"- **Input State**: `{bundle.input_state}` | **Case SHA-256**: `{(bundle.case_sha256 or 'none')[:16]}`",
        f"- **Objective ({bundle.objective_locator})**: {bundle.objective or 'not_reported'}",
        f"- **Output Contract Keys**: `{', '.join(bundle.output_contract_keys) or 'standard_default'}`",
        f"- **Constraints**: budget_limit={bundle.constraints.get('budget_limit')} {bundle.constraints.get('currency', 'CNY')}, "
        f"time_window_h={bundle.constraints.get('time_window_h')}, min_replicates={bundle.constraints.get('min_replicates')}",
        "- **Prospective Notice**: All pricing/booking/resource contracts are organizer planning scenarios, NOT executed lab results, vendor quotes, or formal safety/ethics approvals.",
        "",
        "## Finite Parameter Domains",
    ]
    if bundle.parameter_domains:
        for dom in bundle.parameter_domains:
            bounds = []
            if dom.min_value is not None or dom.max_value is not None:
                bounds.append(f"[{dom.min_value}, {dom.max_value}]")
            if dom.step is not None:
                bounds.append(f"step={dom.step}")
            if dom.allowed_values:
                bounds.append(f"allowed={list(dom.allowed_values)}")
            lines.append(f"- `{dom.name}` ({dom.unit or 'unitless'}): {' '.join(bounds) or 'unbounded'} | source={dom.source} ({dom.locator})")
    else:
        lines.append("- None declared in case.json (`not_reported`).")

    lines.extend(["", "## Candidate Version Arithmetic & Feasibility Matrix"])
    versions = feasibility_dict.get("versions") or []
    if versions:
        lines.append("| Version | Feasible | Violations | Priced Cost | Unpriced | Duration (h) | Notes |")
        lines.append("|---|---|---|---|---|---|---|")
        for ver in versions:
            cost_str = str(ver.get("cost_ledger", {}).get("priced_total", "null"))
            unpriced_n = len(ver.get("cost_ledger", {}).get("unpriced_items") or [])
            dur_str = str(ver.get("schedule", {}).get("total_duration_h", "null"))
            lines.append(
                f"| {ver.get('version_id')} | {ver.get('feasible')} | {ver.get('violation_count')} | "
                f"{cost_str} | {unpriced_n} | {dur_str} | {(ver.get('notes') or '')[:60]} |"
            )
        lines.append("")
        lines.append(f"- **Recommended Feasible Version**: `{feasibility_dict.get('selected_version')}`")
        for ver in versions:
            if ver.get("violations"):
                lines.append(f"- **{ver.get('version_id')} Failures**:")
                for v_item in ver["violations"][:6]:
                    lines.append(f"  - [{v_item.get('rule_type')}] `{v_item.get('field')}`: {v_item.get('detail')}")
    else:
        lines.append("- No candidate plan versions declared (`no_prior_version`).")

    lines.extend(["", "## Pairwise Revision Diffs"])
    for diff in feasibility_dict.get("pairwise_diffs") or []:
        lines.append(
            f"- `{diff['from_version']} -> {diff['to_version']}`: cost_delta={diff.get('cost_delta')}, "
            f"duration_delta={diff.get('duration_delta')}, resolved={len(diff.get('resolved_violations') or [])}, "
            f"new_violations={len(diff.get('new_violations') or [])}"
        )

    lines.extend(["", "## Supporting Source Documents & Locators"])
    if bundle.documents:
        for doc in bundle.documents[:10]:
            lines.append(f"- `{doc.rel_path}` ({doc.kind}, parser={doc.parser}, {doc.size_bytes} B)")
            for snip in doc.snippets[:3]:
                lines.append(f"  - `{snip.locator}`: {snip.text[:140]}")
    else:
        lines.append("- No additional source attachments outside case.json.")

    brief_text = "\n".join(lines)[:7800] + "\n"
    brief_path.write_text(brief_text, encoding="utf-8")
    return facts_path, brief_path
