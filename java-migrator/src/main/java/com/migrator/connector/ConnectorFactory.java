package com.migrator.connector;

import com.migrator.config.DatabaseConfig;

import java.util.HashMap;
import java.util.Map;
import java.util.function.Function;

/**
 * Factory tạo DbConnector dựa trên config.type (dễ dàng mở rộng thêm DB khác).
 */
public final class ConnectorFactory {

    private static final Map<String, Function<DatabaseConfig, DbConnector>> REGISTRY = new HashMap<>();

    static {
        REGISTRY.put("oracle", OracleConnector::new);
        REGISTRY.put("postgres", PostgresConnector::new);
    }

    private ConnectorFactory() {
    }

    public static void register(String dbType, Function<DatabaseConfig, DbConnector> supplier) {
        REGISTRY.put(dbType.toLowerCase(), supplier);
    }

    public static DbConnector create(DatabaseConfig config) {
        Function<DatabaseConfig, DbConnector> supplier = REGISTRY.get(config.type());
        if (supplier == null) {
            throw new IllegalArgumentException("Chưa hỗ trợ connector cho database type: '" + config.type() + "'");
        }
        return supplier.apply(config);
    }
}
