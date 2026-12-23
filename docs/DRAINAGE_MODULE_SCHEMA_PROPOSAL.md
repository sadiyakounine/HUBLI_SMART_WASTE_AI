# Hubballi Smart Waste AI — Drainage & Flood Reports Module Schema Proposal

> [!IMPORTANT]
> **STATUS: DESIGN SPECIFICATION & PROPOSAL ONLY**  
> In strict accordance with project restrictions, this schema change has **NOT** been executed on MySQL or `practice_db`. No database migrations or SQL statements were run. The runtime application maintains complete backward compatibility with the existing schema defined in `database/migration_complete.sql`.

---

## 1. Executive Summary & Objective

The Hubballi Stormwater Drain & Waterlogging Incidents module allows citizens to report clogged culverts, overflowing stormwater nalas, road waterlogging, and flood risks caused by illegal waste dumping or heavy monsoon downpours.

To support:
1. Citizen-submitted unregistered areas marked as `User-Submitted / Pending Verification`.
2. Dedicated municipal reference numbers (`DRN-2026-XXXXXX`).
3. Standardized issue classification (drainage blockage, overflowing stormwater channel, waterlogging, flooding).
4. Observation timestamps separate from report submission times.
5. Private contact numbers for HDMC engineer follow-up without public exposure.

This document specifies the target database schema enhancements.

---

## 2. Existing Schema Baseline (`database/migration_complete.sql`)

The current baseline table definition is:

```sql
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
```

---

## 3. Proposed Schema Enhancements

### 3.1. `drainage_reports` Table Alterations

```sql
-- PROPOSAL ONLY: Do NOT execute without DBA sign-off and scheduled maintenance window
ALTER TABLE drainage_reports
    ADD COLUMN tracking_code VARCHAR(40) UNIQUE NULL AFTER drainage_id,
    ADD COLUMN issue_type ENUM(
        'Drainage blockage',
        'Overflowing stormwater channel',
        'Road waterlogging',
        'Flooding / Property risk',
        'Damaged drainage culvert',
        'Open / Broken manhole',
        'Other drainage obstruction'
    ) DEFAULT 'Drainage blockage' AFTER severity,
    ADD COLUMN observation_datetime DATETIME NULL AFTER description,
    ADD COLUMN reporter_contact VARCHAR(150) NULL AFTER reporter_name,
    ADD COLUMN area_source ENUM('Catalogue', 'User-Submitted') DEFAULT 'Catalogue' AFTER area,
    ADD COLUMN verification_status ENUM(
        'Verified Official Locality',
        'User-Submitted / Pending Verification',
        'Locality Rejected'
    ) DEFAULT 'User-Submitted / Pending Verification' AFTER area_source,
    ADD COLUMN verified_by INT NULL AFTER verification_status,
    ADD COLUMN verified_at TIMESTAMP NULL AFTER verified_by,
    ADD CONSTRAINT fk_drainage_verified_by FOREIGN KEY (verified_by) REFERENCES users(user_id) ON DELETE SET NULL;

CREATE INDEX idx_drainage_tracking_code ON drainage_reports(tracking_code);
CREATE INDEX idx_drainage_area_status ON drainage_reports(area, verification_status);
CREATE INDEX idx_drainage_status ON drainage_reports(status);
```

### 3.2. Dedicated User-Submitted Area Registry (`drainage_user_areas`)

To allow persistent tracking and verification of user-submitted localities across multiple reports:

```sql
-- PROPOSAL ONLY: Dedicated registry for user-submitted areas
CREATE TABLE IF NOT EXISTS drainage_user_areas (
    area_id INT AUTO_INCREMENT PRIMARY KEY,
    area_name VARCHAR(100) NOT NULL,
    street_landmark VARCHAR(255) NULL,
    pin_code VARCHAR(10) NULL,
    additional_details TEXT NULL,
    latitude DECIMAL(10, 7) DEFAULT 15.3647,
    longitude DECIMAL(10, 7) DEFAULT 75.1240,
    submitted_by_user_id INT NULL,
    verification_status ENUM('Pending Verification', 'Verified', 'Rejected') DEFAULT 'Pending Verification',
    verification_notes TEXT NULL,
    verified_by INT NULL,
    verified_at TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (submitted_by_user_id) REFERENCES users(user_id) ON DELETE SET NULL,
    FOREIGN KEY (verified_by) REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE KEY uq_user_area_name (area_name)
);

CREATE INDEX idx_user_areas_status ON drainage_user_areas(verification_status);
```

---

## 4. Current Non-Breaking Runtime Compatibility Layer

Because database migrations are **strictly prohibited** in this project phase:

1. **Reference Number Storage**: The unique tracking code (`DRN-2026-XXXXXX`) is stored alongside the verification status in the existing `data_label` column:
   `f"{tracking_code} | {area_verification}"[:60]`
   (e.g., `DRN-2026-A1B2C3 | User-Submitted / Pending Verification`).
2. **Issue Type & Observation Time**: Structured metadata is prepended to the existing `description` column:
   `f"[{issue_type}] [Observed: {obs_datetime}] {description}"`
   The application parses this metadata automatically on retrieval for clean UI presentation.
3. **User-Registered Areas**: User-submitted areas are registered in the Flask user session (`session['user_registered_drainage_areas']`) and associated with submitted complaints.
4. **Privacy Protection**: Contact details (phone/email) are captured only for authorized administrative auditing and are never rendered in public HTML templates or tracking cards.
5. **Dharwad Jurisdiction Safeguard**: Locality names are screened against `is_dharwad_locality()` to prevent out-of-jurisdiction submissions.
