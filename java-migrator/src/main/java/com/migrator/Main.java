package com.migrator;

import com.migrator.config.ConfigLoader;
import com.migrator.config.MigrationConfig;
import com.migrator.engine.MigrationEngine;
import com.migrator.engine.TableMigrationResult;

import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * CLI Entrypoint cho java-migrator.
 * Ví dụ:
 *   java -jar target/db-migrator-1.0.0.jar --config config/migration.yaml --env .env
 */
public final class Main {

    private Main() {
    }

    public static void main(String[] args) {
        String configPath = "config/migration.yaml";
        String envPath = null;
        String tablesArg = null;
        boolean dryRun = false;

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "-c", "--config" -> {
                    if (i + 1 >= args.length) {
                        exitWithUsage("Thiếu giá trị cho " + args[i]);
                    }
                    configPath = args[++i];
                }
                case "-e", "--env" -> {
                    if (i + 1 >= args.length) {
                        exitWithUsage("Thiếu giá trị cho " + args[i]);
                    }
                    envPath = args[++i];
                }
                case "-t", "--tables" -> {
                    if (i + 1 >= args.length) {
                        exitWithUsage("Thiếu giá trị cho " + args[i]);
                    }
                    tablesArg = args[++i];
                }
                case "--dry-run" -> dryRun = true;
                case "-h", "--help" -> {
                    printUsage();
                    System.exit(0);
                }
                default -> exitWithUsage("Tham số không hợp lệ: " + args[i]);
            }
        }

        Set<String> onlyTables = (tablesArg != null && !tablesArg.isBlank())
                ? Arrays.stream(tablesArg.split(","))
                        .map(String::trim)
                        .filter(s -> !s.isEmpty())
                        .collect(Collectors.toSet())
                : null;

        try {
            MigrationConfig config = ConfigLoader.load(
                    Path.of(configPath),
                    envPath != null ? Path.of(envPath) : null
            );
            MigrationEngine engine = new MigrationEngine(config);
            List<TableMigrationResult> results = engine.run(onlyTables, dryRun);
            boolean hasFailure = results.stream().anyMatch(r -> "FAILED".equals(r.status()));
            System.exit(hasFailure ? 1 : 0);
        } catch (Exception ex) {
            System.err.println("\n[LỖI] " + ex.getMessage());
            System.exit(1);
        }
    }

    private static void exitWithUsage(String message) {
        System.err.println("[LỖI] " + message);
        printUsage();
        System.exit(2);
    }

    private static void printUsage() {
        System.out.println("""
                Cách sử dụng:
                  java -jar db-migrator-1.0.0.jar [options]

                Tùy chọn:
                  -c, --config <path>   Đường dẫn file cấu hình YAML/JSON (mặc định: config/migration.yaml)
                  -e, --env <path>      Đường dẫn file .env chứa biến môi trường/mật khẩu (tùy chọn)
                  -t, --tables <list>   Chỉ chạy các bảng chỉ định, cách nhau bởi dấu phẩy
                      --dry-run         Chỉ đọc metadata nguồn & in DDL bảng đích (không ghi dữ liệu)
                  -h, --help            Hiển thị hướng dẫn
                """);
    }
}
