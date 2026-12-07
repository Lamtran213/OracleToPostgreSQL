"""CLI entrypoint cho db-migrator (đọc mọi cấu hình từ file bên ngoài)."""

from __future__ import annotations

import argparse
import sys

from db_migrator.config import load_migration_config
from db_migrator.engine import MigrationEngine


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="db-migrator",
        description=(
            "Công cụ chuyển đổi dữ liệu tổng quát giữa Oracle và PostgreSQL "
            "(Oracle<->Postgres, Oracle->Oracle, Postgres->Postgres)."
        ),
    )
    parser.add_argument(
        "-c",
        "--config",
        default="config/migration.yaml",
        help="Đường dẫn tới file cấu hình YAML/JSON (mặc định: config/migration.yaml).",
    )
    parser.add_argument(
        "-e",
        "--env",
        default=None,
        help="Đường dẫn tới file .env chứa biến môi trường/mật khẩu (tùy chọn).",
    )
    parser.add_argument(
        "-t",
        "--tables",
        default=None,
        help="Chỉ chạy các bảng được liệt kê, cách nhau bởi dấu phẩy (VD: EMPLOYEES,ORDERS).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ kiểm tra kết nối, đọc metadata nguồn và in DDL đích (không ghi dữ liệu).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    only_tables = (
        {item.strip() for item in args.tables.split(",") if item.strip()}
        if args.tables
        else None
    )

    config = load_migration_config(args.config, env_path=args.env)
    engine = MigrationEngine(config)
    results = engine.run(only_tables=only_tables, dry_run=args.dry_run)

    has_failure = any(res.status == "FAILED" for res in results)
    return 1 if has_failure else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n[LỖI] {exc}", file=sys.stderr)
        sys.exit(1)
