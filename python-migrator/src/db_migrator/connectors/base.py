"""Interface chung cho mọi Database Connector (Source & Target)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Iterable, Iterator

from db_migrator.models import DatabaseConfig, TableMeta


class BaseConnector(ABC):
    def __init__(self, config: DatabaseConfig) -> None:
        self.config = config

    def __enter__(self) -> BaseConnector:
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @abstractmethod
    def connect(self) -> None:
        """Mở kết nối hoặc kiểm tra sẵn sàng kết nối."""

    @abstractmethod
    def close(self) -> None:
        """Đóng kết nối."""

    @abstractmethod
    def introspect_table(self, table_name: str, schema: str | None = None) -> TableMeta:
        """Đọc metadata cột và khóa chính trực tiếp từ database."""

    @abstractmethod
    def build_create_table_sql(self, table_meta: TableMeta) -> str:
        """Sinh câu lệnh CREATE TABLE cho database đích."""

    @abstractmethod
    def table_exists(self, table_name: str, schema: str | None = None) -> bool:
        """Kiểm tra bảng đã tồn tại chưa."""

    @abstractmethod
    def drop_table(self, table_name: str, schema: str | None = None) -> None:
        """Xóa bảng nếu tồn tại."""

    @abstractmethod
    def create_table(self, table_meta: TableMeta) -> None:
        """Tạo bảng mới nếu chưa tồn tại."""

    @abstractmethod
    def truncate_table(self, table_name: str, schema: str | None = None) -> None:
        """Xóa sạch dữ liệu trong bảng đích."""

    @abstractmethod
    def count_rows(
        self,
        table_name: str,
        schema: str | None = None,
        where: str | None = None,
    ) -> int:
        """Đếm số dòng của bảng (có hỗ trợ điều kiện WHERE)."""

    @abstractmethod
    def stream_read(
        self,
        source_meta: TableMeta,
        batch_size: int,
        where: str | None = None,
        order_by: str | None = None,
    ) -> Iterator[list[tuple[Any, ...]]]:
        """Đọc dữ liệu theo từng batch để tiết kiệm bộ nhớ."""

    @abstractmethod
    def write_batches(
        self,
        target_meta: TableMeta,
        batches: Iterable[list[tuple[Any, ...]]],
        *,
        truncate_first: bool = False,
        keep_csv_dir: Path | None = None,
    ) -> int:
        """Ghi các batch dữ liệu vào bảng đích và trả về tổng số dòng đã ghi."""
