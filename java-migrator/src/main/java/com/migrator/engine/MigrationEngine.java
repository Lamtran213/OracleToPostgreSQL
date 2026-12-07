package com.migrator.engine;

import com.migrator.config.MigrationConfig;
import com.migrator.config.MigrationOptions;
import com.migrator.config.TableJobConfig;
import com.migrator.connector.ConnectorFactory;
import com.migrator.connector.DbConnector;
import com.migrator.mapping.TypeMapper;
import com.migrator.model.TableMeta;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * Engine điều phối chuyển đổi tổng quát từ Source DB bất kỳ sang Target DB bất kỳ.
 */
public class MigrationEngine {

    private final MigrationConfig config;

    public MigrationEngine(MigrationConfig config) {
        this.config = config;
    }

    public List<TableMigrationResult> run(Set<String> onlyTables, boolean dryRun) throws Exception {
        List<TableJobConfig> jobs = filterJobs(onlyTables);
        if (jobs.isEmpty()) {
            throw new IllegalArgumentException("No tables matched the '--tables' filter.");
        }

        System.out.println("=".repeat(72));
        System.out.println("SOURCE : " + config.source().displayEndpoint());
        System.out.println("TARGET : " + config.target().displayEndpoint());
        System.out.println("TABLES : " + jobs.size() + " | DRY-RUN: " + dryRun);
        System.out.println("=".repeat(72));

        List<TableMigrationResult> results = new ArrayList<>();
        try (DbConnector source = ConnectorFactory.create(config.source());
             DbConnector target = ConnectorFactory.create(config.target())) {
            source.connect();
            target.connect();

            for (int i = 0; i < jobs.size(); i++) {
                TableJobConfig job = jobs.get(i);
                System.out.printf("%n[%d/%d] %s -> %s%n", i + 1, jobs.size(), job.sourceTable(), job.targetTable());
                TableMigrationResult res = runSingleTable(source, target, job, dryRun);
                results.add(res);
                if ("FAILED".equals(res.status()) && config.options().stopOnError()) {
                    break;
                }
            }
        }

        printSummary(results);
        return results;
    }

    private List<TableJobConfig> filterJobs(Set<String> onlyTables) {
        if (onlyTables == null || onlyTables.isEmpty()) {
            return config.tables();
        }
        Set<String> wanted = onlyTables.stream()
                .map(s -> s.toLowerCase(Locale.ROOT))
                .collect(Collectors.toSet());
        return config.tables().stream()
                .filter(j -> wanted.contains(j.sourceTable().toLowerCase(Locale.ROOT))
                        || wanted.contains(j.targetTable().toLowerCase(Locale.ROOT)))
                .toList();
    }

    private TableMigrationResult runSingleTable(
            DbConnector source,
            DbConnector target,
            TableJobConfig job,
            boolean dryRun
    ) {
        MigrationOptions opts = config.options();
        long startNs = System.nanoTime();
        try {
            String srcSchema = job.sourceSchema() != null ? job.sourceSchema() : config.source().schema();
            TableMeta rawSourceMeta = source.introspectTable(job.sourceTable(), srcSchema);
            TypeMapper.SchemaPair pair = TypeMapper.buildMigrationSchemas(
                    rawSourceMeta, job, config.target().type(), config.target().schema()
            );
            TableMeta sourceMeta = pair.sourceMeta();
            TableMeta targetMeta = pair.targetMeta();

            String pkDisplay = sourceMeta.primaryKeys().isEmpty()
                    ? "none"
                    : String.join(", ", sourceMeta.primaryKeys());
            System.out.printf("  - Introspected source metadata: %d columns (PK: %s)%n",
                    sourceMeta.columns().size(), pkDisplay);

            if (dryRun) {
                System.out.println("  - [DRY-RUN] Planned target DDL:");
                System.out.println(target.buildCreateTableSql(targetMeta));
                return new TableMigrationResult(
                        sourceMeta.name(), targetMeta.name(), 0, null, null, elapsedSec(startNs), "DRY_RUN", null
                );
            }

            if (opts.dropTargetIfExists()) {
                System.out.println("  - Dropping existing target table: " + targetMeta.name());
                target.dropTable(targetMeta.name(), targetMeta.schema());
            }

            boolean exists = target.tableExists(targetMeta.name(), targetMeta.schema());
            if (!exists) {
                if (opts.autoCreateTargetTable()) {
                    System.out.println("  - Creating target table: " + targetMeta.name());
                    target.createTable(targetMeta);
                } else {
                    throw new IllegalStateException(
                            "Target table '" + targetMeta.name() + "' does not exist and auto_create_target_table=false."
                    );
                }
            }

            long written;
            try (DbConnector.BatchWriter writer = target.openBatchWriter(targetMeta, opts.truncateTarget())) {
                source.streamRead(sourceMeta, opts.batchSize(), job.where(), job.orderBy(), writer::writeBatch);
                written = writer.finish();
            }
            System.out.printf("  - Wrote %d rows to target table '%s'.%n", written, targetMeta.name());

            Long srcCount = null;
            Long tgtCount = null;
            if (opts.verifyRowCount()) {
                srcCount = source.countRows(sourceMeta.name(), sourceMeta.schema(), job.where());
                tgtCount = target.countRows(targetMeta.name(), targetMeta.schema(), null);
                System.out.printf("  - Row count check: source=%d | target=%d%n", srcCount, tgtCount);
                if (opts.truncateTarget() && !srcCount.equals(tgtCount)) {
                    throw new IllegalStateException(
                            "Row count mismatch for table '" + targetMeta.name()
                                    + "': source=" + srcCount + ", target=" + tgtCount
                    );
                }
            }

            return new TableMigrationResult(
                    sourceMeta.name(), targetMeta.name(), written, srcCount, tgtCount,
                    elapsedSec(startNs), "SUCCESS", null
            );
        } catch (Exception ex) {
            System.out.printf("  - [ERROR] Table '%s': %s%n", job.sourceTable(), ex.getMessage());
            return new TableMigrationResult(
                    job.sourceTable(), job.targetTable(), 0, null, null,
                    elapsedSec(startNs), "FAILED", ex.getMessage()
            );
        }
    }

    private static double elapsedSec(long startNs) {
        return (System.nanoTime() - startNs) / 1_000_000_000.0;
    }

    private static void printSummary(List<TableMigrationResult> results) {
        System.out.println("\n" + "=".repeat(72));
        System.out.println("MIGRATION SUMMARY");
        System.out.println("=".repeat(72));
        for (TableMigrationResult res : results) {
            String verifyTxt = res.sourceCount() != null
                    ? " | verify=" + res.sourceCount() + "/" + res.targetCount()
                    : "";
            String errTxt = res.error() != null ? " | error=" + res.error() : "";
            System.out.printf("  [%-7s] %s -> %s | rows=%d%s | %.2fs%s%n",
                    res.status(), res.sourceTable(), res.targetTable(),
                    res.rowsWritten(), verifyTxt, res.durationSec(), errTxt);
        }
        System.out.println("=".repeat(72));
    }
}
