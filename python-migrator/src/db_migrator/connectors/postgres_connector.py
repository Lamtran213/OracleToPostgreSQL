"""PostgreSQL Connector (sử dụng psql + \\copy) hỗ trợ cả vai trò Source và Target."""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import tempfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Iterator

from db_migrator.connectors.base import BaseConnector
from db_migrator.mapping import canonical_to_postgres_ddl, postgres_to_canonical
from db_migrator.models import CanonicalType, ColumnMeta, DatabaseConfig, TableMeta


def _quote_ident(name: str) -> str:
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _qualified_table(table_name: str, schema: str | None) -> str:
    eff_schema = schema or "public"
    return f"{_quote_ident(eff_schema)}.{_quote_ident(table_name)}"


class PostgresConnector(BaseConnector):
    def __init__(self, config: DatabaseConfig) -> None:
        super().__init__(config)
        self._psql_exe: str | None = None

    def _resolve_psql(self) -> str:
        if self._psql_exe:
            return self._psql_exe
        exe = shutil.which(self.config.psql_path) or (
            self.config.psql_path if Path(self.config.psql_path).exists() else None
        )
        if not exe:
            raise FileNotFoundError(
                f"Không tìm thấy '{self.config.psql_path}'. Hãy kiểm tra PATH hoặc mục psql_path trong config."
            )
        self._psql_exe = exe
        return exe

    def _run_psql(
        self,
        sql_script: str,
        *,
        single_transaction: bool = False,
        tuples_only: bool = False,
        csv_output: bool = False,
    ) -> str:
        cmd = [
            self._resolve_psql(),
            "-X",
            "-w",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            self.config.host,
            "-p",
            str(self.config.port),
            "-U",
            self.config.username,
            "-d",
            self.config.database,
        ]
        if single_transaction:
            cmd.append("--single-transaction")
        if csv_output:
            cmd.append("--csv")
        if tuples_only:
            cmd.extend(["-t", "-A"])

        env = os.environ.copy()
        env["PGCLIENTENCODING"] = "UTF8"
        if self.config.password:
            env["PGPASSWORD"] = self.config.password

        result = subprocess.run(
            cmd,
            input=sql_script,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
            check=False,
        )
        if result.returncode != 0:
            err = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(
                f"Lỗi khi chạy psql tới {self.config.display_endpoint} "
                f"(exit code {result.returncode}):\n{err}"
            )
        return result.stdout.strip()

    def connect(self) -> None:
        self._resolve_psql()
        self._run_psql("SELECT 1;", tuples_only=True)

    def close(self) -> None:
        return None

    def _resolve_schema_and_table(
        self, table_name: str, schema: str | None
    ) -> tuple[str, str]:
        eff_schema = (schema or self.config.schema or "public").strip() or "public"
        candidates = [table_name.lower()]
        if table_name != table_name.lower():
            candidates.append(table_name)

        for cand in candidates:
            sql = (
                "SELECT table_name FROM information_schema.tables "
                f"WHERE table_schema = '{_escape_sql_literal(eff_schema)}' "
                f"AND table_name = '{_escape_sql_literal(cand)}';"
            )
            out = self._run_psql(sql, tuples_only=True)
            if out.strip():
                return eff_schema, out.strip().splitlines()[0]

        return eff_schema, table_name.lower()

    def table_exists(self, table_name: str, schema: str | None = None) -> bool:
        eff_schema = (schema or self.config.schema or "public").strip() or "public"
        candidates = [table_name.lower()]
        if table_name != table_name.lower():
            candidates.append(table_name)

        for cand in candidates:
            sql = (
                "SELECT 1 FROM information_schema.tables "
                f"WHERE table_schema = '{_escape_sql_literal(eff_schema)}' "
                f"AND table_name = '{_escape_sql_literal(cand)}';"
            )
            if self._run_psql(sql, tuples_only=True).strip():
                return True
        return False

    def introspect_table(self, table_name: str, schema: str | None = None) -> TableMeta:
        eff_schema, resolved_table = self._resolve_schema_and_table(table_name, schema)
        s_lit = _escape_sql_literal(eff_schema)
        t_lit = _escape_sql_literal(resolved_table)

        col_sql = f"""
            SELECT column_name, data_type, udt_name,
                   character_maximum_length, numeric_precision, numeric_scale, is_nullable
            FROM information_schema.columns
            WHERE table_schema = '{s_lit}' AND table_name = '{t_lit}'
            ORDER BY ordinal_position;
        """
        col_csv = self._run_psql(col_sql, csv_output=True)
        col_rows = list(csv.DictReader(io.StringIO(col_csv)))

        if not col_rows:
            raise ValueError(
                f"Không tìm thấy bảng '{eff_schema}.{table_name}' trên PostgreSQL."
            )

        pk_sql = f"""
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            WHERE tc.table_schema = '{s_lit}'
              AND tc.table_name = '{t_lit}'
              AND tc.constraint_type = 'PRIMARY KEY'
            ORDER BY kcu.ordinal_position;
        """
        pk_out = self._run_psql(pk_sql, tuples_only=True)
        pk_list = [line.strip() for line in pk_out.splitlines() if line.strip()]
        pk_set = set(pk_list)

        def _opt_int(raw: str | None) -> int | None:
            if raw is None or raw.strip() == "":
                return None
            return int(raw.strip())

        columns: list[ColumnMeta] = []
        for row in col_rows:
            col_name = row["column_name"]
            dtype = row["data_type"]
            udt = row["udt_name"]
            length = _opt_int(row.get("character_maximum_length"))
            precision = _opt_int(row.get("numeric_precision"))
            scale = _opt_int(row.get("numeric_scale"))
            nullable = row.get("is_nullable", "YES").upper() == "YES"

            canonical = postgres_to_canonical(dtype, udt, length, precision, scale)
            columns.append(
                ColumnMeta(
                    name=col_name,
                    source_type=dtype,
                    canonical_type=canonical,
                    length=length,
                    precision=precision,
                    scale=scale,
                    nullable=nullable,
                    is_primary_key=(col_name in pk_set),
                )
            )

        return TableMeta(
            name=resolved_table,
            schema=eff_schema,
            columns=tuple(columns),
            primary_keys=tuple(pk_list),
        )

    def build_create_table_sql(self, table_meta: TableMeta) -> str:
        col_lines: list[str] = []
        for col in table_meta.columns:
            ddl_type = canonical_to_postgres_ddl(col)
            null_clause = "" if col.nullable else " NOT NULL"
            col_lines.append(f"    {_quote_ident(col.name)} {ddl_type}{null_clause}")

        if table_meta.primary_keys:
            pk_cols = ", ".join(_quote_ident(pk) for pk in table_meta.primary_keys)
            col_lines.append(f"    PRIMARY KEY ({pk_cols})")

        full_name = _qualified_table(table_meta.name, table_meta.schema)
        body = ",\n".join(col_lines)
        return f"CREATE TABLE IF NOT EXISTS {full_name} (\n{body}\n);"

    def drop_table(self, table_name: str, schema: str | None = None) -> None:
        eff_schema, resolved = self._resolve_schema_and_table(table_name, schema)
        full_name = _qualified_table(resolved, eff_schema)
        self._run_psql(f"DROP TABLE IF EXISTS {full_name} CASCADE;")

    def create_table(self, table_meta: TableMeta) -> None:
        eff_schema = table_meta.schema or self.config.schema or "public"
        sql = (
            f"CREATE SCHEMA IF NOT EXISTS {_quote_ident(eff_schema)};\n"
            f"{self.build_create_table_sql(table_meta)}\n"
        )
        self._run_psql(sql, single_transaction=True)

    def truncate_table(self, table_name: str, schema: str | None = None) -> None:
        eff_schema, resolved = self._resolve_schema_and_table(table_name, schema)
        full_name = _qualified_table(resolved, eff_schema)
        self._run_psql(f"TRUNCATE TABLE {full_name};")

    def count_rows(
        self,
        table_name: str,
        schema: str | None = None,
        where: str | None = None,
    ) -> int:
        eff_schema, resolved = self._resolve_schema_and_table(table_name, schema)
        full_name = _qualified_table(resolved, eff_schema)
        sql = f"SELECT COUNT(*) FROM {full_name}"
        if where:
            sql += f" WHERE {where}"
        sql += ";"
        out = self._run_psql(sql, tuples_only=True)
        return int(out.splitlines()[-1])

    @staticmethod
    def _parse_csv_cell(raw_value: str, col: ColumnMeta) -> Any:
        if raw_value == r"\N":
            return None

        ctype = col.canonical_type
        if ctype in (CanonicalType.SMALLINT, CanonicalType.INTEGER, CanonicalType.BIGINT):
            return int(raw_value)
        if ctype == CanonicalType.DECIMAL:
            return Decimal(raw_value)
        if ctype in (CanonicalType.FLOAT, CanonicalType.DOUBLE):
            return float(raw_value)
        if ctype == CanonicalType.BOOLEAN:
            return raw_value.strip().lower() in ("t", "true", "1", "yes")
        if ctype == CanonicalType.DATE:
            return date.fromisoformat(raw_value[:10])
        if ctype in (CanonicalType.TIMESTAMP, CanonicalType.TIMESTAMPTZ):
            return datetime.fromisoformat(raw_value)
        if ctype == CanonicalType.BINARY:
            if raw_value.startswith(r"\x"):
                return bytes.fromhex(raw_value[2:])
            return raw_value.encode("utf-8")
        return raw_value

    def stream_read(
        self,
        source_meta: TableMeta,
        batch_size: int,
        where: str | None = None,
        order_by: str | None = None,
    ) -> Iterator[list[tuple[Any, ...]]]:
        cols_sql = ", ".join(_quote_ident(col.name) for col in source_meta.columns)
        full_name = _qualified_table(source_meta.name, source_meta.schema)
        select_sql = f"SELECT {cols_sql} FROM {full_name}"
        if where:
            select_sql += f" WHERE {where}"
        if order_by:
            select_sql += f" ORDER BY {order_by}"

        with tempfile.TemporaryDirectory(prefix="pg_export_") as tmp_dir:
            csv_path = Path(tmp_dir) / f"{source_meta.name}.csv"
            safe_path = csv_path.resolve().as_posix().replace("'", "''")
            copy_sql = (
                f"\\copy ({select_sql}) TO '{safe_path}' "
                f"WITH (FORMAT csv, HEADER true, NULL '\\N', ENCODING 'UTF8')\n"
            )
            self._run_psql(copy_sql)

            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.reader(fh)
                next(reader, None)  # bỏ dòng header
                batch: list[tuple[Any, ...]] = []
                for raw_row in reader:
                    parsed = tuple(
                        self._parse_csv_cell(val, col)
                        for val, col in zip(raw_row, source_meta.columns, strict=True)
                    )
                    batch.append(parsed)
                    if len(batch) >= batch_size:
                        yield batch
                        batch = []
                if batch:
                    yield batch

    @staticmethod
    def _format_csv_cell(value: Any, col: ColumnMeta) -> str:
        if value is None:
            return r"\N"

        ctype = col.canonical_type
        if ctype == CanonicalType.BOOLEAN:
            if isinstance(value, bool):
                return "true" if value else "false"
            if isinstance(value, str):
                return (
                    "true"
                    if value.strip().lower() in ("true", "t", "1", "yes")
                    else "false"
                )
            return "true" if int(value) != 0 else "false"

        if ctype == CanonicalType.BINARY:
            if isinstance(value, (bytes, bytearray, memoryview)):
                return r"\x" + bytes(value).hex()
            return str(value)

        if ctype == CanonicalType.TIMESTAMPTZ and isinstance(value, datetime):
            dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            return dt.isoformat()

        if isinstance(value, (datetime, date)):
            return value.isoformat()

        if isinstance(value, Decimal):
            return format(value, "f")

        return str(value)

    def _load_csv_file(
        self, target_meta: TableMeta, csv_path: Path, truncate_first: bool
    ) -> None:
        safe_path = csv_path.resolve().as_posix().replace("'", "''")
        full_name = _qualified_table(target_meta.name, target_meta.schema)
        cols_sql = ", ".join(_quote_ident(col.name) for col in target_meta.columns)

        parts: list[str] = []
        if truncate_first:
            parts.append(f"TRUNCATE TABLE {full_name};")
        parts.append(
            f"\\copy {full_name} ({cols_sql}) FROM '{safe_path}' "
            f"WITH (FORMAT csv, HEADER true, NULL '\\N', ENCODING 'UTF8')"
        )
        self._run_psql("\n".join(parts) + "\n", single_transaction=True)

    def write_batches(
        self,
        target_meta: TableMeta,
        batches: Iterable[list[tuple[Any, ...]]],
        *,
        truncate_first: bool = False,
        keep_csv_dir: Path | None = None,
    ) -> int:
        def _write_csv(csv_path: Path) -> int:
            written = 0
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(target_meta.column_names)
                for batch in batches:
                    for row in batch:
                        writer.writerow(
                            [
                                self._format_csv_cell(val, col)
                                for val, col in zip(row, target_meta.columns, strict=True)
                            ]
                        )
                        written += 1
            return written

        if keep_csv_dir is not None:
            keep_csv_dir.mkdir(parents=True, exist_ok=True)
            csv_path = keep_csv_dir / f"{target_meta.name}.csv"
            total_written = _write_csv(csv_path)
            self._load_csv_file(target_meta, csv_path, truncate_first)
            return total_written

        with tempfile.TemporaryDirectory(prefix="pg_import_") as tmp_dir:
            csv_path = Path(tmp_dir) / f"{target_meta.name}.csv"
            total_written = _write_csv(csv_path)
            self._load_csv_file(target_meta, csv_path, truncate_first)
            return total_written
