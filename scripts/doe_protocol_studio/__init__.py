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

STUDIO_VERSION = "1.0.0"

__all__ = [
    "STUDIO_VERSION",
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
]
