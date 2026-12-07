package com.migrator.config;

public record MigrationOptions(
        int batchSize,
        boolean autoCreateTargetTable,
        boolean dropTargetIfExists,
        boolean truncateTarget,
        boolean verifyRowCount,
        boolean stopOnError
) {
}
