-- ==============================================================================
-- Hubballi Smart Waste AI — Phase 6A CCTV + AI Illegal Dumping DDL (Task 4)
-- DOCUMENTATION / FUTURE PILOT SPECIFICATION ONLY — UNEXECUTED ARTIFACT.
-- DO NOT EXECUTE AUTOMATICALLY. Requires separate Phase 6B pilot approval,
-- municipal privacy counsel sign-off (DEF-02), and homography calibration (DEF-01).
-- Zero modifications to existing 12 tables, route data, or practice_db.
-- ==============================================================================

CREATE TABLE IF NOT EXISTS cctv_cameras (
    camera_id VARCHAR(64) NOT NULL,
    camera_name VARCHAR(120) NOT NULL,
    locality VARCHAR(80) NOT NULL,
    ward_no INT NULL,
    ward_status VARCHAR(80) NOT NULL DEFAULT 'Unverified / Provisional',
    mount_latitude DECIMAL(10, 7) NOT NULL,
    mount_longitude DECIMAL(10, 7) NOT NULL,
    stream_protocol ENUM('RTSP', 'ONVIF') NOT NULL DEFAULT 'RTSP',
    roi_polygon_json JSON NOT NULL,
    min_dwell_seconds DECIMAL(6, 2) NOT NULL DEFAULT 15.00,
    connection_status ENUM('PROPOSED_NOT_CONNECTED', 'CONFIGURED_PENDING_STREAM', 'DISABLED')
        NOT NULL DEFAULT 'PROPOSED_NOT_CONNECTED',
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (camera_id),
    KEY idx_cctv_cam_locality (locality, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS cctv_waste_events (
    event_id VARCHAR(64) NOT NULL,
    camera_id VARCHAR(64) NOT NULL,
    locality VARCHAR(80) NOT NULL,
    ward_no INT NULL,
    detected_at_utc DATETIME(6) NOT NULL,
    dwell_seconds DECIMAL(8, 2) NOT NULL,
    predicted_category ENUM('Dry', 'Wet', 'Sanitary', 'Special-care') NOT NULL,
    confidence_percent DECIMAL(5, 2) NOT NULL,
    ground_latitude DECIMAL(10, 7) NULL,
    ground_longitude DECIMAL(10, 7) NULL,
    ground_geo_status ENUM(
        'Unresolved',
        'Approximate_Seed',
        'Computed_Unconfirmed',
        'Reviewer_Estimated',
        'Reviewer_Confirmed'
    ) NOT NULL DEFAULT 'Unresolved',
    privacy_redacted BOOLEAN NOT NULL DEFAULT TRUE,
    redacted_evidence_path VARCHAR(255) NULL,
    resolution_status ENUM('Held_For_Review', 'Confirmed_Violation', 'Dismissed_False_Positive')
        NOT NULL DEFAULT 'Held_For_Review',
    reviewed_by_username VARCHAR(80) NULL,
    reviewed_at_utc DATETIME(6) NULL,
    review_notes VARCHAR(500) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (event_id),
    KEY idx_cctv_events_status (resolution_status, detected_at_utc),
    KEY idx_cctv_events_camera (camera_id, detected_at_utc),
    CONSTRAINT fk_cctv_events_camera FOREIGN KEY (camera_id) REFERENCES cctv_cameras (camera_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS cctv_review_audit_log (
    audit_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    event_id VARCHAR(64) NOT NULL,
    actor_username VARCHAR(80) NOT NULL,
    actor_role ENUM('staff', 'admin') NOT NULL,
    previous_status ENUM('Held_For_Review', 'Confirmed_Violation', 'Dismissed_False_Positive') NOT NULL,
    new_status ENUM('Held_For_Review', 'Confirmed_Violation', 'Dismissed_False_Positive') NOT NULL,
    notes VARCHAR(500) NULL,
    acted_at_utc DATETIME(6) NOT NULL,
    PRIMARY KEY (audit_id),
    KEY idx_cctv_audit_event (event_id, acted_at_utc),
    CONSTRAINT fk_cctv_audit_event FOREIGN KEY (event_id) REFERENCES cctv_waste_events (event_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
