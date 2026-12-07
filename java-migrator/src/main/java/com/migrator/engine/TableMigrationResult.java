package com.migrator.engine;

public record TableMigrationResult(
        String sourceTable,
        String targetTable,
        long rowsWritten,
        Long sourceCount,
        Long targetCount,
        double durationSec,
        String status,
        String error
) {
}
