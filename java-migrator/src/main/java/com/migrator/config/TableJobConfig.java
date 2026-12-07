package com.migrator.config;

import java.util.List;
import java.util.Map;

public record TableJobConfig(
        String sourceTable,
        String targetTable,
        String sourceSchema,
        String targetSchema,
        List<String> columns,
        Map<String, String> columnMapping,
        Map<String, String> typeOverrides,
        String where,
        String orderBy
) {
}
