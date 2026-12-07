"""Identifiers and storage helpers for retryable writes."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

from pydantic import StringConstraints

from .errors import ToolInputError

OperationId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


def fingerprint(*fields) -> str:
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def require_same_operation(matches: bool) -> None:
    if not matches:
        raise ToolInputError("This operation_id already belongs to a different request.")


def write_atomically(path: Path, content: bytes) -> None:
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)
