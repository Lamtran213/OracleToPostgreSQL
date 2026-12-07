-- =============================================================================
-- Các câu SQL kiểm tra bảng và đối chiếu dữ liệu (Oracle & PostgreSQL)
-- =============================================================================

-- ==================== ORACLE (SQL Developer / DBeaver) ====================
-- Xem danh sách bảng của user hiện tại
SELECT table_name FROM user_tables ORDER BY table_name;

-- Xem cấu trúc cột bảng EMPLOYEES
SELECT column_name, data_type, data_length, data_precision, data_scale, nullable
FROM user_tab_columns
WHERE table_name = 'EMPLOYEES'
ORDER BY column_id;

-- Đếm dòng & đối chiếu tổng hợp theo phòng ban
SELECT COUNT(*) AS total_rows FROM employees;
SELECT department, COUNT(*) AS cnt, SUM(salary) AS total_salary
FROM employees
GROUP BY department
ORDER BY department;


-- ==================== POSTGRESQL (DBeaver / psql) ====================
-- Xem danh sách bảng trong schema public
SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;

-- Xem cấu trúc cột bảng employees
SELECT column_name, data_type, character_maximum_length, numeric_precision, numeric_scale, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'employees'
ORDER BY ordinal_position;

-- Đếm dòng & đối chiếu tổng hợp theo phòng ban
SELECT COUNT(*) AS total_rows FROM employees;
SELECT department, COUNT(*) AS cnt, SUM(salary) AS total_salary
FROM employees
GROUP BY department
ORDER BY department;
