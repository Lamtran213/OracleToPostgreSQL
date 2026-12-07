package com.migrator.connector;

import com.migrator.model.TableMeta;

import java.sql.SQLException;
import java.util.List;

/**
 * Interface chuẩn cho mọi Database Connector (hỗ trợ cả vai trò Source và Target).
 */
public interface DbConnector extends AutoCloseable {

    @FunctionalInterface
    interface BatchConsumer {
        void accept(List<Object[]> batch) throws SQLException;
    }

    interface BatchWriter extends AutoCloseable {
        void writeBatch(List<Object[]> batch) throws SQLException;

        long finish() throws SQLException;

        @Override
        void close() throws SQLException;
    }

    void connect() throws SQLException;

    TableMeta introspectTable(String tableName, String schema) throws SQLException;

    String buildCreateTableSql(TableMeta tableMeta);

    boolean tableExists(String tableName, String schema) throws SQLException;

    void dropTable(String tableName, String schema) throws SQLException;

    void createTable(TableMeta tableMeta) throws SQLException;

    void truncateTable(String tableName, String schema) throws SQLException;

    long countRows(String tableName, String schema, String where) throws SQLException;

    void streamRead(
            TableMeta sourceMeta,
            int batchSize,
            String where,
            String orderBy,
            BatchConsumer consumer
    ) throws SQLException;

    BatchWriter openBatchWriter(TableMeta targetMeta, boolean truncateFirst) throws SQLException;

    @Override
    void close() throws SQLException;
}
