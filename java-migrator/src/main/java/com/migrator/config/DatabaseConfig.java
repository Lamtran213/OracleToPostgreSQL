package com.migrator.config;

public record DatabaseConfig(
        String type,
        String host,
        int port,
        String database,
        String username,
        String password,
        String schema
) {
    public String displayEndpoint() {
        String suffix = (schema != null && !schema.isBlank()) ? " (schema=" + schema + ")" : "";
        return type + "://" + username + "@" + host + ":" + port + "/" + database + suffix;
    }
}
