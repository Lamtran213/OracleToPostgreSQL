# Python Generic DB Migrator

Công cụ chuyển đổi dữ liệu tổng quát (**không fix cứng bảng, cột hay kết nối trong code**), hỗ trợ 4 chiều:
- **Oracle → PostgreSQL**
- **PostgreSQL → Oracle**
- **Oracle → Oracle**
- **PostgreSQL → PostgreSQL**

Mọi cấu hình kết nối, danh sách bảng, ánh xạ cột và tùy chọn đều đọc từ file bên ngoài (`config/*.yaml` + `.env`).

## Cấu trúc thư mục

```text
python-migrator/
├── config/
│   ├── .env.example                    # Mẫu biến môi trường / mật khẩu
│   ├── migration.yaml                  # File cấu hình mặc định
│   └── examples/                       # Cấu hình mẫu cho đủ 4 chiều
│       ├── oracle_to_postgres.yaml
│       ├── postgres_to_oracle.yaml
│       ├── oracle_to_oracle.yaml
│       └── postgres_to_postgres.yaml
├── src/db_migrator/
│   ├── cli.py                          # CLI entrypoint
│   ├── config/loader.py                # Đọc YAML/JSON + nội suy ${VAR:default} từ .env
│   ├── models/                         # Dataclass cấu hình & metadata động
│   ├── mapping/type_mapper.py          # Ánh xạ kiểu Oracle <-> Canonical <-> PostgreSQL
│   ├── connectors/                     # Interface & Connector cho Oracle / PostgreSQL
│   └── engine/runner.py                # Engine điều phối Source -> Target & đối chiếu
├── main.py                             # Chạy trực tiếp không cần pip install
├── pyproject.toml                      # Đóng gói chuẩn Python (pip install / wheel)
└── requirements.txt
```

## Cách chạy

1. Tạo file `.env` từ mẫu:
   ```powershell
   Copy-Item config\.env.example .env
   ```
   Điền thông tin kết nối thực tế vào `.env`.

2. Chạy thử kiểm tra metadata & DDL bảng đích (chưa ghi dữ liệu):
   ```powershell
   python main.py --config config/migration.yaml --env .env --dry-run
   ```

3. Chạy chuyển đổi theo từng chiều:
   ```powershell
   # Oracle -> PostgreSQL
   python main.py --config config/examples/oracle_to_postgres.yaml --env .env

   # PostgreSQL -> Oracle
   python main.py --config config/examples/postgres_to_oracle.yaml --env .env

   # Oracle -> Oracle
   python main.py --config config/examples/oracle_to_oracle.yaml --env .env

   # PostgreSQL -> PostgreSQL
   python main.py --config config/examples/postgres_to_postgres.yaml --env .env
   ```

4. Đóng gói mang sang máy khách hàng:
   ```powershell
   pip install .
   db-migrator --config /path/to/migration.yaml --env /path/to/.env
   ```
