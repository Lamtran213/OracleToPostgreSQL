-- =============================================================================
-- Script tạo bảng mẫu & sinh 100 dòng dữ liệu test trên ORACLE
-- Cách chạy:
--   - Oracle SQL Developer: Mở file -> nhấn F5 (Run Script)
--   - DBeaver: Mở file -> chọn connection Oracle (FREEPDB1) -> Alt+X (Execute Script)
-- =============================================================================

-- 1. Xóa bảng cũ nếu đã tồn tại (tương thích mọi phiên bản Oracle 11g -> 26ai)
BEGIN
    EXECUTE IMMEDIATE 'DROP TABLE employees CASCADE CONSTRAINTS';
EXCEPTION
    WHEN OTHERS THEN
        IF SQLCODE != -942 THEN
            RAISE;
        END IF;
END;
/

-- 2. Tạo bảng test đơn giản với nhiều kiểu dữ liệu phổ biến
CREATE TABLE employees (
    id          NUMBER(19)                  PRIMARY KEY,
    full_name   VARCHAR2(100 CHAR)          NOT NULL,
    email       VARCHAR2(150 CHAR)          NOT NULL UNIQUE,
    department  VARCHAR2(50 CHAR)           NOT NULL,
    salary      NUMBER(12, 2)               NOT NULL,
    is_active   NUMBER(1)     DEFAULT 1     NOT NULL,
    hired_date  DATE          DEFAULT SYSDATE NOT NULL,
    created_at  TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL
);

-- 3. Sinh 100 dòng dữ liệu mẫu bằng PL/SQL
DECLARE
    TYPE t_str_arr IS TABLE OF VARCHAR2(50 CHAR);
    v_last_names   t_str_arr := t_str_arr('Nguyễn', 'Trần', 'Lê', 'Phạm', 'Hoàng', 'Huỳnh', 'Phan', 'Vũ', 'Đặng', 'Bùi');
    v_middle_names t_str_arr := t_str_arr('Văn', 'Thị', 'Minh', 'Hoàng', 'Gia', 'Quốc', 'Thanh', 'Ngọc');
    v_first_names  t_str_arr := t_str_arr('An', 'Bình', 'Châu', 'Dũng', 'Hà', 'Hùng', 'Khánh', 'Linh', 'Nam', 'Phương', 'Quân', 'Trang');
    v_departments  t_str_arr := t_str_arr('Engineering', 'Data', 'Product', 'Design', 'Finance', 'HR', 'Operations');

    v_full_name    VARCHAR2(100 CHAR);
    v_department   VARCHAR2(50 CHAR);
    v_salary       NUMBER(12, 2);
    v_is_active    NUMBER(1);
    v_base_ts      TIMESTAMP WITH TIME ZONE := TIMESTAMP '2026-01-01 08:00:00 +07:00';
BEGIN
    FOR i IN 1..100 LOOP
        v_full_name := v_last_names(MOD(i - 1, v_last_names.COUNT) + 1) || ' ' ||
                       v_middle_names(MOD(i * 3 - 1, v_middle_names.COUNT) + 1) || ' ' ||
                       v_first_names(MOD(i * 5 - 1, v_first_names.COUNT) + 1);
        v_department := v_departments(MOD(i - 1, v_departments.COUNT) + 1);
        v_salary     := (10000 + MOD(i * 731, 35000)) * 1000;
        v_is_active  := CASE WHEN MOD(i, 7) = 0 THEN 0 ELSE 1 END;

        INSERT INTO employees (
            id, full_name, email, department, salary, is_active, hired_date, created_at
        ) VALUES (
            i,
            v_full_name,
            'employee' || LPAD(i, 3, '0') || '@example.com',
            v_department,
            v_salary,
            v_is_active,
            DATE '2025-01-01' + MOD(i * 3, 365),
            v_base_ts + NUMTODSINTERVAL(i * 6, 'HOUR')
        );
    END LOOP;

    COMMIT;
END;
/

-- 4. Kiểm tra nhanh kết quả sau khi chạy
SELECT COUNT(*) AS total_rows FROM employees;

SELECT id, full_name, email, department, salary, is_active, hired_date, created_at
FROM employees
ORDER BY id
FETCH FIRST 10 ROWS ONLY;
