"""Cấu hình và hàm kết nối tới Oracle (Docker) và PostgreSQL (psql)."""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import oracledb  # pyright: ignore[reportMissingImports]
from dotenv import load_dotenv  # pyright: ignore[reportMissingImports]


@dataclass(frozen=True)
class OracleConfig:
    host: str
    port: int
    service: str
    user: str
    password: str

    @property
    def dsn(self) -> str:
        return f"{self.host}:{self.port}/{self.service}"


@dataclass(frozen=True)
class PostgresConfig:
    host: str
    port: int
    database: str
    user: str
    password: str
    psql_path: str


def _env(key: str, default: str) -> str:
    """Lấy biến môi trường; trả về default nếu chưa đặt hoặc để trống."""
    value = os.getenv(key, "").strip()
    return value if value else default


def load_configs(*, need_postgres: bool = True) -> tuple[OracleConfig, PostgresConfig]:
    """Đọc thông tin kết nối từ .env / biến môi trường (hỏi mật khẩu nếu chưa đặt)."""
    load_dotenv()

    oracle_user = _env("ORACLE_USER", "system")
    oracle_password = os.getenv("ORACLE_PASSWORD", "")
    if not oracle_password:
        oracle_password = getpass.getpass(
            f"Nhập mật khẩu Oracle cho user '{oracle_user}': "
        )

    oracle_cfg = OracleConfig(
        host=_env("ORACLE_HOST", "localhost"),
        port=int(_env("ORACLE_PORT", "1521")),
        service=_env("ORACLE_SERVICE", "FREEPDB1"),
        user=oracle_user,
        password=oracle_password,
    )

    pg_user = _env("PG_USER", "postgres")
    pg_password = os.getenv("PG_PASSWORD", "")
    if need_postgres and not pg_password:
        pg_password = getpass.getpass(
            f"Nhập mật khẩu PostgreSQL cho user '{pg_user}' (để trống nếu không cần mật khẩu): "
        )

    pg_cfg = PostgresConfig(
        host=_env("PG_HOST", "localhost"),
        port=int(_env("PG_PORT", "5432")),
        database=_env("PG_DATABASE", "postgres"),
        user=pg_user,
        password=pg_password,
        psql_path=_env("PSQL_PATH", "psql"),
    )

    return oracle_cfg, pg_cfg


def connect_oracle(cfg: OracleConfig) -> oracledb.Connection:
    """Kết nối Oracle chạy trong Docker bằng python-oracledb (thin mode)."""
    print(f"[Oracle] Đang kết nối tới {cfg.user}@{cfg.dsn} ...")
    return oracledb.connect(user=cfg.user, password=cfg.password, dsn=cfg.dsn)


def run_psql(
    pg_cfg: PostgresConfig,
    sql_script: str,
    *,
    single_transaction: bool = False,
    tuples_only: bool = False,
) -> str:
    """Thực thi SQL bằng tiện ích dòng lệnh `psql`."""
    psql_exe = shutil.which(pg_cfg.psql_path) or (
        pg_cfg.psql_path if Path(pg_cfg.psql_path).exists() else None
    )
    if not psql_exe:
        raise FileNotFoundError(
            f"Không tìm thấy '{pg_cfg.psql_path}'. Hãy kiểm tra PATH hoặc biến PSQL_PATH."
        )

    cmd = [
        psql_exe,
        "-X",  # Bỏ qua .psqlrc của máy để tránh ảnh hưởng output
        "-w",  # Không tự hỏi mật khẩu trên stdin (đã truyền qua PGPASSWORD)
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        pg_cfg.host,
        "-p",
        str(pg_cfg.port),
        "-U",
        pg_cfg.user,
        "-d",
        pg_cfg.database,
    ]
    if single_transaction:
        cmd.append("--single-transaction")
    if tuples_only:
        cmd.extend(["-t", "-A"])

    env = os.environ.copy()
    env["PGCLIENTENCODING"] = "UTF8"
    if pg_cfg.password:
        env["PGPASSWORD"] = pg_cfg.password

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
        err_msg = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            f"Lỗi khi chạy psql (exit code {result.returncode}):\n{err_msg}"
        )

    return result.stdout.strip()
