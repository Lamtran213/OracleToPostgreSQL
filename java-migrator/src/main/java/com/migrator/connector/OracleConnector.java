package com.migrator.connector;

import com.migrator.config.DatabaseConfig;
import com.migrator.mapping.TypeMapper;
import com.migrator.model.CanonicalType;
import com.migrator.model.ColumnMeta;
import com.migrator.model.TableMeta;

import java.math.BigDecimal;
import java.sql.Clob;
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
import java.util.stream.Collectors;

/**
 * Oracle JDBC Connector (ojdbc11) hỗ trợ cả đọc nguồn và ghi đích theo batch.
 */
public class OracleConnector implements DbConnector {

    private final DatabaseConfig config;
    private Connection connection;

    public OracleConnector(DatabaseConfig config) {
        this.config = config;
    }

    @Override
    public void connect() throws SQLException {
        String jdbcUrl = String.format(
                "jdbc:oracle:thin:@//%s:%d/%s",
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
        return (schema != null && !schema.isBlank())
                ? quote(schema) + "." + quote(tableName)
                : quote(tableName);
    }

    private record OwnerTable(String owner, String tableName) {
    }

    private OwnerTable resolveOwnerAndTable(String tableName, String schema) throws SQLException {
        String rawOwner = (schema != null && !schema.isBlank()) ? schema : config.schema();
        String ownerUpper = (rawOwner != null && !rawOwner.isBlank())
                ? rawOwner.trim().toUpperCase(Locale.ROOT)
                : null;

        List<String> candidates = new ArrayList<>();
        String upper = tableName.toUpperCase(Locale.ROOT);
        candidates.add(upper);
        if (!upper.equals(tableName)) {
            candidates.add(tableName);
        }

        for (String cand : candidates) {
            String sql = ownerUpper != null
                    ? "SELECT table_name FROM all_tables WHERE owner = ? AND table_name = ?"
                    : "SELECT table_name FROM user_tables WHERE table_name = ?";
            try (PreparedStatement ps = connection.prepareStatement(sql)) {
                if (ownerUpper != null) {
                    ps.setString(1, ownerUpper);
                    ps.setString(2, cand);
                } else {
                    ps.setString(1, cand);
                }
                try (ResultSet rs = ps.executeQuery()) {
                    if (rs.next()) {
                        return new OwnerTable(ownerUpper, rs.getString(1));
                    }
                }
            }
        }
        return new OwnerTable(ownerUpper, upper);
    }

    @Override
    public boolean tableExists(String tableName, String schema) throws SQLException {
        String rawOwner = (schema != null && !schema.isBlank()) ? schema : config.schema();
        String ownerUpper = (rawOwner != null && !rawOwner.isBlank())
                ? rawOwner.trim().toUpperCase(Locale.ROOT)
                : null;

        List<String> candidates = new ArrayList<>();
        String upper = tableName.toUpperCase(Locale.ROOT);
        candidates.add(upper);
        if (!upper.equals(tableName)) {
            candidates.add(tableName);
        }

        for (String cand : candidates) {
            String sql = ownerUpper != null
                    ? "SELECT 1 FROM all_tables WHERE owner = ? AND table_name = ?"
                    : "SELECT 1 FROM user_tables WHERE table_name = ?";
            try (PreparedStatement ps = connection.prepareStatement(sql)) {
                if (ownerUpper != null) {
                    ps.setString(1, ownerUpper);
                    ps.setString(2, cand);
                } else {
                    ps.setString(1, cand);
                }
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
        OwnerTable resolved = resolveOwnerAndTable(tableName, schema);

        List<String> pkList = new ArrayList<>();
        String pkSql = resolved.owner() != null
                ? """
                  SELECT acc.column_name
                  FROM all_constraints ac
                  JOIN all_cons_columns acc
                    ON ac.owner = acc.owner AND ac.constraint_name = acc.constraint_name
                  WHERE ac.owner = ? AND ac.table_name = ? AND ac.constraint_type = 'P'
                  ORDER BY acc.position
                  """
                : """
                  SELECT ucc.column_name
                  FROM user_constraints uc
                  JOIN user_cons_columns ucc
                    ON uc.constraint_name = ucc.constraint_name
                  WHERE uc.table_name = ? AND uc.constraint_type = 'P'
                  ORDER BY ucc.position
                  """;

        try (PreparedStatement ps = connection.prepareStatement(pkSql)) {
            if (resolved.owner() != null) {
                ps.setString(1, resolved.owner());
                ps.setString(2, resolved.tableName());
            } else {
                ps.setString(1, resolved.tableName());
            }
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    pkList.add(rs.getString(1));
                }
            }
        }
        Set<String> pkSet = new HashSet<>(pkList);

        String colSql = resolved.owner() != null
                ? """
                  SELECT column_name, data_type, char_length, data_length,
                         data_precision, data_scale, nullable
                  FROM all_tab_columns
                  WHERE owner = ? AND table_name = ?
                  ORDER BY column_id
                  """
                : """
                  SELECT column_name, data_type, char_length, data_length,
                         data_precision, data_scale, nullable
                  FROM user_tab_columns
                  WHERE table_name = ?
                  ORDER BY column_id
                  """;

        List<ColumnMeta> columns = new ArrayList<>();
        try (PreparedStatement ps = connection.prepareStatement(colSql)) {
            if (resolved.owner() != null) {
                ps.setString(1, resolved.owner());
                ps.setString(2, resolved.tableName());
            } else {
                ps.setString(1, resolved.tableName());
            }
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    String colName = rs.getString("column_name");
                    String dataType = rs.getString("data_type").toUpperCase(Locale.ROOT);
                    Integer charLen = getNullableInt(rs, "char_length");
                    Integer dataLen = getNullableInt(rs, "data_length");
                    Integer precision = getNullableInt(rs, "data_precision");
                    Integer scale = getNullableInt(rs, "data_scale");
                    boolean nullable = "Y".equalsIgnoreCase(rs.getString("nullable"));

                    boolean isCharType = dataType.equals("VARCHAR2") || dataType.equals("NVARCHAR2")
                            || dataType.equals("CHAR") || dataType.equals("NCHAR") || dataType.equals("VARCHAR");
                    Integer effLen = (isCharType && charLen != null && charLen > 0) ? charLen : dataLen;

                    CanonicalType canonical = TypeMapper.oracleToCanonical(dataType, effLen, precision, scale);
                    columns.add(new ColumnMeta(
                            colName, dataType, canonical, effLen, precision, scale,
                            nullable, pkSet.contains(colName), null
                    ));
                }
            }
        }

        if (columns.isEmpty()) {
            String full = resolved.owner() != null ? resolved.owner() + "." + tableName : tableName;
            throw new IllegalArgumentException("Không tìm thấy bảng '" + full + "' trên Oracle.");
        }

        return new TableMeta(resolved.tableName(), resolved.owner(), List.copyOf(columns), List.copyOf(pkList));
    }

    @Override
    public String buildCreateTableSql(TableMeta tableMeta) {
        List<String> lines = new ArrayList<>();
        for (ColumnMeta col : tableMeta.columns()) {
            String ddlType = TypeMapper.canonicalToOracleDdl(col);
            String nullClause = col.nullable() ? "" : " NOT NULL";
            lines.add("    " + quote(col.name()) + " " + ddlType + nullClause);
        }
        if (!tableMeta.primaryKeys().isEmpty()) {
            String pkCols = tableMeta.primaryKeys().stream()
                    .map(OracleConnector::quote)
                    .collect(Collectors.joining(", "));
            lines.add("    PRIMARY KEY (" + pkCols + ")");
        }
        return "CREATE TABLE " + qualified(tableMeta.name(), tableMeta.schema()) + " (\n"
                + String.join(",\n", lines) + "\n)";
    }

    @Override
    public void dropTable(String tableName, String schema) throws SQLException {
        OwnerTable resolved = resolveOwnerAndTable(tableName, schema);
        try (Statement st = connection.createStatement()) {
            st.execute("DROP TABLE " + qualified(resolved.tableName(), resolved.owner()) + " CASCADE CONSTRAINTS");
        } catch (SQLException ex) {
            if (ex.getErrorCode() != 942) {
                throw ex;
            }
        }
    }

    @Override
    public void createTable(TableMeta tableMeta) throws SQLException {
        try (Statement st = connection.createStatement()) {
            st.execute(buildCreateTableSql(tableMeta));
        } catch (SQLException ex) {
            if (ex.getErrorCode() != 955) {
                throw ex;
            }
        }
    }

    @Override
    public void truncateTable(String tableName, String schema) throws SQLException {
        OwnerTable resolved = resolveOwnerAndTable(tableName, schema);
        try (Statement st = connection.createStatement()) {
            st.execute("TRUNCATE TABLE " + qualified(resolved.tableName(), resolved.owner()));
        }
    }

    @Override
    public long countRows(String tableName, String schema, String where) throws SQLException {
        OwnerTable resolved = resolveOwnerAndTable(tableName, schema);
        StringBuilder sql = new StringBuilder("SELECT COUNT(*) FROM ")
                .append(qualified(resolved.tableName(), resolved.owner()));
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
        List<String> exprs = new ArrayList<>(cols.size());
        for (ColumnMeta col : cols) {
            String q = quote(col.name());
            if (col.canonicalType() == CanonicalType.TIMESTAMPTZ) {
                exprs.add("TO_CHAR(" + q + ", 'YYYY-MM-DD\"T\"HH24:MI:SS.FF6TZH:TZM')");
            } else {
                exprs.add(q);
            }
        }

        StringBuilder sql = new StringBuilder("SELECT ")
                .append(String.join(", ", exprs))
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
                        row[i] = readOracleCell(rs, i + 1, cols.get(i));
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

    private static Object readOracleCell(ResultSet rs, int index, ColumnMeta col) throws SQLException {
        return switch (col.canonicalType()) {
            case TIMESTAMPTZ -> {
                String iso = rs.getString(index);
                yield iso == null ? null : OffsetDateTime.parse(iso);
            }
            case TIMESTAMP -> {
                Timestamp ts = rs.getTimestamp(index);
                yield ts == null ? null : ts.toLocalDateTime();
            }
            case DATE -> {
                Date d = rs.getDate(index);
                yield d == null ? null : d.toLocalDate();
            }
            case DECIMAL -> rs.getBigDecimal(index);
            case SMALLINT, INTEGER -> {
                BigDecimal bd = rs.getBigDecimal(index);
                yield bd == null ? null : bd.intValueExact();
            }
            case BIGINT -> {
                BigDecimal bd = rs.getBigDecimal(index);
                yield bd == null ? null : bd.longValueExact();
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
            case BOOLEAN -> {
                Object obj = rs.getObject(index);
                if (obj == null) yield null;
                if (obj instanceof Boolean b) yield b;
                yield ((Number) obj).intValue() != 0;
            }
            default -> {
                Object obj = rs.getObject(index);
                if (obj == null) yield null;
                if (obj instanceof Clob clob) {
                    yield clob.getSubString(1, (int) clob.length());
                }
                yield rs.getString(index);
            }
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
                        bindOracleParam(ps, i + 1, row[i], cols.get(i));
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

    private static void bindOracleParam(PreparedStatement ps, int idx, Object value, ColumnMeta col) throws SQLException {
        if (value == null) {
            ps.setNull(idx, toJdbcNullType(col.canonicalType()));
            return;
        }
        switch (col.canonicalType()) {
            case BOOLEAN -> {
                boolean b = (value instanceof Boolean boolVal)
                        ? boolVal
                        : (value instanceof Number n ? n.intValue() != 0 : Boolean.parseBoolean(value.toString()));
                ps.setInt(idx, b ? 1 : 0);
            }
            case SMALLINT, INTEGER -> ps.setInt(idx, toNumber(value).intValue());
            case BIGINT -> ps.setLong(idx, toNumber(value).longValue());
            case DECIMAL -> ps.setBigDecimal(idx, value instanceof BigDecimal bd ? bd : new BigDecimal(value.toString()));
            case FLOAT -> ps.setFloat(idx, toNumber(value).floatValue());
            case DOUBLE -> ps.setDouble(idx, toNumber(value).doubleValue());
            case DATE -> {
                if (value instanceof LocalDate ld) {
                    ps.setDate(idx, Date.valueOf(ld));
                } else if (value instanceof LocalDateTime ldt) {
                    ps.setTimestamp(idx, Timestamp.valueOf(ldt));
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
                ps.setObject(idx, odt, Types.TIMESTAMP_WITH_TIMEZONE);
            }
            case BINARY -> ps.setBytes(idx, (byte[]) value);
            default -> ps.setString(idx, value.toString());
        }
    }

    private static int toJdbcNullType(CanonicalType type) {
        return switch (type) {
            case SMALLINT, INTEGER, BIGINT, DECIMAL, BOOLEAN -> Types.NUMERIC;
            case FLOAT -> Types.FLOAT;
            case DOUBLE -> Types.DOUBLE;
            case DATE -> Types.DATE;
            case TIMESTAMP -> Types.TIMESTAMP;
            case TIMESTAMPTZ -> Types.TIMESTAMP_WITH_TIMEZONE;
            case BINARY -> Types.BLOB;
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
