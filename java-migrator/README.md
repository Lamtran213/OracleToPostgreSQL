# Java Generic DB Migrator (Java 21 + Maven)

Phiên bản Java tương đương 1-1 với `python-migrator`, sử dụng **chung định dạng cấu hình YAML & `.env`**, đóng gói thành **1 file Fat JAR duy nhất** để triển khai nhanh sang máy khách hàng.

Hỗ trợ đủ 4 chiều:
- **Oracle → PostgreSQL**
- **PostgreSQL → Oracle**
- **Oracle → Oracle**
- **PostgreSQL → PostgreSQL**

## Cấu trúc thư mục

```text
java-migrator/
├── pom.xml                             # Maven + maven-shade-plugin (đóng gói Fat JAR)
├── config/                             # File cấu hình ngoài (dùng chung định dạng với Python)
│   ├── .env.example
│   ├── migration.yaml
│   └── examples/
│       ├── oracle_to_postgres.yaml
│       ├── postgres_to_oracle.yaml
│       ├── oracle_to_oracle.yaml
│       └── postgres_to_postgres.yaml
└── src/main/java/com/migrator/
    ├── Main.java                       # CLI entrypoint
    ├── config/                         # ConfigLoader (YAML + .env interpolation) & models
    ├── model/                          # CanonicalType, ColumnMeta, TableMeta (metadata động)
    ├── mapping/TypeMapper.java         # Ánh xạ kiểu Oracle <-> Canonical <-> PostgreSQL
    ├── connector/                      # DbConnector, ConnectorFactory, OracleConnector, PostgresConnector
    └── engine/MigrationEngine.java     # Engine chuyển đổi batch & đối chiếu số dòng
```

## Build bản đóng gói (Fat JAR)

Dự án đã tích hợp sẵn **Maven Wrapper** (`mvnw.cmd` / `mvnw`) nên không cần cài sẵn Maven vào `PATH`:

```powershell
# Windows (PowerShell / CMD)
.\mvnw.cmd clean package -DskipTests

# Linux / macOS
./mvnw clean package -DskipTests
```
Sản phẩm đầu ra: `target/db-migrator-1.0.0.jar` (đã gộp sẵn JDBC driver Oracle `ojdbc11`, PostgreSQL JDBC, Jackson YAML và Dotenv). Lưu ý dùng file `db-migrator-1.0.0.jar`, **không** dùng file `original-db-migrator-1.0.0.jar` (file `original-*` chưa gộp thư viện phụ thuộc).

## Triển khai & chạy trên máy khách hàng

Chỉ cần copy 3 thứ sang máy khách hàng (chỉ yêu cầu cài Java 21):
1. `db-migrator-1.0.0.jar`
2. `config/migration.yaml` (chỉnh danh sách bảng & nguồn/đích theo khách hàng)
3. `.env` (chỉnh host/user/password theo khách hàng)

Chạy:
```powershell
# Kiểm tra trước metadata & DDL (không ghi dữ liệu)
java -jar target/db-migrator-1.0.0.jar --config config/migration.yaml --env .env --dry-run

# Oracle -> PostgreSQL
java -jar target/db-migrator-1.0.0.jar --config config/examples/oracle_to_postgres.yaml --env .env

# PostgreSQL -> Oracle
java -jar target/db-migrator-1.0.0.jar --config config/examples/postgres_to_oracle.yaml --env .env

# Oracle -> Oracle
java -jar target/db-migrator-1.0.0.jar --config config/examples/oracle_to_oracle.yaml --env .env

# PostgreSQL -> PostgreSQL
java -jar target/db-migrator-1.0.0.jar --config config/examples/postgres_to_postgres.yaml --env .env
```
