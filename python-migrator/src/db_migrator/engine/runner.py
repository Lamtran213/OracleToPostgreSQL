"""Engine điều phối chuyển đổi tổng quát từ Source DB bất kỳ sang Target DB bất kỳ."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from db_migrator.connectors import BaseConnector, create_connector
from db_migrator.mapping import build_migration_schemas
from db_migrator.models import MigrationConfig, TableJobConfig


@dataclass(frozen=True)
class TableMigrationResult:
    source_table: str
    target_table: str
    rows_written: int
    source_count: int | None
    target_count: int | None
    duration_sec: float
    status: str
    error: str | None = None


class MigrationEngine:
    def __init__(self, config: MigrationConfig) -> None:
        self.config = config

    def run(
        self,
        *,
        only_tables: set[str] | None = None,
        dry_run: bool = False,
    ) -> list[TableMigrationResult]:
        jobs = self._filter_jobs(only_tables)
        if not jobs:
            raise ValueError("No tables matched the '--tables' filter.")

        print("=" * 72)
        print(f"SOURCE : {self.config.source.display_endpoint}")
        print(f"TARGET : {self.config.target.display_endpoint}")
        print(f"TABLES : {len(jobs)} | DRY-RUN: {dry_run}")
        print("=" * 72)

        results: list[TableMigrationResult] = []
        with (
            create_connector(self.config.source) as source_conn,
            create_connector(self.config.target) as target_conn,
        ):
            for idx, job in enumerate(jobs, start=1):
                print(
                    f"\n[{idx}/{len(jobs)}] {job.source_table} -> {job.target_table}"
                )
                result = self._run_single_table(
                    source_conn, target_conn, job, dry_run=dry_run
                )
                results.append(result)
                if result.status == "FAILED" and self.config.options.stop_on_error:
                    break

        self._print_summary(results)
        return results

    def _filter_jobs(self, only_tables: set[str] | None) -> list[TableJobConfig]:
        if not only_tables:
            return list(self.config.tables)
        wanted = {t.lower() for t in only_tables}
        return [
            job
            for job in self.config.tables
            if job.source_table.lower() in wanted or job.target_table.lower() in wanted
        ]

    def _run_single_table(
        self,
        source_conn: BaseConnector,
        target_conn: BaseConnector,
        job: TableJobConfig,
        *,
        dry_run: bool,
    ) -> TableMigrationResult:
        opts = self.config.options
        start = time.perf_counter()
        try:
            raw_source_meta = source_conn.introspect_table(
                job.source_table, job.source_schema or self.config.source.schema
            )
            source_meta, target_meta = build_migration_schemas(
                raw_source_meta,
                job,
                self.config.target.type,
                self.config.target.schema,
            )

            print(
                f"  - Introspected source metadata: {len(source_meta.columns)} columns "
                f"(PK: {', '.join(source_meta.primary_keys) or 'none'})"
            )

            if dry_run:
                print("  - [DRY-RUN] Planned target DDL:")
                print(target_conn.build_create_table_sql(target_meta))
                return TableMigrationResult(
                    source_table=source_meta.name,
                    target_table=target_meta.name,
                    rows_written=0,
                    source_count=None,
                    target_count=None,
                    duration_sec=time.perf_counter() - start,
                    status="DRY_RUN",
                )

            if opts.drop_target_if_exists:
                print(f"  - Dropping existing target table: {target_meta.name}")
                target_conn.drop_table(target_meta.name, target_meta.schema)

            target_exists = target_conn.table_exists(target_meta.name, target_meta.schema)
            if not target_exists:
                if opts.auto_create_target_table:
                    print(f"  - Creating target table: {target_meta.name}")
                    target_conn.create_table(target_meta)
                else:
                    raise RuntimeError(
                        f"Target table '{target_meta.name}' does not exist "
                        f"and auto_create_target_table=false."
                    )

            keep_csv_dir = Path(opts.keep_csv_dir) if opts.keep_csv_dir else None
            batches = source_conn.stream_read(
                source_meta,
                batch_size=opts.batch_size,
                where=job.where,
                order_by=job.order_by,
            )
            written = target_conn.write_batches(
                target_meta,
                batches,
                truncate_first=opts.truncate_target,
                keep_csv_dir=keep_csv_dir,
            )
            print(f"  - Wrote {written} rows to target table '{target_meta.name}'.")

            src_count: int | None = None
            tgt_count: int | None = None
            if opts.verify_row_count:
                src_count = source_conn.count_rows(
                    source_meta.name, source_meta.schema, where=job.where
                )
                tgt_count = target_conn.count_rows(
                    target_meta.name, target_meta.schema
                )
                print(f"  - Row count check: source={src_count} | target={tgt_count}")
                if opts.truncate_target and src_count != tgt_count:
                    raise RuntimeError(
                        f"Row count mismatch for table '{target_meta.name}': "
                        f"source={src_count}, target={tgt_count}"
                    )

            return TableMigrationResult(
                source_table=source_meta.name,
                target_table=target_meta.name,
                rows_written=written,
                source_count=src_count,
                target_count=tgt_count,
                duration_sec=time.perf_counter() - start,
                status="SUCCESS",
            )
        except Exception as exc:
            print(f"  - [ERROR] Table '{job.source_table}': {exc}")
            return TableMigrationResult(
                source_table=job.source_table,
                target_table=job.target_table,
                rows_written=0,
                source_count=None,
                target_count=None,
                duration_sec=time.perf_counter() - start,
                status="FAILED",
                error=str(exc),
            )

    @staticmethod
    def _print_summary(results: list[TableMigrationResult]) -> None:
        print("\n" + "=" * 72)
        print("MIGRATION SUMMARY")
        print("=" * 72)
        for res in results:
            verify_txt = (
                f" | verify={res.source_count}/{res.target_count}"
                if res.source_count is not None
                else ""
            )
            err_txt = f" | error={res.error}" if res.error else ""
            print(
                f"  [{res.status:<7}] {res.source_table} -> {res.target_table} "
                f"| rows={res.rows_written}{verify_txt} | {res.duration_sec:.2f}s{err_txt}"
            )
        print("=" * 72)
