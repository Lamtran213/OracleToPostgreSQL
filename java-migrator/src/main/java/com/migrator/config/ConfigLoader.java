package com.migrator.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.dataformat.yaml.YAMLFactory;
import io.github.cdimascio.dotenv.Dotenv;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Đọc file cấu hình YAML/JSON bên ngoài và nội suy biến môi trường ${VAR} / ${VAR:default} từ .env.
 */
public final class ConfigLoader {

    private static final Pattern ENV_PATTERN = Pattern.compile("\\$\\{([A-Za-z_][A-Za-z0-9_]*)(?::([^{}]*))?\\}");

    private static final Map<String, String> DB_TYPE_ALIASES = Map.of(
            "oracle", "oracle",
            "ora", "oracle",
            "postgres", "postgres",
            "postgresql", "postgres",
            "psql", "postgres",
            "pg", "postgres"
    );

    private ConfigLoader() {
    }

    @SuppressWarnings("unchecked")
    public static MigrationConfig load(Path configPath, Path envPath) throws IOException {
        Path resolvedConfig = configPath.toAbsolutePath().normalize();
        if (!Files.exists(resolvedConfig)) {
            throw new IllegalArgumentException("Không tìm thấy file cấu hình: " + resolvedConfig);
        }

        Map<String, String> envMap = loadEnvVariables(resolvedConfig, envPath);

        ObjectMapper mapper = new ObjectMapper(new YAMLFactory());
        Object rawObj = mapper.readValue(resolvedConfig.toFile(), Object.class);
        if (!(rawObj instanceof Map<?, ?> rawMap)) {
            throw new IllegalArgumentException("Nội dung file cấu hình không hợp lệ: " + resolvedConfig);
        }

        Map<String, Object> resolved = (Map<String, Object>) interpolateObject(rawMap, envMap);

        DatabaseConfig source = parseDbConfig(asMap(resolved.get("source")), "source");
        DatabaseConfig target = parseDbConfig(asMap(resolved.get("target")), "target");
        MigrationOptions options = parseOptions(asMap(resolved.get("options")));
        List<TableJobConfig> tables = parseTables(resolved.get("tables"));

        return new MigrationConfig(source, target, options, tables);
    }

    private static Map<String, String> loadEnvVariables(Path configPath, Path envPath) {
        Map<String, String> env = new HashMap<>(System.getenv());

        Path chosenEnv = null;
        boolean overrideSystem = false;

        if (envPath != null) {
            Path absEnv = envPath.toAbsolutePath().normalize();
            if (!Files.exists(absEnv)) {
                throw new IllegalArgumentException("Không tìm thấy file .env tại: " + absEnv);
            }
            chosenEnv = absEnv;
            overrideSystem = true;
        } else {
            Path besideConfig = configPath.getParent().resolve(".env");
            Path inCwd = Path.of(".env").toAbsolutePath().normalize();
            if (Files.exists(besideConfig)) {
                chosenEnv = besideConfig;
            } else if (Files.exists(inCwd)) {
                chosenEnv = inCwd;
            }
        }

        if (chosenEnv != null) {
            Dotenv dotenv = Dotenv.configure()
                    .directory(chosenEnv.getParent().toString())
                    .filename(chosenEnv.getFileName().toString())
                    .ignoreIfMalformed()
                    .load();
            boolean shouldOverride = overrideSystem;
            dotenv.entries().forEach(entry -> {
                if (shouldOverride || !env.containsKey(entry.getKey()) || env.get(entry.getKey()).isEmpty()) {
                    env.put(entry.getKey(), entry.getValue());
                }
            });
        }
        return env;
    }

    private static Object interpolateObject(Object obj, Map<String, String> env) {
        if (obj instanceof String str) {
            return interpolateString(str, env);
        }
        if (obj instanceof List<?> list) {
            List<Object> out = new ArrayList<>(list.size());
            for (Object item : list) {
                out.add(interpolateObject(item, env));
            }
            return out;
        }
        if (obj instanceof Map<?, ?> map) {
            Map<String, Object> out = new LinkedHashMap<>();
            for (Map.Entry<?, ?> entry : map.entrySet()) {
                out.put(String.valueOf(entry.getKey()), interpolateObject(entry.getValue(), env));
            }
            return out;
        }
        return obj;
    }

    private static String interpolateString(String input, Map<String, String> env) {
        String current = input;
        for (int pass = 0; pass < 10; pass++) {
            Matcher matcher = ENV_PATTERN.matcher(current);
            StringBuilder sb = new StringBuilder();
            boolean changed = false;
            while (matcher.find()) {
                String varName = matcher.group(1);
                String defaultVal = matcher.group(2);
                String val = env.get(varName);
                String replacement;
                if (val != null && !val.isEmpty()) {
                    replacement = val;
                } else if (defaultVal != null) {
                    replacement = defaultVal;
                } else {
                    throw new IllegalArgumentException(
                            "Thiếu biến môi trường '" + varName + "' (cần khai báo trong file .env hoặc môi trường hệ thống)."
                    );
                }
                matcher.appendReplacement(sb, Matcher.quoteReplacement(replacement));
                changed = true;
            }
            matcher.appendTail(sb);
            current = sb.toString();
            if (!changed) {
                break;
            }
        }
        return current;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object obj) {
        if (obj instanceof Map<?, ?> map) {
            return (Map<String, Object>) map;
        }
        return null;
    }

    private static String normalizeDbType(Object raw, String section) {
        String key = raw == null ? "" : String.valueOf(raw).trim().toLowerCase();
        String normalized = DB_TYPE_ALIASES.get(key);
        if (normalized == null) {
            throw new IllegalArgumentException(
                    "Loại database không hợp lệ ở mục '" + section + ".type': '" + raw + "'. Hỗ trợ: oracle, postgres"
            );
        }
        return normalized;
    }

    private static DatabaseConfig parseDbConfig(Map<String, Object> raw, String section) {
        if (raw == null) {
            throw new IllegalArgumentException("Thiếu mục '" + section + "' trong file cấu hình.");
        }
        String type = normalizeDbType(raw.get("type"), section);
        String host = reqStr(raw.get("host"), section + ".host");
        String database = reqStr(raw.get("database"), section + ".database");
        String username = reqStr(raw.get("username"), section + ".username");
        String password = raw.get("password") == null ? "" : String.valueOf(raw.get("password"));

        Object rawPort = raw.get("port");
        int port;
        if (rawPort == null || String.valueOf(rawPort).trim().isEmpty()) {
            port = "oracle".equals(type) ? 1521 : 5432;
        } else {
            port = Integer.parseInt(String.valueOf(rawPort).trim());
        }

        String schema = optStr(raw.get("schema"));
        return new DatabaseConfig(type, host, port, database, username, password, schema);
    }

    private static MigrationOptions parseOptions(Map<String, Object> raw) {
        Map<String, Object> opts = raw != null ? raw : Collections.emptyMap();
        int batchSize = opts.get("batch_size") == null
                ? 1000
                : Integer.parseInt(String.valueOf(opts.get("batch_size")).trim());
        if (batchSize <= 0) {
            throw new IllegalArgumentException("'options.batch_size' phải lớn hơn 0.");
        }
        return new MigrationOptions(
                batchSize,
                parseBool(opts.get("auto_create_target_table"), true),
                parseBool(opts.get("drop_target_if_exists"), false),
                parseBool(opts.get("truncate_target"), true),
                parseBool(opts.get("verify_row_count"), true),
                parseBool(opts.get("stop_on_error"), true)
        );
    }

    private static List<TableJobConfig> parseTables(Object rawObj) {
        if (!(rawObj instanceof List<?> rawList) || rawList.isEmpty()) {
            throw new IllegalArgumentException("Danh sách 'tables' trong file cấu hình phải có ít nhất 1 bảng.");
        }

        List<TableJobConfig> jobs = new ArrayList<>();
        for (int i = 0; i < rawList.size(); i++) {
            Object item = rawList.get(i);
            int idx = i + 1;
            if (item instanceof String str) {
                String name = str.trim();
                if (name.isEmpty()) {
                    throw new IllegalArgumentException("Tên bảng trống ở 'tables[" + idx + "]'.");
                }
                jobs.add(new TableJobConfig(name, name, null, null, List.of(), Map.of(), Map.of(), null, null));
                continue;
            }
            Map<String, Object> map = asMap(item);
            if (map == null) {
                throw new IllegalArgumentException("Phần tử 'tables[" + idx + "]' phải là string hoặc object.");
            }
            String sourceTable = reqStr(map.get("source_table"), "tables[" + idx + "].source_table");
            String targetTable = optStr(map.get("target_table"));
            if (targetTable == null) {
                targetTable = sourceTable;
            }

            List<String> columns = new ArrayList<>();
            if (map.get("columns") instanceof List<?> colList) {
                for (Object c : colList) {
                    String cs = optStr(c);
                    if (cs != null) {
                        columns.add(cs);
                    }
                }
            }

            Map<String, String> colMapping = parseStringMap(asMap(map.get("column_mapping")));
            Map<String, String> typeOverrides = parseStringMap(asMap(map.get("type_overrides")));

            jobs.add(new TableJobConfig(
                    sourceTable,
                    targetTable,
                    optStr(map.get("source_schema")),
                    optStr(map.get("target_schema")),
                    List.copyOf(columns),
                    Map.copyOf(colMapping),
                    Map.copyOf(typeOverrides),
                    optStr(map.get("where")),
                    optStr(map.get("order_by"))
            ));
        }
        return List.copyOf(jobs);
    }

    private static Map<String, String> parseStringMap(Map<String, Object> raw) {
        if (raw == null) {
            return Collections.emptyMap();
        }
        Map<String, String> out = new LinkedHashMap<>();
        for (Map.Entry<String, Object> entry : raw.entrySet()) {
            String k = optStr(entry.getKey());
            String v = optStr(entry.getValue());
            if (k != null && v != null) {
                out.put(k, v);
            }
        }
        return out;
    }

    private static String reqStr(Object val, String field) {
        String s = optStr(val);
        if (s == null) {
            throw new IllegalArgumentException("Thiếu trường bắt buộc '" + field + "'.");
        }
        return s;
    }

    private static String optStr(Object val) {
        if (val == null) {
            return null;
        }
        String s = String.valueOf(val).trim();
        return s.isEmpty() ? null : s;
    }

    private static boolean parseBool(Object val, boolean defaultVal) {
        if (val == null) {
            return defaultVal;
        }
        if (val instanceof Boolean b) {
            return b;
        }
        String s = String.valueOf(val).trim().toLowerCase();
        return s.equals("true") || s.equals("1") || s.equals("yes") || s.equals("y");
    }
}
