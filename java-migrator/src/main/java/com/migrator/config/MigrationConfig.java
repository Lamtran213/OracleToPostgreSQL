package com.migrator.config;

import java.util.List;

public record MigrationConfig(
        DatabaseConfig source,
        DatabaseConfig target,
        MigrationOptions options,
        List<TableJobConfig> tables
) {
}
