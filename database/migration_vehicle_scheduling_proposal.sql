-- ==============================================================================
-- PROPOSED SCHEMA ADDITIONS ONLY — DO NOT EXECUTE WITHOUT DBA/PROJECT APPROVAL
-- Hubli Smart Waste AI — Garbage Vehicle Scheduling & Management System
--
-- Purpose:
--   Currently `database/schema.sql` and `database/migration_complete.sql` define
--   `users`, `collection_vehicles`, `cleanup_tasks`, etc., but do NOT contain
--   persistent tables for locality-wise vehicle collection schedules, collection
--   execution/missed logs, or schedule change notifications.
--
--   Until approved for MySQL execution, the application uses the in-memory
--   `services/vehicle_scheduler.py` (`VehicleScheduleService`) with simulated
--   prototype seed records across the 40 canonical Hubballi localities.
--
-- Security & Scope Constraints:
--   - Hubballi Urban Area only (Dharwad excluded at application validation layer).
--   - Approved depots only: CBT Area (CBT Central), Navanagar, Gabbur, Tarihal.
--   - Preserves existing `users.role` ENUM without altering legacy auth tables.
-- ==============================================================================

-- 1. VEHICLE COLLECTION SCHEDULES
-- Stores recurring/dated collection schedules linking a vehicle, assigned staff
-- driver, approved depot, Hubballi locality, Mon-Sun day flags, and shift window.
CREATE TABLE IF NOT EXISTS vehicle_schedules (
    schedule_id INT AUTO_INCREMENT PRIMARY KEY,
    schedule_code VARCHAR(32) NOT NULL UNIQUE,
    vehicle_id INT NULL,
    vehicle_number VARCHAR(30) NOT NULL,
    assigned_staff_id INT NULL,
    driver_username VARCHAR(50) NULL,
    driver_name VARCHAR(100) NOT NULL,
    depot_name ENUM('CBT Area', 'Navanagar', 'Gabbur', 'Tarihal') NOT NULL DEFAULT 'CBT Area',
    locality VARCHAR(100) NOT NULL,
    locality_verification_status ENUM('Canonical Hubballi', 'User-Submitted / Pending Verification') NOT NULL DEFAULT 'Canonical Hubballi',
    collection_days VARCHAR(64) NOT NULL COMMENT 'Comma-separated Mon..Sun codes, e.g. Mon,Wed,Fri',
    shift ENUM('Morning', 'Evening') NOT NULL DEFAULT 'Morning',
    expected_time VARCHAR(5) NOT NULL COMMENT '24-hour HH:MM expected collection time',
    window_end_time VARCHAR(5) NOT NULL COMMENT '24-hour HH:MM shift window end time',
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    schedule_status ENUM('Active', 'Paused', 'Cancelled') NOT NULL DEFAULT 'Active',
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE,
    data_label VARCHAR(80) NOT NULL DEFAULT 'Simulated Schedule Prototype',
    created_by_user_id INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (vehicle_id) REFERENCES collection_vehicles(vehicle_id) ON DELETE SET NULL,
    FOREIGN KEY (assigned_staff_id) REFERENCES users(user_id) ON DELETE SET NULL,
    FOREIGN KEY (created_by_user_id) REFERENCES users(user_id) ON DELETE SET NULL,
    INDEX idx_sched_locality (locality, schedule_status),
    INDEX idx_sched_vehicle_window (vehicle_number, shift, schedule_status),
    INDEX idx_sched_driver (assigned_staff_id, driver_username)
);

-- 2. COLLECTION EXECUTION & MISSED COLLECTION RECORDS
-- Tracks date-specific execution outcomes (Pending, Completed, Missed, Rescheduled)
-- including mandatory staff reasons for missed stops and admin reschedule metadata.
CREATE TABLE IF NOT EXISTS vehicle_collection_logs (
    log_id INT AUTO_INCREMENT PRIMARY KEY,
    schedule_id INT NOT NULL,
    service_date DATE NOT NULL,
    locality VARCHAR(100) NOT NULL,
    vehicle_number VARCHAR(30) NOT NULL,
    assigned_staff_id INT NULL,
    driver_username VARCHAR(50) NULL,
    collection_status ENUM('Pending', 'Completed', 'Missed', 'Rescheduled') NOT NULL DEFAULT 'Pending',
    missed_reason VARCHAR(255) NULL,
    rescheduled_date DATE NULL,
    rescheduled_time VARCHAR(5) NULL,
    rescheduled_vehicle_number VARCHAR(30) NULL,
    reschedule_notes VARCHAR(255) NULL,
    updated_by_username VARCHAR(50) NULL,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (schedule_id) REFERENCES vehicle_schedules(schedule_id) ON DELETE CASCADE,
    FOREIGN KEY (assigned_staff_id) REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE KEY uniq_schedule_date (schedule_id, service_date),
    INDEX idx_logs_date_status (service_date, collection_status),
    INDEX idx_logs_locality (locality, service_date)
);

-- 3. IN-APP SCHEDULE NOTIFICATIONS (NO EXTERNAL SMS GATEWAY CLAIMED)
-- Stores in-app citizen/ward schedule notifications (scheduled today, not scheduled
-- today, rescheduled, collection completed) with no citizen PII stored in payloads.
CREATE TABLE IF NOT EXISTS schedule_notifications (
    notification_id INT AUTO_INCREMENT PRIMARY KEY,
    locality VARCHAR(100) NOT NULL,
    schedule_id INT NULL,
    service_date DATE NOT NULL,
    notification_type ENUM('SCHEDULED_TODAY', 'NOT_SCHEDULED_TODAY', 'RESCHEDULED', 'COMPLETED', 'ANNOUNCEMENT') NOT NULL,
    title VARCHAR(140) NOT NULL,
    message TEXT NOT NULL,
    delivery_channel VARCHAR(30) NOT NULL DEFAULT 'In-App Only',
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_role VARCHAR(30) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (schedule_id) REFERENCES vehicle_schedules(schedule_id) ON DELETE SET NULL,
    INDEX idx_notif_locality_date (locality, service_date)
);
