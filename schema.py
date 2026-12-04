"""Khai báo cấu trúc bảng và ánh xạ kiểu dữ liệu Oracle <-> PostgreSQL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ColumnKind = Literal["int", "text", "decimal", "bool", "timestamptz"]


@dataclass(frozen=True)
class ColumnDef:
    name: str
    oracle_type: str
    postgres_type: str
    kind: ColumnKind


@dataclass(frozen=True)
class TableSchema:
    name: str
    columns: tuple[ColumnDef, ...]
    order_by: str

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(col.name for col in self.columns)

    @property
    def column_list(self) -> str:
        return ", ".join(self.column_names)

    def oracle_create_sql(self) -> str:
        col_defs = ",\n    ".join(
            f"{col.name} {col.oracle_type}" for col in self.columns
        )
        return f"CREATE TABLE {self.name} (\n    {col_defs}\n)"

    def postgres_create_sql(self) -> str:
        col_defs = ",\n    ".join(
            f"{col.name} {col.postgres_type}" for col in self.columns
        )
        return f"CREATE TABLE IF NOT EXISTS {self.name} (\n    {col_defs}\n);"

    def oracle_insert_sql(self) -> str:
        placeholders = ", ".join(f":{i}" for i in range(1, len(self.columns) + 1))
        return (
            f"INSERT INTO {self.name} ({self.column_list}) "
            f"VALUES ({placeholders})"
        )

    def oracle_select_sql(self) -> str:
        # Dùng TO_CHAR cho TIMESTAMP WITH TIME ZONE để giữ nguyên offset múi giờ gốc
        # (python-oracledb trả datetime naive cho kiểu này).
        select_exprs = [
            f"TO_CHAR({col.name}, 'YYYY-MM-DD\"T\"HH24:MI:SS.FF6TZH:TZM')"
            if col.kind == "timestamptz"
            else col.name
            for col in self.columns
        ]
        return f"SELECT {', '.join(select_exprs)} FROM {self.name} ORDER BY {self.order_by}"


EMPLOYEES_TABLE = TableSchema(
    name="employees",
    order_by="id",
    columns=(
        ColumnDef("id", "NUMBER(19) PRIMARY KEY", "BIGINT PRIMARY KEY", "int"),
        ColumnDef("full_name", "VARCHAR2(100) NOT NULL", "TEXT NOT NULL", "text"),
        ColumnDef("email", "VARCHAR2(150) UNIQUE NOT NULL", "TEXT UNIQUE NOT NULL", "text"),
        ColumnDef("department", "VARCHAR2(50) NOT NULL", "TEXT NOT NULL", "text"),
        ColumnDef("salary", "NUMBER(12, 2) NOT NULL", "NUMERIC(12, 2) NOT NULL", "decimal"),
        ColumnDef(
            "is_active",
            "NUMBER(1) DEFAULT 1 NOT NULL",
            "BOOLEAN NOT NULL DEFAULT TRUE",
            "bool",
        ),
        ColumnDef(
            "created_at",
            "TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL",
            "TIMESTAMPTZ NOT NULL DEFAULT NOW()",
            "timestamptz",
        ),
    ),
)
