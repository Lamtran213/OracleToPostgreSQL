package com.migrator.model;

public record ColumnMeta(
        String name,
        String sourceType,
        CanonicalType canonicalType,
        Integer length,
        Integer precision,
        Integer scale,
        boolean nullable,
        boolean primaryKey,
        String targetTypeOverride
) {
}
