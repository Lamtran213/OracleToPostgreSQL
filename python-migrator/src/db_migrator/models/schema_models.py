"""Mô hình metadata bảng/cột động đọc trực tiếp từ database nguồn."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CanonicalType(str, Enum):
    SMALLINT = "SMALLINT"
    INTEGER = "INTEGER"
    BIGINT = "BIGINT"
    DECIMAL = "DECIMAL"
    FLOAT = "FLOAT"
    DOUBLE = "DOUBLE"
    BOOLEAN = "BOOLEAN"
    VARCHAR = "VARCHAR"
    CHAR = "CHAR"
    TEXT = "TEXT"
    DATE = "DATE"
    TIMESTAMP = "TIMESTAMP"
    TIMESTAMPTZ = "TIMESTAMPTZ"
    BINARY = "BINARY"
    JSON = "JSON"
    UUID = "UUID"


@dataclass(frozen=True)
class ColumnMeta:
    name: str
    source_type: str
    canonical_type: CanonicalType
    length: int | None = None
    precision: int | None = None
    scale: int | None = None
    nullable: bool = True
    is_primary_key: bool = False
    target_type_override: str | None = None


@dataclass(frozen=True)
class TableMeta:
    name: str
    columns: tuple[ColumnMeta, ...]
    schema: str | None = None
    primary_keys: tuple[str, ...] = ()

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(col.name for col in self.columns)
