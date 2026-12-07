"""Oracle Connector (python-oracledb thin mode) hỗ trợ cả vai trò Source và Target."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Iterator

import oracledb  # pyright: ignore[reportMissingImports]

from db_migrator.connectors.base import BaseConnector
from db_migrator.mapping import canonical_to_oracle_ddl, oracle_to_canonical
from db_migrator.models import CanonicalType, ColumnMeta, DatabaseConfig, TableMeta


def _quote_ident(name: str) -> str:
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


def _qualified_table(table_name: str, schema: str | None) -> str:
    if schema:
        return f"{_quote_ident(schema)}.{_quote_ident(table_name)}"
    return _quote_ident(table_name)


class OracleConnector(BaseConnector):
    def __init__(self, config: DatabaseConfig) -> None:
        super().__init__(config)
        self._conn: oracledb.Connection | None = None

    @property
    def conn(self) -> oracledb.Connection:
        if self._conn is None:
            raise RuntimeError("OracleConnector chưa được kết nối.")
        return self._conn

    def connect(self) -> None:
        oracledb.defaults.fetch_lobs = False
        dsn = f"{self.config.host}:{self.config.port}/{self.config.database}"
        self._conn = oracledb.connect(
            user=self.config.username,
            password=self.config.password,
            dsn=dsn,
        )

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _resolve_owner_and_table(
        self, table_name: str, schema: str | None
    ) -> tuple[str | None, str]:
        owner = (schema or self.config.schema or "").strip() or None
        owner_upper = owner.upper() if owner else None

        candidates = [table_name.upper()]
        if table_name != table_name.upper():
            candidates.append(table_name)

        with self.conn.cursor() as cursor:
            for cand in candidates:
                if owner_upper:
                    cursor.execute(
                        "SELECT table_name FROM all_tables WHERE owner = :1 AND table_name = :2",
                        [owner_upper, cand],
                    )
                else:
                    cursor.execute(
                        "SELECT table_name FROM user_tables WHERE table_name = :1",
                        [cand],
                    )
                row = cursor.fetchone()
                if row:
                    return owner_upper, str(row[0])

        return owner_upper, table_name.upper()

    def table_exists(self, table_name: str, schema: str | None = None) -> bool:
        owner = (schema or self.config.schema or "").strip() or None
        owner_upper = owner.upper() if owner else None
        candidates = [table_name.upper()]
        if table_name != table_name.upper():
            candidates.append(table_name)

        with self.conn.cursor() as cursor:
            for cand in candidates:
                if owner_upper:
                    cursor.execute(
                        "SELECT 1 FROM all_tables WHERE owner = :1 AND table_name = :2",
                        [owner_upper, cand],
                    )
                else:
                    cursor.execute(
                        "SELECT 1 FROM user_tables WHERE table_name = :1",
                        [cand],
                    )
                if cursor.fetchone():
                    return True
        return False

    def introspect_table(self, table_name: str, schema: str | None = None) -> TableMeta:
        owner, resolved_table = self._resolve_owner_and_table(table_name, schema)

        with self.conn.cursor() as cursor:
            if owner:
                cursor.execute(
                    """
                    SELECT column_name, data_type, char_length, data_length,
                           data_precision, data_scale, nullable
                    FROM all_tab_columns
                    WHERE owner = :1 AND table_name = :2
                    ORDER BY column_id
                    """,
                    [owner, resolved_table],
                )
            else:
                cursor.execute(
                    """
                    SELECT column_name, data_type, char_length, data_length,
                           data_precision, data_scale, nullable
                    FROM user_tab_columns
                    WHERE table_name = :1
                    ORDER BY column_id
                    """,
                    [resolved_table],
                )
            col_rows = cursor.fetchall()

            if not col_rows:
                full = f"{owner}.{table_name}" if owner else table_name
                raise ValueError(f"Không tìm thấy bảng '{full}' trên Oracle.")

            if owner:
                cursor.execute(
                    """
                    SELECT acc.column_name
                    FROM all_constraints ac
                    JOIN all_cons_columns acc
                      ON ac.owner = acc.owner
                     AND ac.constraint_name = acc.constraint_name
                    WHERE ac.owner = :1
                      AND ac.table_name = :2
                      AND ac.constraint_type = 'P'
                    ORDER BY acc.position
                    """,
                    [owner, resolved_table],
                )
            else:
                cursor.execute(
                    """
                    SELECT ucc.column_name
                    FROM user_constraints uc
                    JOIN user_cons_columns ucc
                      ON uc.constraint_name = ucc.constraint_name
                    WHERE uc.table_name = :1
                      AND uc.constraint_type = 'P'
                    ORDER BY ucc.position
                    """,
                    [resolved_table],
                )
            pk_list = [str(r[0]) for r in cursor.fetchall()]
            pk_set = set(pk_list)

        columns: list[ColumnMeta] = []
        for col_name, data_type, char_len, data_len, precision, scale, nullable in col_rows:
            dtype_upper = str(data_type).upper()
            eff_len = (
                int(char_len)
                if dtype_upper in ("VARCHAR2", "NVARCHAR2", "CHAR", "NCHAR", "VARCHAR")
                and char_len
                else (int(data_len) if data_len is not None else None)
            )
            prec_int = int(precision) if precision is not None else None
            scale_int = int(scale) if scale is not None else None
            canonical = oracle_to_canonical(dtype_upper, eff_len, prec_int, scale_int)
            columns.append(
                ColumnMeta(
                    name=str(col_name),
                    source_type=dtype_upper,
                    canonical_type=canonical,
                    length=eff_len,
                    precision=prec_int,
                    scale=scale_int,
                    nullable=(str(nullable).upper() == "Y"),
                    is_primary_key=(str(col_name) in pk_set),
                )
            )

        return TableMeta(
            name=resolved_table,
            schema=owner,
            columns=tuple(columns),
            primary_keys=tuple(pk_list),
        )

    def build_create_table_sql(self, table_meta: TableMeta) -> str:
        col_lines: list[str] = []
        for col in table_meta.columns:
            ddl_type = canonical_to_oracle_ddl(col)
            null_clause = "" if col.nullable else " NOT NULL"
            col_lines.append(f"    {_quote_ident(col.name)} {ddl_type}{null_clause}")

        if table_meta.primary_keys:
            pk_cols = ", ".join(_quote_ident(pk) for pk in table_meta.primary_keys)
            col_lines.append(f"    PRIMARY KEY ({pk_cols})")

        full_name = _qualified_table(table_meta.name, table_meta.schema)
        body = ",\n".join(col_lines)
        return f"CREATE TABLE {full_name} (\n{body}\n)"

    def drop_table(self, table_name: str, schema: str | None = None) -> None:
        owner, resolved = self._resolve_owner_and_table(table_name, schema)
        full_name = _qualified_table(resolved, owner)
        with self.conn.cursor() as cursor:
            try:
                cursor.execute(f"DROP TABLE {full_name} CASCADE CONSTRAINTS")
            except oracledb.DatabaseError as exc:
                (err,) = exc.args
                if err.code != 942:  # ORA-00942: table or view does not exist
                    raise

    def create_table(self, table_meta: TableMeta) -> None:
        ddl = self.build_create_table_sql(table_meta)
        with self.conn.cursor() as cursor:
            try:
                cursor.execute(ddl)
            except oracledb.DatabaseError as exc:
                (err,) = exc.args
                if err.code != 955:  # ORA-00955: name is already used by an existing object
                    raise

    def truncate_table(self, table_name: str, schema: str | None = None) -> None:
        owner, resolved = self._resolve_owner_and_table(table_name, schema)
        full_name = _qualified_table(resolved, owner)
        with self.conn.cursor() as cursor:
            cursor.execute(f"TRUNCATE TABLE {full_name}")

    def count_rows(
        self,
        table_name: str,
        schema: str | None = None,
        where: str | None = None,
    ) -> int:
        owner, resolved = self._resolve_owner_and_table(table_name, schema)
        full_name = _qualified_table(resolved, owner)
        sql = f"SELECT COUNT(*) FROM {full_name}"
        if where:
            sql += f" WHERE {where}"
        with self.conn.cursor() as cursor:
            cursor.execute(sql)
            (count,) = cursor.fetchone()
            return int(count)

    def stream_read(
        self,
        source_meta: TableMeta,
        batch_size: int,
        where: str | None = None,
        order_by: str | None = None,
    ) -> Iterator[list[tuple[Any, ...]]]:
        select_exprs: list[str] = []
        tz_indices: set[int] = set()

        for idx, col in enumerate(source_meta.columns):
            quoted = _quote_ident(col.name)
            if col.canonical_type == CanonicalType.TIMESTAMPTZ:
                select_exprs.append(
                    f"TO_CHAR({quoted}, 'YYYY-MM-DD\"T\"HH24:MI:SS.FF6TZH:TZM')"
                )
                tz_indices.add(idx)
            else:
                select_exprs.append(quoted)

        full_name = _qualified_table(source_meta.name, source_meta.schema)
        sql = f"SELECT {', '.join(select_exprs)} FROM {full_name}"
        if where:
            sql += f" WHERE {where}"
        if order_by:
            sql += f" ORDER BY {order_by}"

        with self.conn.cursor() as cursor:
            cursor.arraysize = batch_size
            cursor.execute(sql)
            while True:
                raw_batch = cursor.fetchmany(batch_size)
                if not raw_batch:
                    break

                if not tz_indices:
                    yield [tuple(row) for row in raw_batch]
                else:
                    converted_batch: list[tuple[Any, ...]] = []
                    for row in raw_batch:
                        row_list = list(row)
                        for tz_idx in tz_indices:
                            val = row_list[tz_idx]
                            if isinstance(val, str):
                                row_list[tz_idx] = datetime.fromisoformat(val)
                        converted_batch.append(tuple(row_list))
                    yield converted_batch

    @staticmethod
    def _coerce_for_oracle(value: Any, col: ColumnMeta) -> Any:
        if value is None:
            return None

        ctype = col.canonical_type
        if isinstance(value, bool):
            return 1 if value else 0
        if ctype == CanonicalType.BOOLEAN:
            if isinstance(value, str):
                return 1 if value.strip().lower() in ("true", "t", "1", "yes") else 0
            return 1 if int(value) != 0 else 0
        if ctype in (CanonicalType.SMALLINT, CanonicalType.INTEGER, CanonicalType.BIGINT):
            return int(value)
        if ctype == CanonicalType.DECIMAL:
            return value if isinstance(value, Decimal) else Decimal(str(value))
        if ctype in (CanonicalType.FLOAT, CanonicalType.DOUBLE):
            return float(value)
        if ctype == CanonicalType.TIMESTAMPTZ:
            if isinstance(value, str):
                dt = datetime.fromisoformat(value)
            elif isinstance(value, datetime):
                dt = value
            else:
                return value
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        if ctype == CanonicalType.TIMESTAMP:
            if isinstance(value, str):
                return datetime.fromisoformat(value)
            return value
        if ctype == CanonicalType.DATE:
            if isinstance(value, str):
                return date.fromisoformat(value[:10])
            return value
        if ctype == CanonicalType.BINARY:
            if isinstance(value, (bytes, bytearray, memoryview)):
                return bytes(value)
            return bytes(str(value), "utf-8")
        return str(value)

    def write_batches(
        self,
        target_meta: TableMeta,
        batches: Iterable[list[tuple[Any, ...]]],
        *,
        truncate_first: bool = False,
        keep_csv_dir: Path | None = None,
    ) -> int:
        full_name = _qualified_table(target_meta.name, target_meta.schema)
        cols_sql = ", ".join(_quote_ident(col.name) for col in target_meta.columns)
        placeholders = ", ".join(f":{i}" for i in range(1, len(target_meta.columns) + 1))
        insert_sql = f"INSERT INTO {full_name} ({cols_sql}) VALUES ({placeholders})"

        input_sizes: list[Any] = []
        for col in target_meta.columns:
            ddl = canonical_to_oracle_ddl(col).upper()
            if col.canonical_type == CanonicalType.TIMESTAMPTZ:
                input_sizes.append(oracledb.DB_TYPE_TIMESTAMP_TZ)
            elif col.canonical_type == CanonicalType.BINARY or ddl == "BLOB":
                input_sizes.append(oracledb.DB_TYPE_BLOB)
            elif ddl == "CLOB":
                input_sizes.append(oracledb.DB_TYPE_CLOB)
            else:
                input_sizes.append(None)

        total_written = 0
        with self.conn.cursor() as cursor:
            if truncate_first:
                cursor.execute(f"TRUNCATE TABLE {full_name}")

            cursor.setinputsizes(*input_sizes)
            for batch in batches:
                if not batch:
                    continue
                coerced = [
                    tuple(
                        self._coerce_for_oracle(val, col)
                        for val, col in zip(row, target_meta.columns, strict=True)
                    )
                    for row in batch
                ]
                cursor.executemany(insert_sql, coerced)
                total_written += len(coerced)

            self.conn.commit()

        return total_written
