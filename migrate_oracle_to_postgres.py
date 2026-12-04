"""Điểm chạy chính (CLI) chuyển đổi dữ liệu từ Oracle (Docker) sang PostgreSQL (psql).

Ví dụ sử dụng:
    python migrate_oracle_to_postgres.py
    python migrate_oracle_to_postgres.py --rows 100
    python migrate_oracle_to_postgres.py --seed-only
    python migrate_oracle_to_postgres.py --migrate-only
    python migrate_oracle_to_postgres.py --migrate-only --keep-csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config import connect_oracle, load_configs
from migrator import generate_sample_employees, migrate_table, seed_oracle_data
from schema import EMPLOYEES_TABLE


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Tạo dữ liệu mẫu trên Oracle (Docker) và chuyển đổi sang PostgreSQL qua psql."
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=100,
        help="Số dòng dữ liệu mẫu cần tạo trên Oracle (mặc định: 100).",
    )
    parser.add_argument(
        "--keep-csv",
        nargs="?",
        const=f"{EMPLOYEES_TABLE.name}.csv",
        default=None,
        metavar="PATH",
        help=f"Giữ lại file CSV sau khi chuyển đổi (mặc định: {EMPLOYEES_TABLE.name}.csv).",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--seed-only",
        action="store_true",
        help="Chỉ tạo bảng và dữ liệu mẫu trên Oracle, chưa chuyển sang PostgreSQL.",
    )
    group.add_argument(
        "--migrate-only",
        action="store_true",
        help="Bỏ qua bước tạo dữ liệu mẫu, chỉ chuyển dữ liệu hiện có sang PostgreSQL.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.rows <= 0:
        print("Lỗi: --rows phải lớn hơn 0.", file=sys.stderr)
        return 1

    oracle_cfg, pg_cfg = load_configs(need_postgres=not args.seed_only)
    keep_csv_path = Path(args.keep_csv) if args.keep_csv else None

    with connect_oracle(oracle_cfg) as oracle_conn:
        if not args.migrate_only:
            sample_rows = generate_sample_employees(args.rows)
            seed_oracle_data(oracle_conn, EMPLOYEES_TABLE, sample_rows)

        if args.seed_only:
            return 0

        migrate_table(
            oracle_conn,
            pg_cfg,
            EMPLOYEES_TABLE,
            keep_csv=keep_csv_path,
        )

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n[LỖI] {exc}", file=sys.stderr)
        sys.exit(1)
