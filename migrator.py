"""Logic tạo dữ liệu mẫu, chuyển đổi kiểu dữ liệu và di chuyển Oracle -> PostgreSQL."""

from __future__ import annotations

import csv
import random
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Sequence

import oracledb  # pyright: ignore[reportMissingImports]

# pyrefly: ignore[missing-import]
from config import PostgresConfig, run_psql
# pyrefly: ignore[missing-import]
from schema import ColumnDef, TableSchema

LAST_NAMES = (
    "Nguyễn",
    "Trần",
    "Lê",
    "Phạm",
    "Hoàng",
    "Huỳnh",
    "Phan",
    "Vũ",
    "Đặng",
    "Bùi",
)
MIDDLE_NAMES = ("Văn", "Thị", "Minh", "Hoàng", "Gia", "Quốc", "Thanh", "Ngọc")
FIRST_NAMES = (
    "An",
    "Bình",
    "Châu",
    "Dũng",
    "Hà",
    "Hùng",
    "Khánh",
    "Linh",
    "Nam",
    "Phương",
    "Quân",
    "Trang",
)
DEPARTMENTS = (
    "Engineering",
    "Data",
    "Product",
    "Design",
    "Finance",
    "HR",
    "Operations",
)


def generate_sample_employees(row_count: int) -> list[tuple]:
    """Sinh danh sách nhân viên mẫu (mặc định 100 dòng)."""
    rng = random.Random(42)
    base_time = datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone(timedelta(hours=7)))
    rows: list[tuple] = []

    for idx in range(1, row_count + 1):
        full_name = (
            f"{rng.choice(LAST_NAMES)} "
            f"{rng.choice(MIDDLE_NAMES)} "
            f"{rng.choice(FIRST_NAMES)}"
        )
        email = f"employee{idx:03d}@example.com"
        department = rng.choice(DEPARTMENTS)
        salary = Decimal(rng.randint(10_000, 45_000)) * Decimal("1000.00")
        is_active = 1 if rng.random() > 0.15 else 0
        created_at = base_time + timedelta(hours=idx * 6)
        rows.append((idx, full_name, email, department, salary, is_active, created_at))

    return rows


def seed_oracle_data(
    conn: oracledb.Connection,
    table: TableSchema,
    rows: Sequence[tuple],
) -> None:
    """Tạo bảng mẫu trên Oracle (nếu chưa có) và chèn toàn bộ dữ liệu theo batch."""
    with conn.cursor() as cursor:
        try:
            cursor.execute(table.oracle_create_sql())
            print(f"[Oracle] Đã tạo bảng '{table.name}'.")
        except oracledb.DatabaseError as exc:
            (error,) = exc.args
            if error.code == 955:  # ORA-00955: bảng đã tồn tại
                print(
                    f"[Oracle] Bảng '{table.name}' đã tồn tại, tiến hành làm mới dữ liệu."
                )
            else:
                raise

        cursor.execute(f"TRUNCATE TABLE {table.name}")

        input_sizes = [
            oracledb.DB_TYPE_TIMESTAMP_TZ if col.kind == "timestamptz" else None
            for col in table.columns
        ]
        cursor.setinputsizes(*input_sizes)
        cursor.executemany(table.oracle_insert_sql(), rows)
        conn.commit()
        print(
            f"[Oracle] Đã tạo thành công {len(rows)} dòng dữ liệu trong bảng '{table.name}'."
        )


def format_value_for_postgres_csv(value: object, col: ColumnDef) -> str:
    """Chuyển đổi 1 giá trị từ Oracle sang định dạng CSV tương thích PostgreSQL."""
    if value is None:
        return r"\N"

    if col.kind == "decimal":
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
        return f"{dec:.2f}"

    if col.kind == "bool":
        return "true" if int(value) != 0 else "false"  # type: ignore[arg-type]

    if col.kind == "timestamptz" and isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    return str(value)


def format_row_for_postgres_csv(
    row: Iterable[object],
    columns: Sequence[ColumnDef],
) -> list[str]:
    """Chuyển đổi toàn bộ 1 dòng dữ liệu Oracle sang danh sách chuỗi CSV."""
    return [
        format_value_for_postgres_csv(value, col)
        for value, col in zip(row, columns, strict=True)
    ]


def export_oracle_to_csv(
    conn: oracledb.Connection,
    table: TableSchema,
    csv_path: Path,
    batch_size: int = 500,
) -> int:
    """Đọc dữ liệu từ Oracle theo batch và ghi ra file CSV UTF-8."""
    exported = 0

    with conn.cursor() as cursor:
        cursor.arraysize = batch_size
        cursor.execute(table.oracle_select_sql())

        with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(table.column_names)

            while True:
                batch = cursor.fetchmany(batch_size)
                if not batch:
                    break
                for row in batch:
                    writer.writerow(format_row_for_postgres_csv(row, table.columns))
                exported += len(batch)

    print(f"[Oracle] Đã xuất {exported} dòng sang file: {csv_path}")
    return exported


def load_csv_to_postgres(
    pg_cfg: PostgresConfig,
    table: TableSchema,
    csv_path: Path,
) -> None:
    """Tạo bảng đích và nạp dữ liệu vào PostgreSQL bằng psql \\copy trong 1 transaction."""
    safe_path = csv_path.resolve().as_posix().replace("'", "''")

    sql_script = (
        f"{table.postgres_create_sql()}\n"
        f"TRUNCATE TABLE {table.name};\n"
        f"\\copy {table.name} ({table.column_list}) FROM '{safe_path}' "
        f"WITH (FORMAT csv, HEADER true, NULL '\\N', ENCODING 'UTF8')\n"
    )

    print(
        f"[PostgreSQL] Đang nạp dữ liệu vào "
        f"{pg_cfg.user}@{pg_cfg.host}:{pg_cfg.port}/{pg_cfg.database} thông qua psql ..."
    )
    output = run_psql(pg_cfg, sql_script, single_transaction=True)
    if output:
        print(output)


def verify_migration(
    oracle_conn: oracledb.Connection,
    pg_cfg: PostgresConfig,
    table: TableSchema,
    sample_limit: int = 5,
) -> None:
    """Kiểm tra khớp số lượng bản ghi giữa Oracle và PostgreSQL + in dữ liệu mẫu."""
    with oracle_conn.cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) FROM {table.name}")
        (oracle_count,) = cursor.fetchone()

    pg_count_str = run_psql(
        pg_cfg,
        f"SELECT COUNT(*) FROM {table.name};",
        tuples_only=True,
    )
    pg_count = int(pg_count_str.splitlines()[-1])

    print(
        f"\n[Kiểm tra] Oracle: {oracle_count} dòng | PostgreSQL: {pg_count} dòng"
    )
    if oracle_count != pg_count:
        raise RuntimeError(
            f"Số dòng không khớp! Oracle={oracle_count}, PostgreSQL={pg_count}"
        )

    sample = run_psql(
        pg_cfg,
        f"SELECT {table.column_list} FROM {table.name} "
        f"ORDER BY {table.order_by} LIMIT {sample_limit};",
    )
    print(f"\n[PostgreSQL] {sample_limit} dòng dữ liệu mẫu sau khi chuyển đổi:")
    print(sample)
    print("\nHoàn tất chuyển đổi dữ liệu Oracle -> PostgreSQL!")


def migrate_table(
    oracle_conn: oracledb.Connection,
    pg_cfg: PostgresConfig,
    table: TableSchema,
    *,
    keep_csv: Path | None = None,
    batch_size: int = 500,
) -> None:
    """Thực hiện trọn luồng chuyển đổi: xuất CSV từ Oracle -> nạp PostgreSQL -> đối chiếu."""
    if keep_csv is not None:
        keep_csv.parent.mkdir(parents=True, exist_ok=True)
        export_oracle_to_csv(oracle_conn, table, keep_csv, batch_size=batch_size)
        load_csv_to_postgres(pg_cfg, table, keep_csv)
    else:
        with tempfile.TemporaryDirectory(prefix="ora2pg_") as tmp_dir:
            csv_path = Path(tmp_dir) / f"{table.name}.csv"
            export_oracle_to_csv(oracle_conn, table, csv_path, batch_size=batch_size)
            load_csv_to_postgres(pg_cfg, table, csv_path)

    verify_migration(oracle_conn, pg_cfg, table)
