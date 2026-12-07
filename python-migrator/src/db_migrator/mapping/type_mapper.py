"""Ánh xạ kiểu dữ liệu tổng quát giữa Oracle <-> Canonical <-> PostgreSQL."""

from __future__ import annotations

from db_migrator.models import (
    CanonicalType,
    ColumnMeta,
    DatabaseType,
    TableJobConfig,
    TableMeta,
)


def oracle_to_canonical(
    data_type: str,
    length: int | None,
    precision: int | None,
    scale: int | None,
) -> CanonicalType:
    """Chuyển kiểu cột Oracle sang kiểu trung gian chuẩn hóa."""
    dtype = data_type.upper().strip()

    if dtype.startswith("TIMESTAMP"):
        if "TIME ZONE" in dtype:
            return CanonicalType.TIMESTAMPTZ
        return CanonicalType.TIMESTAMP
    if dtype == "DATE":
        # Oracle DATE lưu cả giờ:phút:giây -> dùng TIMESTAMP để không mất giờ
        return CanonicalType.TIMESTAMP
    if dtype == "BOOLEAN":
        return CanonicalType.BOOLEAN
    if dtype == "NUMBER":
        if scale is not None and scale == 0 and precision is not None:
            if precision <= 4:
                return CanonicalType.SMALLINT
            if precision <= 9:
                return CanonicalType.INTEGER
            if precision <= 18:
                return CanonicalType.BIGINT
            return CanonicalType.DECIMAL
        return CanonicalType.DECIMAL
    if dtype == "BINARY_FLOAT":
        return CanonicalType.FLOAT
    if dtype in ("BINARY_DOUBLE", "FLOAT"):
        return CanonicalType.DOUBLE
    if dtype in ("VARCHAR2", "NVARCHAR2", "VARCHAR"):
        return CanonicalType.VARCHAR
    if dtype in ("CHAR", "NCHAR"):
        return CanonicalType.CHAR
    if dtype in ("CLOB", "NCLOB", "LONG"):
        return CanonicalType.TEXT
    if dtype in ("BLOB", "RAW", "LONG RAW"):
        return CanonicalType.BINARY
    if dtype == "JSON":
        return CanonicalType.JSON

    return CanonicalType.TEXT


def postgres_to_canonical(
    data_type: str,
    udt_name: str,
    length: int | None,
    precision: int | None,
    scale: int | None,
) -> CanonicalType:
    """Chuyển kiểu cột PostgreSQL sang kiểu trung gian chuẩn hóa."""
    dtype = data_type.lower().strip()
    udt = udt_name.lower().strip()

    if dtype == "smallint" or udt == "int2":
        return CanonicalType.SMALLINT
    if dtype == "integer" or udt == "int4":
        return CanonicalType.INTEGER
    if dtype == "bigint" or udt == "int8":
        return CanonicalType.BIGINT
    if dtype in ("numeric", "decimal") or udt == "numeric":
        return CanonicalType.DECIMAL
    if dtype == "real" or udt == "float4":
        return CanonicalType.FLOAT
    if dtype == "double precision" or udt == "float8":
        return CanonicalType.DOUBLE
    if dtype == "boolean" or udt == "bool":
        return CanonicalType.BOOLEAN
    if dtype == "character varying" or udt == "varchar":
        return CanonicalType.VARCHAR if length else CanonicalType.TEXT
    if dtype == "character" or udt == "bpchar":
        return CanonicalType.CHAR
    if dtype == "text":
        return CanonicalType.TEXT
    if dtype == "date":
        return CanonicalType.DATE
    if dtype == "timestamp with time zone" or udt == "timestamptz":
        return CanonicalType.TIMESTAMPTZ
    if dtype == "timestamp without time zone" or udt == "timestamp":
        return CanonicalType.TIMESTAMP
    if dtype == "bytea" or udt == "bytea":
        return CanonicalType.BINARY
    if dtype in ("json", "jsonb"):
        return CanonicalType.JSON
    if dtype == "uuid" or udt == "uuid":
        return CanonicalType.UUID

    return CanonicalType.TEXT


def _infer_canonical_from_override(override_sql: str, fallback: CanonicalType) -> CanonicalType:
    low = override_sql.strip().lower()
    if low in ("bool", "boolean"):
        return CanonicalType.BOOLEAN
    if low.startswith(("timestamptz", "timestamp with time zone")) or "with time zone" in low:
        return CanonicalType.TIMESTAMPTZ
    if low.startswith("timestamp"):
        return CanonicalType.TIMESTAMP
    if low == "date":
        return CanonicalType.DATE
    if low in ("smallint", "int2"):
        return CanonicalType.SMALLINT
    if low in ("int", "integer", "int4"):
        return CanonicalType.INTEGER
    if low in ("bigint", "int8"):
        return CanonicalType.BIGINT
    if low.startswith(("numeric", "decimal", "number")):
        return CanonicalType.DECIMAL
    if low in ("bytea", "blob"):
        return CanonicalType.BINARY
    if low in ("json", "jsonb"):
        return CanonicalType.JSON
    return fallback


def canonical_to_postgres_ddl(col: ColumnMeta) -> str:
    """Sinh định nghĩa kiểu dữ liệu PostgreSQL từ ColumnMeta."""
    if col.target_type_override:
        return col.target_type_override

    ctype = col.canonical_type
    if ctype == CanonicalType.SMALLINT:
        return "SMALLINT"
    if ctype == CanonicalType.INTEGER:
        return "INTEGER"
    if ctype == CanonicalType.BIGINT:
        return "BIGINT"
    if ctype == CanonicalType.DECIMAL:
        if col.precision is not None and col.scale is not None:
            return f"NUMERIC({col.precision}, {col.scale})"
        if col.precision is not None:
            return f"NUMERIC({col.precision})"
        return "NUMERIC"
    if ctype == CanonicalType.FLOAT:
        return "REAL"
    if ctype == CanonicalType.DOUBLE:
        return "DOUBLE PRECISION"
    if ctype == CanonicalType.BOOLEAN:
        return "BOOLEAN"
    if ctype == CanonicalType.VARCHAR:
        return f"VARCHAR({col.length})" if col.length else "TEXT"
    if ctype == CanonicalType.CHAR:
        return f"CHAR({col.length})" if col.length else "TEXT"
    if ctype == CanonicalType.TEXT:
        return "TEXT"
    if ctype == CanonicalType.DATE:
        return "DATE"
    if ctype == CanonicalType.TIMESTAMP:
        return "TIMESTAMP"
    if ctype == CanonicalType.TIMESTAMPTZ:
        return "TIMESTAMPTZ"
    if ctype == CanonicalType.BINARY:
        return "BYTEA"
    if ctype == CanonicalType.JSON:
        return "JSONB"
    if ctype == CanonicalType.UUID:
        return "UUID"
    return "TEXT"


def canonical_to_oracle_ddl(col: ColumnMeta) -> str:
    """Sinh định nghĩa kiểu dữ liệu Oracle từ ColumnMeta."""
    if col.target_type_override:
        return col.target_type_override

    ctype = col.canonical_type
    if ctype == CanonicalType.SMALLINT:
        return "NUMBER(5)"
    if ctype == CanonicalType.INTEGER:
        return "NUMBER(10)"
    if ctype == CanonicalType.BIGINT:
        return "NUMBER(19)"
    if ctype == CanonicalType.DECIMAL:
        if col.precision is not None and col.scale is not None:
            p = min(col.precision, 38)
            return f"NUMBER({p}, {col.scale})"
        if col.precision is not None:
            return f"NUMBER({min(col.precision, 38)})"
        return "NUMBER"
    if ctype == CanonicalType.FLOAT:
        return "BINARY_FLOAT"
    if ctype == CanonicalType.DOUBLE:
        return "BINARY_DOUBLE"
    if ctype == CanonicalType.BOOLEAN:
        return "NUMBER(1)"
    if ctype == CanonicalType.VARCHAR:
        if col.length and col.length <= 4000:
            return f"VARCHAR2({col.length} CHAR)"
        return "VARCHAR2(500 CHAR)" if col.is_primary_key else "CLOB"
    if ctype == CanonicalType.CHAR:
        if col.length and col.length <= 2000:
            return f"CHAR({col.length} CHAR)"
        return "CLOB"
    if ctype in (CanonicalType.TEXT, CanonicalType.JSON):
        # Oracle không cho đặt PRIMARY KEY trên CLOB
        return "VARCHAR2(500 CHAR)" if col.is_primary_key else "CLOB"
    if ctype == CanonicalType.UUID:
        return "VARCHAR2(36)"
    if ctype == CanonicalType.DATE:
        return "DATE"
    if ctype == CanonicalType.TIMESTAMP:
        return "TIMESTAMP(6)"
    if ctype == CanonicalType.TIMESTAMPTZ:
        return "TIMESTAMP(6) WITH TIME ZONE"
    if ctype == CanonicalType.BINARY:
        return "BLOB"
    return "CLOB"


def _normalize_target_identifier(name: str, target_db_type: DatabaseType) -> str:
    if target_db_type == "oracle":
        return name.upper()
    return name.lower()


def build_migration_schemas(
    source_meta: TableMeta,
    job: TableJobConfig,
    target_db_type: DatabaseType,
    default_target_schema: str | None,
) -> tuple[TableMeta, TableMeta]:
    """Lọc cột, đổi tên cột, áp dụng type_overrides và sinh cặp (source_meta, target_meta)."""
    source_cols_by_lower = {col.name.lower(): col for col in source_meta.columns}

    if job.columns:
        selected_source_cols: list[ColumnMeta] = []
        for req_col in job.columns:
            found = source_cols_by_lower.get(req_col.lower())
            if not found:
                raise ValueError(
                    f"Cột '{req_col}' không tồn tại trong bảng nguồn '{source_meta.name}'."
                )
            selected_source_cols.append(found)
    else:
        selected_source_cols = list(source_meta.columns)

    col_map_lower = {k.lower(): v for k, v in job.column_mapping.items()}
    override_lower = {k.lower(): v for k, v in job.type_overrides.items()}

    target_cols: list[ColumnMeta] = []
    target_pks: list[str] = []

    for src_col in selected_source_cols:
        src_key = src_col.name.lower()
        mapped_name = col_map_lower.get(src_key)
        target_col_name = (
            mapped_name
            if mapped_name
            else _normalize_target_identifier(src_col.name, target_db_type)
        )

        override_sql = override_lower.get(src_key) or override_lower.get(
            target_col_name.lower()
        )
        effective_canonical = (
            _infer_canonical_from_override(override_sql, src_col.canonical_type)
            if override_sql
            else src_col.canonical_type
        )

        target_col = ColumnMeta(
            name=target_col_name,
            source_type=src_col.source_type,
            canonical_type=effective_canonical,
            length=src_col.length,
            precision=src_col.precision,
            scale=src_col.scale,
            nullable=src_col.nullable,
            is_primary_key=src_col.is_primary_key,
            target_type_override=override_sql,
        )
        target_cols.append(target_col)
        if src_col.is_primary_key:
            target_pks.append(target_col_name)

    filtered_source = TableMeta(
        name=source_meta.name,
        schema=source_meta.schema,
        columns=tuple(selected_source_cols),
        primary_keys=tuple(c.name for c in selected_source_cols if c.is_primary_key),
    )

    target_schema = job.target_schema or default_target_schema
    if target_db_type == "postgres" and not target_schema:
        target_schema = "public"

    target_table_name = _normalize_target_identifier(job.target_table, target_db_type)
    target_meta = TableMeta(
        name=target_table_name,
        schema=_normalize_target_identifier(target_schema, target_db_type)
        if target_schema
        else None,
        columns=tuple(target_cols),
        primary_keys=tuple(target_pks),
    )

    return filtered_source, target_meta
