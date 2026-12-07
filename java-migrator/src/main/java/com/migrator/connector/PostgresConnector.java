package com.migrator.connector;

import com.migrator.config.DatabaseConfig;
import com.migrator.mapping.TypeMapper;
import com.migrator.model.CanonicalType;
import com.migrator.model.ColumnMeta;
import com.migrator.model.TableMeta;

import java.math.BigDecimal;
import java.sql.Connection;
import java.sql.Date;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.sql.Timestamp;
import java.sql.Types;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

/**
 * PostgreSQL JDBC Connector (postgresql + reWriteBatchedInserts=true) hỗ trợ cả Source và Target.
 */
public class PostgresConnector implements DbConnector {

    private final DatabaseConfig config;
    private Connection connection;

    public PostgresConnector(DatabaseConfig config) {
        this.config = config;
    }

    @Override
    public void connect() throws SQLException {
        String jdbcUrl = String.format(
                "jdbc:postgresql://%s:%d/%s?reWriteBatchedInserts=true",
                config.host(), config.port(), config.database()
        );
        this.connection = DriverManager.getConnection(jdbcUrl, config.username(), config.password());
        this.connection.setAutoCommit(false);
    }

    @Override
    public void close() throws SQLException {
        if (connection != null && !connection.isClosed()) {
            connection.close();
        }
    }

    private static String quote(String ident) {
        return "\"" + ident.replace("\"", "\"\"") + "\"";
    }

    private static String qualified(String tableName, String schema) {
        String effSchema = (schema != null && !schema.isBlank()) ? schema : "public";
        return quote(effSchema) + "." + quote(tableName);
    }

    private record SchemaTable(String schema, String tableName) {
    }

    private SchemaTable resolveSchemaAndTable(String tableName, String schema) throws SQLException {
        String effSchema = (schema != null && !schema.isBlank())
                ? schema.trim()
                : (config.schema() != null && !config.schema().isBlank() ? config.schema().trim() : "public");

        List<String> candidates = new ArrayList<>();
        String lower = tableName.toLowerCase(Locale.ROOT);
        candidates.add(lower);
        if (!lower.equals(tableName)) {
            candidates.add(tableName);
        }

        String sql = "SELECT table_name FROM information_schema.tables WHERE table_schema = ? AND table_name = ?";
        for (String cand : candidates) {
            try (PreparedStatement ps = connection.prepareStatement(sql)) {
                ps.setString(1, effSchema);
                ps.setString(2, cand);
                try (ResultSet rs = ps.executeQuery()) {
                    if (rs.next()) {
                        return new SchemaTable(effSchema, rs.getString(1));
                    }
                }
            }
        }
        return new SchemaTable(effSchema, lower);
    }

    @Override
    public boolean tableExists(String tableName, String schema) throws SQLException {
        String effSchema = (schema != null && !schema.isBlank())
                ? schema.trim()
                : (config.schema() != null && !config.schema().isBlank() ? config.schema().trim() : "public");

        List<String> candidates = new ArrayList<>();
        String lower = tableName.toLowerCase(Locale.ROOT);
        candidates.add(lower);
        if (!lower.equals(tableName)) {
            candidates.add(tableName);
        }

        String sql = "SELECT 1 FROM information_schema.tables WHERE table_schema = ? AND table_name = ?";
        for (String cand : candidates) {
            try (PreparedStatement ps = connection.prepareStatement(sql)) {
                ps.setString(1, effSchema);
                ps.setString(2, cand);
                try (ResultSet rs = ps.executeQuery()) {
                    if (rs.next()) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    @Override
    public TableMeta introspectTable(String tableName, String schema) throws SQLException {
        SchemaTable resolved = resolveSchemaAndTable(tableName, schema);

        List<String> pkList = new ArrayList<>();
        String pkSql = """
                SELECT kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = ?
                  AND tc.table_name = ?
                  AND tc.constraint_type = 'PRIMARY KEY'
                ORDER BY kcu.ordinal_position
                """;
        try (PreparedStatement ps = connection.prepareStatement(pkSql)) {
            ps.setString(1, resolved.schema());
            ps.setString(2, resolved.tableName());
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    pkList.add(rs.getString(1));
                }
            }
        }
        Set<String> pkSet = new HashSet<>(pkList);

        String colSql = """
                SELECT column_name, data_type, udt_name,
                       character_maximum_length, numeric_precision, numeric_scale, is_nullable
                FROM information_schema.columns
                WHERE table_schema = ? AND table_name = ?
                ORDER BY ordinal_position
                """;
        List<ColumnMeta> columns = new ArrayList<>();
        try (PreparedStatement ps = connection.prepareStatement(colSql)) {
            ps.setString(1, resolved.schema());
            ps.setString(2, resolved.tableName());
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    String colName = rs.getString("column_name");
                    String dataType = rs.getString("data_type");
                    String udtName = rs.getString("udt_name");
                    Integer length = getNullableInt(rs, "character_maximum_length");
                    Integer precision = getNullableInt(rs, "numeric_precision");
                    Integer scale = getNullableInt(rs, "numeric_scale");
                    boolean nullable = "YES".equalsIgnoreCase(rs.getString("is_nullable"));

                    CanonicalType canonical = TypeMapper.postgresToCanonical(dataType, udtName, length, precision, scale);
                    columns.add(new ColumnMeta(
                            colName, dataType, canonical, length, precision, scale,
                            nullable, pkSet.contains(colName), null
                    ));
                }
            }
        }

        if (columns.isEmpty()) {
            throw new IllegalArgumentException(
                    "Không tìm thấy bảng '" + resolved.schema() + "." + tableName + "' trên PostgreSQL."
            );
        }

        return new TableMeta(resolved.tableName(), resolved.schema(), List.copyOf(columns), List.copyOf(pkList));
    }

    @Override
    public String buildCreateTableSql(TableMeta tableMeta) {
        List<String> lines = new ArrayList<>();
        for (ColumnMeta col : tableMeta.columns()) {
            String ddlType = TypeMapper.canonicalToPostgresDdl(col);
            String nullClause = col.nullable() ? "" : " NOT NULL";
            lines.add("    " + quote(col.name()) + " " + ddlType + nullClause);
        }
        if (!tableMeta.primaryKeys().isEmpty()) {
            String pkCols = tableMeta.primaryKeys().stream()
                    .map(PostgresConnector::quote)
                    .collect(Collectors.joining(", "));
            lines.add("    PRIMARY KEY (" + pkCols + ")");
        }
        return "CREATE TABLE IF NOT EXISTS " + qualified(tableMeta.name(), tableMeta.schema()) + " (\n"
                + String.join(",\n", lines) + "\n);";
    }

    @Override
    public void dropTable(String tableName, String schema) throws SQLException {
        SchemaTable resolved = resolveSchemaAndTable(tableName, schema);
        try (Statement st = connection.createStatement()) {
            st.execute("DROP TABLE IF EXISTS " + qualified(resolved.tableName(), resolved.schema()) + " CASCADE");
        }
        connection.commit();
    }

    @Override
    public void createTable(TableMeta tableMeta) throws SQLException {
        String effSchema = (tableMeta.schema() != null && !tableMeta.schema().isBlank())
                ? tableMeta.schema()
                : (config.schema() != null && !config.schema().isBlank() ? config.schema() : "public");
        try (Statement st = connection.createStatement()) {
            st.execute("CREATE SCHEMA IF NOT EXISTS " + quote(effSchema));
            st.execute(buildCreateTableSql(tableMeta));
        }
        connection.commit();
    }

    @Override
    public void truncateTable(String tableName, String schema) throws SQLException {
        SchemaTable resolved = resolveSchemaAndTable(tableName, schema);
        try (Statement st = connection.createStatement()) {
            st.execute("TRUNCATE TABLE " + qualified(resolved.tableName(), resolved.schema()));
        }
        connection.commit();
    }

    @Override
    public long countRows(String tableName, String schema, String where) throws SQLException {
        SchemaTable resolved = resolveSchemaAndTable(tableName, schema);
        StringBuilder sql = new StringBuilder("SELECT COUNT(*) FROM ")
                .append(qualified(resolved.tableName(), resolved.schema()));
        if (where != null && !where.isBlank()) {
            sql.append(" WHERE ").append(where);
        }
        try (Statement st = connection.createStatement(); ResultSet rs = st.executeQuery(sql.toString())) {
            rs.next();
            return rs.getLong(1);
        }
    }

    @Override
    public void streamRead(
            TableMeta sourceMeta,
            int batchSize,
            String where,
            String orderBy,
            BatchConsumer consumer
    ) throws SQLException {
        List<ColumnMeta> cols = sourceMeta.columns();
        String colsSql = cols.stream().map(c -> quote(c.name())).collect(Collectors.joining(", "));
        StringBuilder sql = new StringBuilder("SELECT ")
                .append(colsSql)
                .append(" FROM ")
                .append(qualified(sourceMeta.name(), sourceMeta.schema()));
        if (where != null && !where.isBlank()) {
            sql.append(" WHERE ").append(where);
        }
        if (orderBy != null && !orderBy.isBlank()) {
            sql.append(" ORDER BY ").append(orderBy);
        }

        try (PreparedStatement ps = connection.prepareStatement(sql.toString())) {
            ps.setFetchSize(batchSize);
            try (ResultSet rs = ps.executeQuery()) {
                List<Object[]> batch = new ArrayList<>(batchSize);
                while (rs.next()) {
                    Object[] row = new Object[cols.size()];
                    for (int i = 0; i < cols.size(); i++) {
                        row[i] = readPostgresCell(rs, i + 1, cols.get(i));
                    }
                    batch.add(row);
                    if (batch.size() >= batchSize) {
                        consumer.accept(batch);
                        batch = new ArrayList<>(batchSize);
                    }
                }
                if (!batch.isEmpty()) {
                    consumer.accept(batch);
                }
            }
        }
    }

    private static Object readPostgresCell(ResultSet rs, int index, ColumnMeta col) throws SQLException {
        return switch (col.canonicalType()) {
            case TIMESTAMPTZ -> rs.getObject(index, OffsetDateTime.class);
            case TIMESTAMP -> rs.getObject(index, LocalDateTime.class);
            case DATE -> rs.getObject(index, LocalDate.class);
            case BOOLEAN -> rs.getObject(index, Boolean.class);
            case DECIMAL -> rs.getBigDecimal(index);
            case SMALLINT, INTEGER -> {
                Object obj = rs.getObject(index);
                yield obj == null ? null : ((Number) obj).intValue();
            }
            case BIGINT -> {
                Object obj = rs.getObject(index);
                yield obj == null ? null : ((Number) obj).longValue();
            }
            case FLOAT -> {
                Object obj = rs.getObject(index);
                yield obj == null ? null : ((Number) obj).floatValue();
            }
            case DOUBLE -> {
                Object obj = rs.getObject(index);
                yield obj == null ? null : ((Number) obj).doubleValue();
            }
            case BINARY -> rs.getBytes(index);
            default -> rs.getString(index);
        };
    }

    @Override
    public BatchWriter openBatchWriter(TableMeta targetMeta, boolean truncateFirst) throws SQLException {
        String fullName = qualified(targetMeta.name(), targetMeta.schema());
        if (truncateFirst) {
            try (Statement st = connection.createStatement()) {
                st.execute("TRUNCATE TABLE " + fullName);
            }
        }

        String colsSql = targetMeta.columns().stream()
                .map(c -> quote(c.name()))
                .collect(Collectors.joining(", "));
        String placeholders = targetMeta.columns().stream()
                .map(c -> "?")
                .collect(Collectors.joining(", "));
        String insertSql = "INSERT INTO " + fullName + " (" + colsSql + ") VALUES (" + placeholders + ")";

        PreparedStatement ps = connection.prepareStatement(insertSql);
        List<ColumnMeta> cols = targetMeta.columns();

        return new BatchWriter() {
            private long totalWritten = 0;

            @Override
            public void writeBatch(List<Object[]> batch) throws SQLException {
                for (Object[] row : batch) {
                    for (int i = 0; i < cols.size(); i++) {
                        bindPostgresParam(ps, i + 1, row[i], cols.get(i));
                    }
                    ps.addBatch();
                }
                ps.executeBatch();
                totalWritten += batch.size();
            }

            @Override
            public long finish() throws SQLException {
                connection.commit();
                return totalWritten;
            }

            @Override
            public void close() throws SQLException {
                ps.close();
            }
        };
    }

    private static void bindPostgresParam(PreparedStatement ps, int idx, Object value, ColumnMeta col) throws SQLException {
        if (value == null) {
            ps.setNull(idx, toJdbcNullType(col.canonicalType()));
            return;
        }
        switch (col.canonicalType()) {
            case BOOLEAN -> {
                boolean b;
                if (value instanceof Boolean boolVal) {
                    b = boolVal;
                } else if (value instanceof Number n) {
                    b = n.intValue() != 0;
                } else {
                    String s = value.toString().trim().toLowerCase(Locale.ROOT);
                    b = s.equals("true") || s.equals("t") || s.equals("1") || s.equals("yes");
                }
                ps.setBoolean(idx, b);
            }
            case SMALLINT -> ps.setShort(idx, toNumber(value).shortValue());
            case INTEGER -> ps.setInt(idx, toNumber(value).intValue());
            case BIGINT -> ps.setLong(idx, toNumber(value).longValue());
            case DECIMAL -> ps.setBigDecimal(idx, value instanceof BigDecimal bd ? bd : new BigDecimal(value.toString()));
            case FLOAT -> ps.setFloat(idx, toNumber(value).floatValue());
            case DOUBLE -> ps.setDouble(idx, toNumber(value).doubleValue());
            case DATE -> {
                if (value instanceof LocalDate ld) {
                    ps.setDate(idx, Date.valueOf(ld));
                } else if (value instanceof LocalDateTime ldt) {
                    ps.setDate(idx, Date.valueOf(ldt.toLocalDate()));
                } else {
                    ps.setDate(idx, Date.valueOf(LocalDate.parse(value.toString().substring(0, 10))));
                }
            }
            case TIMESTAMP -> {
                if (value instanceof LocalDateTime ldt) {
                    ps.setTimestamp(idx, Timestamp.valueOf(ldt));
                } else if (value instanceof LocalDate ld) {
                    ps.setTimestamp(idx, Timestamp.valueOf(ld.atStartOfDay()));
                } else if (value instanceof OffsetDateTime odt) {
                    ps.setTimestamp(idx, Timestamp.valueOf(odt.toLocalDateTime()));
                } else {
                    ps.setTimestamp(idx, Timestamp.valueOf(LocalDateTime.parse(value.toString())));
                }
            }
            case TIMESTAMPTZ -> {
                OffsetDateTime odt;
                if (value instanceof OffsetDateTime o) {
                    odt = o;
                } else if (value instanceof LocalDateTime ldt) {
                    odt = ldt.atOffset(ZoneOffset.UTC);
                } else {
                    odt = OffsetDateTime.parse(value.toString());
                }
                ps.setObject(idx, odt);
            }
            case BINARY -> ps.setBytes(idx, (byte[]) value);
            case JSON -> ps.setObject(idx, value.toString(), Types.OTHER);
            case UUID -> ps.setObject(idx, UUID.fromString(value.toString()));
            default -> ps.setString(idx, value.toString());
        }
    }

    private static int toJdbcNullType(CanonicalType type) {
        return switch (type) {
            case SMALLINT -> Types.SMALLINT;
            case INTEGER -> Types.INTEGER;
            case BIGINT -> Types.BIGINT;
            case DECIMAL -> Types.NUMERIC;
            case FLOAT -> Types.REAL;
            case DOUBLE -> Types.DOUBLE;
            case BOOLEAN -> Types.BOOLEAN;
            case DATE -> Types.DATE;
            case TIMESTAMP -> Types.TIMESTAMP;
            case TIMESTAMPTZ -> Types.TIMESTAMP_WITH_TIMEZONE;
            case BINARY -> Types.BINARY;
            case JSON, UUID -> Types.OTHER;
            default -> Types.VARCHAR;
        };
    }

    private static Number toNumber(Object value) {
        if (value instanceof Number n) return n;
        if (value instanceof Boolean b) return b ? 1 : 0;
        return new BigDecimal(value.toString());
    }

    private static Integer getNullableInt(ResultSet rs, String col) throws SQLException {
        Object obj = rs.getObject(col);
        return obj == null ? null : ((Number) obj).intValue();
    }
}
