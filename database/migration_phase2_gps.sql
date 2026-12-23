-- ==============================================================================
-- Hubballi Smart Waste AI — Stage 3 GPS Telemetry Additive DDL (Task 3)
-- DOCUMENTATION / FUTURE DBA EXECUTION ARTIFACT ONLY.
-- DO NOT EXECUTE AUTOMATICALLY. Requires explicit Gate / DBA approval.
-- Target Schema: hubli_smart_waste_ai_staging (first) -> hubli_smart_waste_ai
-- Zero modifications to existing 12 tables, route data, or practice_db.
-- ==============================================================================

CREATE TABLE IF NOT EXISTS gps_devices (
    device_id VARCHAR(64) NOT NULL,
    bound_vehicle_id VARCHAR(36) NOT NULL,
    allowed_source_type ENUM('phone_gps', 'dedicated_tracker') NOT NULL,
    token_sha256 CHAR(64) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    vendor_adapter VARCHAR(40) NOT NULL DEFAULT 'common_json_v1',
    label VARCHAR(120) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at DATETIME NULL,
    PRIMARY KEY (device_id),
    UNIQUE KEY uq_gps_devices_token_sha256 (token_sha256),
    KEY idx_gps_devices_vehicle (bound_vehicle_id, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS gps_telemetry_logs (
    log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    schema_version VARCHAR(16) NOT NULL DEFAULT '1.0',
    vehicle_id VARCHAR(36) NOT NULL,
    device_id VARCHAR(64) NOT NULL,
    source_type ENUM('phone_gps', 'dedicated_tracker') NOT NULL,
    sequence_no BIGINT UNSIGNED NOT NULL,
    boot_epoch BIGINT UNSIGNED NOT NULL,
    client_record_id VARCHAR(64) NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    accuracy_m DECIMAL(8, 2) NOT NULL,
    speed_mps DECIMAL(8, 2) NULL,
    heading_deg DECIMAL(6, 2) NULL,
    altitude_m DECIMAL(8, 2) NULL,
    location_provider VARCHAR(40) NOT NULL DEFAULT 'gps',
    recorded_at DATETIME(6) NOT NULL,
    received_at DATETIME(6) NOT NULL,
    reported_is_offline_buffered TINYINT(1) NOT NULL DEFAULT 0,
    server_detected_delay_sec DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    server_flagged_buffered TINYINT(1) NOT NULL DEFAULT 0,
    geo_status VARCHAR(64) NOT NULL,
    requires_review TINYINT(1) NOT NULL DEFAULT 0,
    ward_no INT NULL,
    ward_status VARCHAR(120) NOT NULL DEFAULT 'Unverified — No official HDMC GIS boundary dataset',
    PRIMARY KEY (log_id),
    UNIQUE KEY uq_gps_device_seq (device_id, boot_epoch, sequence_no),
    UNIQUE KEY uq_gps_device_client_id (device_id, client_record_id),
    KEY idx_gps_logs_vehicle_time (vehicle_id, source_type, recorded_at),
    CONSTRAINT fk_gps_logs_device FOREIGN KEY (device_id) REFERENCES gps_devices (device_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS gps_device_latest_state (
    vehicle_id VARCHAR(36) NOT NULL,
    source_type ENUM('phone_gps', 'dedicated_tracker') NOT NULL,
    device_id VARCHAR(64) NOT NULL,
    sequence_no BIGINT UNSIGNED NOT NULL,
    boot_epoch BIGINT UNSIGNED NOT NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    accuracy_m DECIMAL(8, 2) NOT NULL,
    speed_mps DECIMAL(8, 2) NULL,
    heading_deg DECIMAL(6, 2) NULL,
    recorded_at DATETIME(6) NOT NULL,
    received_at DATETIME(6) NOT NULL,
    reported_is_offline_buffered TINYINT(1) NOT NULL DEFAULT 0,
    server_flagged_buffered TINYINT(1) NOT NULL DEFAULT 0,
    geo_status VARCHAR(64) NOT NULL,
    requires_review TINYINT(1) NOT NULL DEFAULT 0,
    ward_no INT NULL,
    ward_status VARCHAR(120) NOT NULL DEFAULT 'Unverified — No official HDMC GIS boundary dataset',
    PRIMARY KEY (vehicle_id, source_type, device_id),
    KEY idx_gps_latest_device (device_id),
    CONSTRAINT fk_gps_latest_device FOREIGN KEY (device_id) REFERENCES gps_devices (device_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
