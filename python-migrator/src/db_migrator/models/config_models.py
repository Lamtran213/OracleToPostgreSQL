"""Các dataclass cấu hình đọc hoàn toàn từ file bên ngoài (YAML/JSON + .env)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

DatabaseType = Literal["oracle", "postgres"]


@dataclass(frozen=True)
class DatabaseConfig:
    type: DatabaseType
    host: str
    port: int
    database: str
    username: str
    password: str
    schema: str | None = None
    psql_path: str = "psql"

    @property
    def display_endpoint(self) -> str:
        schema_suffix = f" (schema={self.schema})" if self.schema else ""
        return f"{self.type}://{self.username}@{self.host}:{self.port}/{self.database}{schema_suffix}"


@dataclass(frozen=True)
class TableJobConfig:
    source_table: str
    target_table: str
    source_schema: str | None = None
    target_schema: str | None = None
    columns: tuple[str, ...] = ()
    column_mapping: dict[str, str] = field(default_factory=dict)
    type_overrides: dict[str, str] = field(default_factory=dict)
    where: str | None = None
    order_by: str | None = None


@dataclass(frozen=True)
class MigrationOptions:
    batch_size: int = 1000
    auto_create_target_table: bool = True
    drop_target_if_exists: bool = False
    truncate_target: bool = True
    verify_row_count: bool = True
    stop_on_error: bool = True
    keep_csv_dir: str | None = None


@dataclass(frozen=True)
class MigrationConfig:
    source: DatabaseConfig
    target: DatabaseConfig
    options: MigrationOptions
    tables: tuple[TableJobConfig, ...]
