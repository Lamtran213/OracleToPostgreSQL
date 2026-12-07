"""Đọc file cấu hình YAML/JSON bên ngoài và nội suy biến môi trường từ .env."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml  # pyright: ignore[reportMissingModuleSource]
from dotenv import load_dotenv  # pyright: ignore[reportMissingImports]

from db_migrator.models import (
    DatabaseConfig,
    DatabaseType,
    MigrationConfig,
    MigrationOptions,
    TableJobConfig,
)

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::([^{}]*))?\}")

_DB_TYPE_ALIASES: dict[str, DatabaseType] = {
    "oracle": "oracle",
    "ora": "oracle",
    "postgres": "postgres",
    "postgresql": "postgres",
    "psql": "postgres",
    "pg": "postgres",
}


def _interpolate_str(value: str) -> str:
    """Thay thế ${VAR} hoặc ${VAR:default} (hỗ trợ cả dạng lồng nhau) bằng biến môi trường."""

    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        default_val = match.group(2)
        env_val = os.getenv(var_name)
        if env_val is not None and env_val != "":
            return env_val
        if default_val is not None:
            return default_val
        raise ValueError(
            f"Thiếu biến môi trường '{var_name}' (cần khai báo trong file .env hoặc môi trường hệ thống)."
        )

    result = value
    for _ in range(10):
        updated = _ENV_PATTERN.sub(_replace, result)
        if updated == result:
            break
        result = updated
    return result


def _interpolate_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return _interpolate_str(obj)
    if isinstance(obj, list):
        return [_interpolate_obj(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _interpolate_obj(v) for k, v in obj.items()}
    return obj


def _normalize_db_type(raw_type: Any, section: str) -> DatabaseType:
    key = str(raw_type or "").strip().lower()
    if key not in _DB_TYPE_ALIASES:
        supported = ", ".join(sorted(set(_DB_TYPE_ALIASES.values())))
        raise ValueError(
            f"Loại database không hợp lệ ở mục '{section}.type': '{raw_type}'. "
            f"Hỗ trợ: {supported}"
        )
    return _DB_TYPE_ALIASES[key]


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "y")


def _parse_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_db_config(raw: dict[str, Any], section: str) -> DatabaseConfig:
    if not isinstance(raw, dict):
        raise ValueError(f"Thiếu hoặc sai định dạng mục '{section}' trong file cấu hình.")

    db_type = _normalize_db_type(raw.get("type"), section)
    host = str(raw.get("host", "")).strip()
    database = str(raw.get("database", "")).strip()
    username = str(raw.get("username", "")).strip()
    password = "" if raw.get("password") is None else str(raw.get("password"))

    if not host:
        raise ValueError(f"Thiếu '{section}.host'.")
    if not database:
        raise ValueError(f"Thiếu '{section}.database'.")
    if not username:
        raise ValueError(f"Thiếu '{section}.username'.")

    raw_port = raw.get("port")
    if raw_port is None or str(raw_port).strip() == "":
        port = 1521 if db_type == "oracle" else 5432
    else:
        port = int(str(raw_port).strip())

    psql_path = _parse_optional_str(raw.get("psql_path")) or "psql"

    return DatabaseConfig(
        type=db_type,
        host=host,
        port=port,
        database=database,
        username=username,
        password=password,
        schema=_parse_optional_str(raw.get("schema")),
        psql_path=psql_path,
    )


def _parse_options(raw: dict[str, Any] | None) -> MigrationOptions:
    opts = raw or {}
    batch_size = int(opts.get("batch_size", 1000))
    if batch_size <= 0:
        raise ValueError("'options.batch_size' phải lớn hơn 0.")

    return MigrationOptions(
        batch_size=batch_size,
        auto_create_target_table=_parse_bool(opts.get("auto_create_target_table"), True),
        drop_target_if_exists=_parse_bool(opts.get("drop_target_if_exists"), False),
        truncate_target=_parse_bool(opts.get("truncate_target"), True),
        verify_row_count=_parse_bool(opts.get("verify_row_count"), True),
        stop_on_error=_parse_bool(opts.get("stop_on_error"), True),
        keep_csv_dir=_parse_optional_str(opts.get("keep_csv_dir")),
    )


def _parse_tables(raw_tables: Any) -> tuple[TableJobConfig, ...]:
    if not isinstance(raw_tables, list) or not raw_tables:
        raise ValueError("Danh sách 'tables' trong file cấu hình phải có ít nhất 1 bảng.")

    jobs: list[TableJobConfig] = []
    for idx, item in enumerate(raw_tables, start=1):
        if isinstance(item, str):
            name = item.strip()
            if not name:
                raise ValueError(f"Tên bảng trống ở 'tables[{idx}]'.")
            jobs.append(TableJobConfig(source_table=name, target_table=name))
            continue

        if not isinstance(item, dict):
            raise ValueError(f"Phần tử 'tables[{idx}]' phải là string hoặc object.")

        source_table = str(item.get("source_table", "")).strip()
        if not source_table:
            raise ValueError(f"Thiếu 'source_table' ở 'tables[{idx}]'.")

        target_table = str(item.get("target_table") or source_table).strip()
        raw_cols = item.get("columns") or []
        columns = tuple(str(c).strip() for c in raw_cols if str(c).strip())
        col_mapping = {
            str(k).strip(): str(v).strip()
            for k, v in (item.get("column_mapping") or {}).items()
            if str(k).strip() and str(v).strip()
        }
        type_overrides = {
            str(k).strip(): str(v).strip()
            for k, v in (item.get("type_overrides") or {}).items()
            if str(k).strip() and str(v).strip()
        }

        jobs.append(
            TableJobConfig(
                source_table=source_table,
                target_table=target_table,
                source_schema=_parse_optional_str(item.get("source_schema")),
                target_schema=_parse_optional_str(item.get("target_schema")),
                columns=columns,
                column_mapping=col_mapping,
                type_overrides=type_overrides,
                where=_parse_optional_str(item.get("where")),
                order_by=_parse_optional_str(item.get("order_by")),
            )
        )

    return tuple(jobs)


def _load_env_file(config_path: Path, env_path: Path | None) -> None:
    if env_path is not None:
        if not env_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file .env tại: {env_path}")
        load_dotenv(dotenv_path=env_path, override=True)
        return

    # Tự tìm .env cạnh file config hoặc ở thư mục hiện tại nếu có
    candidates = (
        config_path.parent / ".env",
        Path.cwd() / ".env",
    )
    for candidate in candidates:
        if candidate.exists():
            load_dotenv(dotenv_path=candidate, override=False)
            break


def load_migration_config(
    config_path: str | Path,
    env_path: str | Path | None = None,
) -> MigrationConfig:
    """Đọc toàn bộ cấu hình migration từ file YAML/JSON và file .env."""
    cfg_file = Path(config_path).resolve()
    if not cfg_file.exists():
        raise FileNotFoundError(f"Không tìm thấy file cấu hình: {cfg_file}")

    _load_env_file(cfg_file, Path(env_path).resolve() if env_path else None)

    with cfg_file.open("r", encoding="utf-8") as fh:
        raw_data = yaml.safe_load(fh)

    if not isinstance(raw_data, dict):
        raise ValueError(f"Nội dung file cấu hình không hợp lệ: {cfg_file}")

    resolved = _interpolate_obj(raw_data)

    return MigrationConfig(
        source=_parse_db_config(resolved.get("source"), "source"),
        target=_parse_db_config(resolved.get("target"), "target"),
        options=_parse_options(resolved.get("options")),
        tables=_parse_tables(resolved.get("tables")),
    )
