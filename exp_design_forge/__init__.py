"""Clean-room experimental protocol synthesis, constraint auditing, and contract binding package."""
from __future__ import annotations

FORGE_VERSION = "1.0.0"
MAX_RESULT_BYTES = 22528

DECLARED_STATUSES: tuple[str, ...] = (
    "success",
    "partial",
    "insufficient_input",
    "failed",
)

__all__ = [
    "DECLARED_STATUSES",
    "FORGE_VERSION",
    "MAX_RESULT_BYTES",
]
