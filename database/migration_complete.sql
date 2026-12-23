-- ==============================================================================
-- Hubli Smart Waste Management AI — Complete Upgrade Migration
-- Professional Enterprise Schema for Academic & Municipal Evaluation
-- ==============================================================================

USE hubli_smart_waste_ai;

-- 1. USERS & ROLE MANAGEMENT
CREATE TABLE IF NOT EXISTS users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) UNIQUE,
    phone VARCHAR(20),
    role ENUM('citizen', 'shopkeeper', 'resident', 'staff', 'admin') NOT NULL DEFAULT 'citizen',
    locality VARCHAR(100) DEFAULT 'Hubballi',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. SMART GARBAGE BINS (SIMULATED IoT TELEMETRY)
CREATE TABLE IF NOT EXISTS smart_bins (
    bin_id INT AUTO_INCREMENT PRIMARY KEY,
    bin_code VARCHAR(30) NOT NULL UNIQUE,
    location_name VARCHAR(150) NOT NULL,
    area VARCHAR(100) NOT NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    capacity_liters INT DEFAULT 500,
    fill_level_percent INT DEFAULT 0,
    status ENUM('Empty', 'Half-Full', 'Full', 'Overflowing') DEFAULT 'Empty',
    waste_type ENUM('Mixed', 'Dry', 'Wet', 'Recyclable') DEFAULT 'Mixed',
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    data_label VARCHAR(60) DEFAULT 'Simulated IoT Sensor'
);

-- 3. COLLECTION VEHICLES (SIMULATED GPS TRACKING)
CREATE TABLE IF NOT EXISTS collection_vehicles (
    vehicle_id INT AUTO_INCREMENT PRIMARY KEY,
    vehicle_number VARCHAR(30) NOT NULL UNIQUE,
    driver_name VARCHAR(100) NOT NULL,
    driver_phone VARCHAR(20),
    assigned_area VARCHAR(100) NOT NULL,
    current_lat DECIMAL(10, 7),
    current_lng DECIMAL(10, 7),
    capacity_tons DECIMAL(4, 2) DEFAULT 2.50,
    load_status_percent INT DEFAULT 0,
    vehicle_status ENUM('Idle', 'On Route', 'Maintenance', 'Completed') DEFAULT 'Idle',
    last_ping TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    data_label VARCHAR(60) DEFAULT 'Simulated Fleet GPS'
);

-- 4. EXTEND GARBAGE REPORTS WITH TRACKING, GEO-COORDINATES & IMAGES
-- Safely add columns if they don't already exist
SET @dbname = DATABASE();
SET @tablename = "garbage_reports";

-- Add tracking_code
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'tracking_code') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN tracking_code VARCHAR(40) UNIQUE AFTER report_id"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add area
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'area') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN area VARCHAR(100) DEFAULT 'Hubballi Central' AFTER location"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add latitude
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'latitude') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN latitude DECIMAL(10, 7) DEFAULT 15.3533 AFTER area"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add longitude
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'longitude') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN longitude DECIMAL(10, 7) DEFAULT 75.1384 AFTER latitude"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add image_path
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'image_path') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN image_path VARCHAR(255) DEFAULT NULL AFTER description"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add assigned_staff_id
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'assigned_staff_id') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN assigned_staff_id INT DEFAULT NULL AFTER status"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- Add verified_by
SET @preparedStatement = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = @tablename AND COLUMN_NAME = 'verified_by') > 0,
  "SELECT 1",
  "ALTER TABLE garbage_reports ADD COLUMN verified_by VARCHAR(50) DEFAULT NULL AFTER assigned_staff_id"
));
PREPARE alterIfNotExists FROM @preparedStatement; EXECUTE alterIfNotExists; DEALLOCATE PREPARE alterIfNotExists;

-- 5. CLEANUP TASKS & VERIFICATION EVIDENCE
CREATE TABLE IF NOT EXISTS cleanup_tasks (
    task_id INT AUTO_INCREMENT PRIMARY KEY,
    report_id INT NOT NULL,
    assigned_staff_id INT,
    status ENUM('Assigned', 'In Progress', 'Completed', 'Verified') DEFAULT 'Assigned',
    before_image VARCHAR(255),
    after_image VARCHAR(255),
    notes TEXT,
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP NULL,
    verified_at TIMESTAMP NULL,
    FOREIGN KEY (report_id) REFERENCES garbage_reports(report_id) ON DELETE CASCADE
);

-- 6. DRAINAGE & WATERLOGGING REPORTS
CREATE TABLE IF NOT EXISTS drainage_reports (
    drainage_id INT AUTO_INCREMENT PRIMARY KEY,
    reporter_name VARCHAR(100) NOT NULL,
    location VARCHAR(255) NOT NULL,
    area VARCHAR(100) NOT NULL,
    latitude DECIMAL(10, 7) DEFAULT 15.3647,
    longitude DECIMAL(10, 7) DEFAULT 75.1240,
    severity ENUM('Low', 'Medium', 'High', 'Critical') DEFAULT 'Medium',
    description TEXT,
    image_path VARCHAR(255),
    status ENUM('Reported', 'Inspection Scheduled', 'Clearing In Progress', 'Resolved') DEFAULT 'Reported',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    data_label VARCHAR(60) DEFAULT 'Simulated Citizen Report'
);

-- 7. COMPLAINT CITIZEN FEEDBACK
CREATE TABLE IF NOT EXISTS complaint_feedback (
    feedback_id INT AUTO_INCREMENT PRIMARY KEY,
    report_id INT NOT NULL,
    citizen_name VARCHAR(100) NOT NULL,
    rating INT CHECK(rating >= 1 AND rating <= 5),
    comments TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (report_id) REFERENCES garbage_reports(report_id) ON DELETE CASCADE
);

-- 8. AUDIT LOGS & ACTION HISTORY
CREATE TABLE IF NOT EXISTS audit_logs (
    log_id INT AUTO_INCREMENT PRIMARY KEY,
    user_name VARCHAR(50) NOT NULL,
    role VARCHAR(30) NOT NULL,
    action_name VARCHAR(100) NOT NULL,
    target_entity VARCHAR(60),
    record_id INT,
    details TEXT,
    ip_address VARCHAR(45) DEFAULT '127.0.0.1',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==============================================================================
-- SEED INITIAL USERS (Password for all seeded accounts is: Password@123)
-- ==============================================================================
INSERT IGNORE INTO users (username, password_hash, full_name, email, phone, role, locality) VALUES
('admin', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'HDMC Chief Sanitarian Officer', 'admin.hdmc@hubballi.gov.in', '0836-2213800', 'admin', 'HDMC Central Office, Hubballi'),
('staff_ramesh', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'Ramesh Patil (Ward 12 Supervisor)', 'ramesh.patil@hdmc.in', '9845012345', 'staff', 'Vidyanagar Ward 12'),
('staff_manjunath', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'Manjunath Bellad (Ward 8 Supervisor)', 'manjunath.b@hdmc.in', '9845067890', 'staff', 'Chennamma Circle Ward 8'),
('citizen_sneha', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'Dr. Sneha Joshi', 'sneha.joshi@gmail.com', '9448011223', 'citizen', 'Vidyanagar, Hubballi'),
('shop_ravi', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'Ravi General Stores', 'ravi.stores@hubballi.com', '9880022334', 'shopkeeper', 'Durgad Bail, Old Hubli'),
('resident_kumar', 'scrypt:32768:8:1$41RUydAVqNKDOtp1$b1efafd8a23b72315266239ee55b96bc4ee53c58884ada32d03601de4f6a71f9fcc29713b0090e3f1aa75e10b1717585ecefd493fa137d5dc59ef247e2ce1e52', 'Kumaraswamy Residents Association', 'kumar.resident@gmail.com', '9740033445', 'resident', 'Keshwapur Extension');

-- ==============================================================================
-- SEED SMART BINS (Sample IoT Sensors across Hubballi)
-- ==============================================================================
INSERT IGNORE INTO smart_bins (bin_code, location_name, area, latitude, longitude, capacity_liters, fill_level_percent, status, waste_type) VALUES
('BIN-HBL-001', 'KLE Tech University Main Gate', 'Vidyanagar', 15.3687000, 75.1226000, 500, 88, 'Full', 'Dry'),
('BIN-HBL-002', 'Kittur Rani Chennamma Circle', 'Chennamma Circle', 15.3533000, 75.1384000, 750, 95, 'Overflowing', 'Mixed'),
('BIN-HBL-003', 'Unkal Lake Promenade Garden', 'Unkal', 15.3855000, 75.1165000, 500, 42, 'Half-Full', 'Wet'),
('BIN-HBL-004', 'Durgad Bail Vegetable Market', 'Old Hubli', 15.3420000, 75.1430000, 1000, 92, 'Overflowing', 'Wet'),
('BIN-HBL-005', 'Gokul Road Industrial Gate 2', 'Gokul Road', 15.3582000, 75.0975000, 750, 25, 'Empty', 'Dry'),
('BIN-HBL-006', 'Railway Station Road Bus Stand', 'Keshwapur', 15.3621000, 75.1482000, 500, 74, 'Half-Full', 'Mixed');

-- ==============================================================================
-- SEED COLLECTION VEHICLES (Simulated Fleet)
-- ==============================================================================
INSERT IGNORE INTO collection_vehicles (vehicle_number, driver_name, driver_phone, assigned_area, current_lat, current_lng, capacity_tons, load_status_percent, vehicle_status) VALUES
('KA-25-G-4401', 'Basavaraj Hiremath', '9845112233', 'Vidyanagar', 15.3690000, 75.1230000, 3.00, 65, 'On Route'),
('KA-25-G-4402', 'Somanna Lamani', '9845223344', 'Chennamma Circle', 15.3540000, 75.1390000, 4.50, 85, 'On Route'),
('KA-25-G-4403', 'Irfan Sheikh', '9845334455', 'Old Hubli', 15.3430000, 75.1440000, 3.00, 20, 'Idle'),
('KA-25-G-4404', 'Anand Kulkarni', '9845445566', 'Keshwapur', 15.3630000, 75.1490000, 3.00, 40, 'On Route');

-- ==============================================================================
-- SEED DRAINAGE & WATERLOGGING DEMONSTRATION RECORDS
-- ==============================================================================
INSERT IGNORE INTO drainage_reports (reporter_name, location, area, latitude, longitude, severity, description, status) VALUES
('Prakash Angadi', 'Underpass near Court Circle', 'Court Circle', 15.3510000, 75.1340000, 'Critical', 'Heavy waterlogging due to plastic bags and debris clogging the stormwater drain.', 'Inspection Scheduled'),
('Sunita Bidari', 'Gokul Road near 3rd Cross Drain', 'Gokul Road', 15.3590000, 75.0980000, 'High', 'Commercial packaging waste overflowing into municipal storm drain.', 'Reported');

-- Update any null tracking codes in existing garbage_reports
UPDATE garbage_reports SET tracking_code = CONCAT('HBL-2026-00', report_id) WHERE tracking_code IS NULL;

-- ==============================================================================
-- 9. WEBAUTHN / PASSKEY CREDENTIALS (PUBLIC KEYS ONLY — ZERO BIOMETRIC TEMPLATES)
-- ==============================================================================
CREATE TABLE IF NOT EXISTS user_webauthn_credentials (
    cred_pk_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    credential_id VARCHAR(512) NOT NULL UNIQUE,
    public_key_b64 TEXT NOT NULL,
    sign_count BIGINT UNSIGNED NOT NULL DEFAULT 0,
    transports VARCHAR(255) DEFAULT '',
    aaguid VARCHAR(64) DEFAULT '',
    device_label VARCHAR(100) NOT NULL DEFAULT 'Registered Passkey',
    credential_device_type VARCHAR(40) DEFAULT 'unknown',
    registered_role ENUM('citizen', 'shopkeeper', 'resident', 'staff', 'admin') NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_used_at TIMESTAMP NULL,
    revoked_at TIMESTAMP NULL,
    revoked_reason VARCHAR(255) DEFAULT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- 10. SINGLE-USE WEBAUTHN CHALLENGES
CREATE TABLE IF NOT EXISTS webauthn_challenges (
    challenge_id VARCHAR(64) PRIMARY KEY,
    ceremony_type ENUM('registration', 'authentication') NOT NULL,
    challenge_b64 VARCHAR(128) NOT NULL,
    user_id INT NULL,
    expected_role VARCHAR(30) NULL,
    login_scope VARCHAR(20) NOT NULL DEFAULT 'standard',
    rp_id VARCHAR(255) NOT NULL,
    expires_at DATETIME NOT NULL,
    consumed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
