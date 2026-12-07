package com.migrator.mapping;

import com.migrator.config.TableJobConfig;
import com.migrator.model.CanonicalType;
import com.migrator.model.ColumnMeta;
import com.migrator.model.TableMeta;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Ánh xạ kiểu dữ liệu tổng quát giữa Oracle <-> Canonical <-> PostgreSQL.
 */
public final class TypeMapper {

    private TypeMapper() {
    }

    public record SchemaPair(TableMeta sourceMeta, TableMeta targetMeta) {
    }

    public static CanonicalType oracleToCanonical(
            String dataType, Integer length, Integer precision, Integer scale
    ) {
        String dtype = dataType == null ? "" : dataType.trim().toUpperCase(Locale.ROOT);
        if (dtype.startsWith("TIMESTAMP")) {
            return dtype.contains("TIME ZONE") ? CanonicalType.TIMESTAMPTZ : CanonicalType.TIMESTAMP;
        }
        if ("DATE".equals(dtype)) {
            return CanonicalType.TIMESTAMP;
        }
        if ("BOOLEAN".equals(dtype)) {
            return CanonicalType.BOOLEAN;
        }
        if ("NUMBER".equals(dtype)) {
            if (scale != null && scale == 0 && precision != null) {
                if (precision <= 4) return CanonicalType.SMALLINT;
                if (precision <= 9) return CanonicalType.INTEGER;
                if (precision <= 18) return CanonicalType.BIGINT;
                return CanonicalType.DECIMAL;
            }
            return CanonicalType.DECIMAL;
        }
        if ("BINARY_FLOAT".equals(dtype)) return CanonicalType.FLOAT;
        if ("BINARY_DOUBLE".equals(dtype) || "FLOAT".equals(dtype)) return CanonicalType.DOUBLE;
        if ("VARCHAR2".equals(dtype) || "NVARCHAR2".equals(dtype) || "VARCHAR".equals(dtype)) {
            return CanonicalType.VARCHAR;
        }
        if ("CHAR".equals(dtype) || "NCHAR".equals(dtype)) return CanonicalType.CHAR;
        if ("CLOB".equals(dtype) || "NCLOB".equals(dtype) || "LONG".equals(dtype)) return CanonicalType.TEXT;
        if ("BLOB".equals(dtype) || "RAW".equals(dtype) || "LONG RAW".equals(dtype)) return CanonicalType.BINARY;
        if ("JSON".equals(dtype)) return CanonicalType.JSON;
        return CanonicalType.TEXT;
    }

    public static CanonicalType postgresToCanonical(
            String dataType, String udtName, Integer length, Integer precision, Integer scale
    ) {
        String dtype = dataType == null ? "" : dataType.trim().toLowerCase(Locale.ROOT);
        String udt = udtName == null ? "" : udtName.trim().toLowerCase(Locale.ROOT);

        if ("smallint".equals(dtype) || "int2".equals(udt)) return CanonicalType.SMALLINT;
        if ("integer".equals(dtype) || "int4".equals(udt)) return CanonicalType.INTEGER;
        if ("bigint".equals(dtype) || "int8".equals(udt)) return CanonicalType.BIGINT;
        if ("numeric".equals(dtype) || "decimal".equals(dtype) || "numeric".equals(udt)) return CanonicalType.DECIMAL;
        if ("real".equals(dtype) || "float4".equals(udt)) return CanonicalType.FLOAT;
        if ("double precision".equals(dtype) || "float8".equals(udt)) return CanonicalType.DOUBLE;
        if ("boolean".equals(dtype) || "bool".equals(udt)) return CanonicalType.BOOLEAN;
        if ("character varying".equals(dtype) || "varchar".equals(udt)) {
            return length != null ? CanonicalType.VARCHAR : CanonicalType.TEXT;
        }
        if ("character".equals(dtype) || "bpchar".equals(udt)) return CanonicalType.CHAR;
        if ("text".equals(dtype)) return CanonicalType.TEXT;
        if ("date".equals(dtype)) return CanonicalType.DATE;
        if ("timestamp with time zone".equals(dtype) || "timestamptz".equals(udt)) return CanonicalType.TIMESTAMPTZ;
        if ("timestamp without time zone".equals(dtype) || "timestamp".equals(udt)) return CanonicalType.TIMESTAMP;
        if ("bytea".equals(dtype) || "bytea".equals(udt)) return CanonicalType.BINARY;
        if ("json".equals(dtype) || "jsonb".equals(dtype)) return CanonicalType.JSON;
        if ("uuid".equals(dtype) || "uuid".equals(udt)) return CanonicalType.UUID;
        return CanonicalType.TEXT;
    }

    public static String canonicalToPostgresDdl(ColumnMeta col) {
        if (col.targetTypeOverride() != null && !col.targetTypeOverride().isBlank()) {
            return col.targetTypeOverride();
        }
        return switch (col.canonicalType()) {
            case SMALLINT -> "SMALLINT";
            case INTEGER -> "INTEGER";
            case BIGINT -> "BIGINT";
            case DECIMAL -> {
                if (col.precision() != null && col.scale() != null) {
                    yield "NUMERIC(" + col.precision() + ", " + col.scale() + ")";
                }
                if (col.precision() != null) {
                    yield "NUMERIC(" + col.precision() + ")";
                }
                yield "NUMERIC";
            }
            case FLOAT -> "REAL";
            case DOUBLE -> "DOUBLE PRECISION";
            case BOOLEAN -> "BOOLEAN";
            case VARCHAR -> col.length() != null ? "VARCHAR(" + col.length() + ")" : "TEXT";
            case CHAR -> col.length() != null ? "CHAR(" + col.length() + ")" : "TEXT";
            case TEXT -> "TEXT";
            case DATE -> "DATE";
            case TIMESTAMP -> "TIMESTAMP";
            case TIMESTAMPTZ -> "TIMESTAMPTZ";
            case BINARY -> "BYTEA";
            case JSON -> "JSONB";
            case UUID -> "UUID";
        };
    }

    public static String canonicalToOracleDdl(ColumnMeta col) {
        if (col.targetTypeOverride() != null && !col.targetTypeOverride().isBlank()) {
            return col.targetTypeOverride();
        }
        return switch (col.canonicalType()) {
            case SMALLINT -> "NUMBER(5)";
            case INTEGER -> "NUMBER(10)";
            case BIGINT -> "NUMBER(19)";
            case DECIMAL -> {
                if (col.precision() != null && col.scale() != null) {
                    yield "NUMBER(" + Math.min(col.precision(), 38) + ", " + col.scale() + ")";
                }
                if (col.precision() != null) {
                    yield "NUMBER(" + Math.min(col.precision(), 38) + ")";
                }
                yield "NUMBER";
            }
            case FLOAT -> "BINARY_FLOAT";
            case DOUBLE -> "BINARY_DOUBLE";
            case BOOLEAN -> "NUMBER(1)";
            case VARCHAR -> {
                if (col.length() != null && col.length() <= 4000) {
                    yield "VARCHAR2(" + col.length() + " CHAR)";
                }
                yield col.primaryKey() ? "VARCHAR2(500 CHAR)" : "CLOB";
            }
            case CHAR -> (col.length() != null && col.length() <= 2000)
                    ? "CHAR(" + col.length() + " CHAR)"
                    : "CLOB";
            case TEXT, JSON -> col.primaryKey() ? "VARCHAR2(500 CHAR)" : "CLOB";
            case UUID -> "VARCHAR2(36)";
            case DATE -> "DATE";
            case TIMESTAMP -> "TIMESTAMP(6)";
            case TIMESTAMPTZ -> "TIMESTAMP(6) WITH TIME ZONE";
            case BINARY -> "BLOB";
        };
    }

    public static SchemaPair buildMigrationSchemas(
            TableMeta sourceMeta,
            TableJobConfig job,
            String targetDbType,
            String defaultTargetSchema
    ) {
        Map<String, ColumnMeta> srcByLower = new HashMap<>();
        for (ColumnMeta col : sourceMeta.columns()) {
            srcByLower.put(col.name().toLowerCase(Locale.ROOT), col);
        }

        List<ColumnMeta> selectedSourceCols = new ArrayList<>();
        if (job.columns() != null && !job.columns().isEmpty()) {
            for (String req : job.columns()) {
                ColumnMeta found = srcByLower.get(req.toLowerCase(Locale.ROOT));
                if (found == null) {
                    throw new IllegalArgumentException(
                            "Cột '" + req + "' không tồn tại trong bảng nguồn '" + sourceMeta.name() + "'."
                    );
                }
                selectedSourceCols.add(found);
            }
        } else {
            selectedSourceCols.addAll(sourceMeta.columns());
        }

        Map<String, String> colMapLower = lowerKeys(job.columnMapping());
        Map<String, String> overrideLower = lowerKeys(job.typeOverrides());

        List<ColumnMeta> targetCols = new ArrayList<>();
        List<String> targetPks = new ArrayList<>();
        List<String> filteredSrcPks = new ArrayList<>();

        for (ColumnMeta srcCol : selectedSourceCols) {
            String srcKey = srcCol.name().toLowerCase(Locale.ROOT);
            String mappedName = colMapLower.get(srcKey);
            String targetColName = mappedName != null
                    ? mappedName
                    : normalizeIdentifier(srcCol.name(), targetDbType);

            String overrideSql = overrideLower.getOrDefault(
                    srcKey,
                    overrideLower.get(targetColName.toLowerCase(Locale.ROOT))
            );
            CanonicalType effectiveCanonical = overrideSql != null
                    ? inferCanonicalFromOverride(overrideSql, srcCol.canonicalType())
                    : srcCol.canonicalType();

            targetCols.add(new ColumnMeta(
                    targetColName,
                    srcCol.sourceType(),
                    effectiveCanonical,
                    srcCol.length(),
                    srcCol.precision(),
                    srcCol.scale(),
                    srcCol.nullable(),
                    srcCol.primaryKey(),
                    overrideSql
            ));
            if (srcCol.primaryKey()) {
                filteredSrcPks.add(srcCol.name());
                targetPks.add(targetColName);
            }
        }

        TableMeta filteredSource = new TableMeta(
                sourceMeta.name(),
                sourceMeta.schema(),
                List.copyOf(selectedSourceCols),
                List.copyOf(filteredSrcPks)
        );

        String targetSchema = job.targetSchema() != null ? job.targetSchema() : defaultTargetSchema;
        if ("postgres".equals(targetDbType) && (targetSchema == null || targetSchema.isBlank())) {
            targetSchema = "public";
        }
        String normTargetSchema = targetSchema != null && !targetSchema.isBlank()
                ? normalizeIdentifier(targetSchema, targetDbType)
                : null;
        String normTargetTable = normalizeIdentifier(job.targetTable(), targetDbType);

        TableMeta targetMeta = new TableMeta(
                normTargetTable,
                normTargetSchema,
                List.copyOf(targetCols),
                List.copyOf(targetPks)
        );
        return new SchemaPair(filteredSource, targetMeta);
    }

    private static CanonicalType inferCanonicalFromOverride(String overrideSql, CanonicalType fallback) {
        String low = overrideSql.trim().toLowerCase(Locale.ROOT);
        if (low.equals("bool") || low.equals("boolean")) return CanonicalType.BOOLEAN;
        if (low.startsWith("timestamptz") || low.contains("with time zone")) return CanonicalType.TIMESTAMPTZ;
        if (low.startsWith("timestamp")) return CanonicalType.TIMESTAMP;
        if (low.equals("date")) return CanonicalType.DATE;
        if (low.equals("smallint") || low.equals("int2")) return CanonicalType.SMALLINT;
        if (low.equals("int") || low.equals("integer") || low.equals("int4")) return CanonicalType.INTEGER;
        if (low.equals("bigint") || low.equals("int8")) return CanonicalType.BIGINT;
        if (low.startsWith("numeric") || low.startsWith("decimal") || low.startsWith("number")) {
            return CanonicalType.DECIMAL;
        }
        if (low.equals("bytea") || low.equals("blob")) return CanonicalType.BINARY;
        if (low.equals("json") || low.equals("jsonb")) return CanonicalType.JSON;
        return fallback;
    }

    private static String normalizeIdentifier(String name, String targetDbType) {
        return "oracle".equals(targetDbType)
                ? name.toUpperCase(Locale.ROOT)
                : name.toLowerCase(Locale.ROOT);
    }

    private static Map<String, String> lowerKeys(Map<String, String> map) {
        Map<String, String> out = new HashMap<>();
        if (map != null) {
            map.forEach((k, v) -> out.put(k.toLowerCase(Locale.ROOT), v));
        }
        return out;
    }
}
