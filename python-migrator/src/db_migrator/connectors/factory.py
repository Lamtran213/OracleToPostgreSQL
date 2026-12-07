"""Factory tạo connector dựa trên loại database cấu hình (mở rộng dễ dàng cho DB khác)."""

from __future__ import annotations

from typing import Type

from db_migrator.connectors.base import BaseConnector
from db_migrator.connectors.oracle_connector import OracleConnector
from db_migrator.connectors.postgres_connector import PostgresConnector
from db_migrator.models import DatabaseConfig, DatabaseType

_REGISTRY: dict[DatabaseType, Type[BaseConnector]] = {
    "oracle": OracleConnector,
    "postgres": PostgresConnector,
}


def register_connector(db_type: DatabaseType, connector_cls: Type[BaseConnector]) -> None:
    """Đăng ký thêm connector mới mà không cần sửa engine."""
    _REGISTRY[db_type] = connector_cls


def create_connector(config: DatabaseConfig) -> BaseConnector:
    connector_cls = _REGISTRY.get(config.type)
    if connector_cls is None:
        raise ValueError(f"Chưa hỗ trợ connector cho database type: '{config.type}'")
    return connector_cls(config)
