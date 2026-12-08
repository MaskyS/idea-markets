"""Atomic Parquet/JSONL/Manifest I/O helpers for S0 contracts."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import TypeVar

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_models_jsonl(models: Sequence[BaseModel], path: Path) -> str:
    """Atomically write Pydantic models as newline-delimited JSON and return SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for m in models:
            f.write(m.model_dump_json() + "\n")
    os.replace(tmp, path)
    return file_sha256(path)


def read_models_jsonl[T: BaseModel](path: Path, model_cls: type[T]) -> list[T]:
    items: list[T] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(model_cls.model_validate_json(line))
    return items


def write_models_parquet(models: Sequence[BaseModel], path: Path) -> str:
    """Atomically write Pydantic models to Parquet via JSON-safe serialization."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if not models:
        table = pa.table({"_empty": pa.array([], type=pa.bool_())})
    else:
        rows = [json.loads(m.model_dump_json()) for m in models]
        # Serialize nested dict/list fields as JSON strings for universal DuckDB/Arrow safety
        normalized: list[dict] = []
        for row in rows:
            flat = {}
            for k, v in row.items():
                if isinstance(v, (dict, list)):
                    flat[k] = json.dumps(v, sort_keys=True, ensure_ascii=False)
                else:
                    flat[k] = v
            normalized.append(flat)
        table = pa.Table.from_pylist(normalized)
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)
    return file_sha256(path)
