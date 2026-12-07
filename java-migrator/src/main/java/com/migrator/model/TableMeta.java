package com.migrator.model;

import java.util.List;

public record TableMeta(
        String name,
        String schema,
        List<ColumnMeta> columns,
        List<String> primaryKeys
) {
    public List<String> columnNames() {
        return columns.stream().map(ColumnMeta::name).toList();
    }
}
