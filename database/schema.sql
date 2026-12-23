CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;
USE hubli_smart_waste_ai;

CREATE TABLE IF NOT EXISTS garbage_reports (
  report_id INT AUTO_INCREMENT PRIMARY KEY,
  reporter_name VARCHAR(100) NOT NULL,
  location VARCHAR(255) NOT NULL,
  waste_category ENUM('Wet','Dry','Sanitary','Special-care','Unclassified') DEFAULT 'Unclassified',
  description TEXT,
  priority ENUM('Low','Medium','High','Urgent') DEFAULT 'Medium',
  status ENUM('Reported','Under Review','Cleaning Assigned','Resolved') DEFAULT 'Reported',
  data_label VARCHAR(60) DEFAULT 'User submitted',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS shops (
  shop_id INT AUTO_INCREMENT PRIMARY KEY,
  shop_name VARCHAR(150) NOT NULL,
  area VARCHAR(150) NOT NULL,
  cleanliness_status ENUM('Good','Needs Attention','Under Review') DEFAULT 'Under Review',
  last_inspection DATE NULL,
  note VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS residential_streets (
  street_id INT AUTO_INCREMENT PRIMARY KEY,
  street_name VARCHAR(150) NOT NULL,
  area VARCHAR(150) NOT NULL,
  household_count INT DEFAULT 0,
  cleanliness_status ENUM('Good','Needs Attention','Under Review') DEFAULT 'Under Review',
  segregation_status ENUM('Practicing','Needs Improvement','Not Assessed') DEFAULT 'Not Assessed'
);

CREATE TABLE IF NOT EXISTS violation_records (
  violation_id INT AUTO_INCREMENT PRIMARY KEY,
  subject_type ENUM('Shop','Residential area','Public location') NOT NULL,
  subject_name VARCHAR(150) NOT NULL,
  location VARCHAR(255) NOT NULL,
  incident_note TEXT,
  verification_status ENUM('Unverified','Pending Review','Verified') DEFAULT 'Unverified',
  warning_stage ENUM('None','First warning','Repeat record') DEFAULT 'None',
  resolution_status ENUM('Open','Follow-up Required','Closed') DEFAULT 'Open',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS green_spaces (
  green_id INT AUTO_INCREMENT PRIMARY KEY,
  site_name VARCHAR(150) NOT NULL,
  area VARCHAR(150) NOT NULL,
  activity VARCHAR(150) NOT NULL,
  trees_planned INT DEFAULT 0,
  trees_planted INT DEFAULT 0,
  maintenance_status ENUM('Planned','In Progress','Maintained','Needs Attention') DEFAULT 'Planned',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- DEMONSTRATION DATA ONLY. These are fictional examples, not verified HDMC records.
INSERT INTO garbage_reports (reporter_name,location,waste_category,description,priority,status,data_label) VALUES
('Demo Citizen','Sample Road A, Hubballi','Wet','Sample report for interface testing','High','Reported','Synthetic demo data'),
('Demo Citizen','Sample Market Area, Hubballi','Dry','Sample dry waste accumulation','Medium','Under Review','Synthetic demo data'),
('Demo Citizen','Sample Residential Lane, Hubballi','Unclassified','Sample recurring location','Urgent','Cleaning Assigned','Synthetic demo data');

INSERT INTO shops (shop_name,area,cleanliness_status,last_inspection,note) VALUES
('Demo Shop 1','Sample Commercial Area','Good',CURDATE(),'Fictional demonstration record'),
('Demo Shop 2','Sample Market Road','Needs Attention',CURDATE(),'Fictional demonstration record');

INSERT INTO residential_streets (street_name,area,household_count,cleanliness_status,segregation_status) VALUES
('Sample Street 1','Sample Residential Area',20,'Good','Practicing'),
('Sample Street 2','Sample Residential Area',15,'Needs Attention','Needs Improvement');

INSERT INTO violation_records (subject_type,subject_name,location,incident_note,verification_status,warning_stage,resolution_status) VALUES
('Public location','Demo incident','Sample Public Area','Fictional record to demonstrate review workflow','Unverified','None','Open');

INSERT INTO green_spaces (site_name,area,activity,trees_planned,trees_planted,maintenance_status) VALUES
('Sample Green Site','Sample Area, Hubballi','Tree plantation proposal',25,0,'Planned');
