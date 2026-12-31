"""Clean-room DoE Experimental Protocol Optimization Studio."""
from __future__ import annotations

from .arrive_consort_auditor import ArriveConsortAuditor, AuditReport
from .constraint_arithmetic import (
    ConstraintArithmeticEngine,
    FeasibilityBundle,
    PairwiseRevisionDiff,
    VersionEvaluation,
)
from .contract_compiler import ContractCompiler, CompilationOutcome
from .source_ingestor import IngestedCaseBundle, ProtocolSourceIngestor
from .split_turn_bridge import (
    TERMINAL_STATUS,
    WORK_PREFIX,
    load_turn3_synthesis,
    merge_turn3_into_result_file,
    verify_numeric_and_quote_refs,
    write_split_turn_chunks,
)

STUDIO_VERSION = "2.0.0-split-turn-r0034"

__all__ = [
    "STUDIO_VERSION",
    "TERMINAL_STATUS",
    "WORK_PREFIX",
    "ArriveConsortAuditor",
    "AuditReport",
    "CompilationOutcome",
    "ConstraintArithmeticEngine",
    "ContractCompiler",
    "FeasibilityBundle",
    "IngestedCaseBundle",
    "PairwiseRevisionDiff",
    "ProtocolSourceIngestor",
    "VersionEvaluation",
    "load_turn3_synthesis",
    "merge_turn3_into_result_file",
    "verify_numeric_and_quote_refs",
    "write_split_turn_chunks",
]
