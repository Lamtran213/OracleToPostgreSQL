# Generic DB Migrator (Python & Java)

Bộ công cụ chuyển đổi dữ liệu tổng quát (**không fix cứng bảng, cột hay kết nối trong code**), hỗ trợ chuyển đổi 2 chiều và cùng loại DB:
- **Oracle → PostgreSQL**
- **PostgreSQL → Oracle**
- **Oracle → Oracle**
- **PostgreSQL → PostgreSQL**

## Cấu trúc thư mục

```text
OracleToPostgreSQL/
├── sql/                                # Script SQL tạo dữ liệu test & kiểm tra (chạy bằng SQL Developer / DBeaver)
│   ├── oracle_create_and_seed_test.sql
│   ├── postgres_create_and_seed_test.sql
│   └── verify_queries.sql
├── python-migrator/                    # Bản Python (đọc YAML + .env, tự động đọc metadata bảng bất kỳ)
└── java-migrator/                      # Bản Java 21 + Maven (đóng gói Fat JAR mang sang khách hàng chạy ngay)
```

## Quy trình sử dụng chuẩn

### Bước 1: Tạo dữ liệu test trên Oracle (SQL Developer / DBeaver)
Mở file `sql/oracle_create_and_seed_test.sql` trong **Oracle SQL Developer** (nhấn `F5`) hoặc **DBeaver** (`Alt+X`) để tạo bảng `EMPLOYEES` và 100 dòng dữ liệu mẫu.

### Bước 2: Cấu hình file bên ngoài (không sửa code)
- Chỉnh `.env` (copy từ `config/.env.example`) với thông tin kết nối Oracle / PostgreSQL.
- Chỉnh `config/migration.yaml` (hoặc chọn 1 trong 4 mẫu ở `config/examples/`) để khai báo `source`, `target` và danh sách `tables` cần chuyển (có thể chạy 1 hoặc nhiều bảng bất kỳ).

### Bước 3: Chạy bản Python hoặc bản Java

**Bản Python (`python-migrator/`):**
```powershell
cd python-migrator
python main.py --config config/examples/oracle_to_postgres.yaml --env ../.env
```

**Bản Java (`java-migrator/`):**
```powershell
cd java-migrator
java -jar target/db-migrator-1.0.0.jar --config config/examples/oracle_to_postgres.yaml --env ../.env
```

Xem chi tiết hướng dẫn đóng gói và triển khai khách hàng tại `python-migrator/README.md` và `java-migrator/README.md`.
