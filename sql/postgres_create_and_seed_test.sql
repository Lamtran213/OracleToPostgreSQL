-- =============================================================================
-- Script tạo bảng mẫu & sinh 100 dòng dữ liệu test trên POSTGRESQL
-- Cách chạy:
--   - DBeaver: Mở file -> chọn connection PostgreSQL -> Alt+X (Execute Script)
--   - psql:    psql -h localhost -p 5432 -U postgres -d postgres -f sql/postgres_create_and_seed_test.sql
-- =============================================================================

DROP TABLE IF EXISTS employees;

CREATE TABLE employees (
    id          BIGINT          PRIMARY KEY,
    full_name   VARCHAR(100)    NOT NULL,
    email       VARCHAR(150)    NOT NULL UNIQUE,
    department  VARCHAR(50)     NOT NULL,
    salary      NUMERIC(12, 2)  NOT NULL,
    is_active   BOOLEAN         NOT NULL DEFAULT TRUE,
    hired_date  DATE            NOT NULL DEFAULT CURRENT_DATE,
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

INSERT INTO employees (
    id, full_name, email, department, salary, is_active, hired_date, created_at
)
SELECT
    i AS id,
    (ARRAY['Nguyễn','Trần','Lê','Phạm','Hoàng','Huỳnh','Phan','Vũ','Đặng','Bùi'])[((i - 1) % 10) + 1]
      || ' ' ||
    (ARRAY['Văn','Thị','Minh','Hoàng','Gia','Quốc','Thanh','Ngọc'])[(((i * 3) - 1) % 8) + 1]
      || ' ' ||
    (ARRAY['An','Bình','Châu','Dũng','Hà','Hùng','Khánh','Linh','Nam','Phương','Quân','Trang'])[(((i * 5) - 1) % 12) + 1]
      AS full_name,
    'employee' || LPAD(i::text, 3, '0') || '@example.com' AS email,
    (ARRAY['Engineering','Data','Product','Design','Finance','HR','Operations'])[((i - 1) % 7) + 1] AS department,
    ((10000 + ((i * 731) % 35000)) * 1000)::numeric(12, 2) AS salary,
    (i % 7 <> 0) AS is_active,
    (DATE '2025-01-01' + ((i * 3) % 365)) AS hired_date,
    (TIMESTAMPTZ '2026-01-01 08:00:00+07' + (i * INTERVAL '6 hours')) AS created_at
FROM generate_series(1, 100) AS s(i);

-- Kiểm tra nhanh kết quả
SELECT COUNT(*) AS total_rows FROM employees;
SELECT * FROM employees ORDER BY id LIMIT 10;
