-- ============================================================================
-- AI-POWERED CAMPUS LOST-AND-FOUND AND INTELLIGENT ITEM RECOVERY SYSTEM
-- MySQL 8.x Relational Database Schema
-- ============================================================================

CREATE DATABASE IF NOT EXISTS campus_lost_found
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE campus_lost_found;

-- 1. DEPARTMENTS
CREATE TABLE IF NOT EXISTS departments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL UNIQUE,
  code VARCHAR(20) NOT NULL UNIQUE,
  office_location VARCHAR(200) DEFAULT NULL,
  contact_email VARCHAR(150) DEFAULT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. CATEGORIES
CREATE TABLE IF NOT EXISTS categories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  description VARCHAR(255) DEFAULT NULL,
  icon VARCHAR(50) DEFAULT 'package',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 3. USERS
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  full_name VARCHAR(120) NOT NULL,
  email VARCHAR(160) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('student', 'faculty', 'dept_admin', 'main_admin') NOT NULL DEFAULT 'student',
  department_id INT DEFAULT NULL,
  roll_or_employee_id VARCHAR(60) DEFAULT NULL,
  phone VARCHAR(25) DEFAULT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_users_department
    FOREIGN KEY (department_id) REFERENCES departments(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_users_role (role),
  INDEX idx_users_dept (department_id)
) ENGINE=InnoDB;

-- 4. LOST ITEMS
CREATE TABLE IF NOT EXISTS lost_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  category_id INT NOT NULL,
  department_id INT DEFAULT NULL,
  item_name VARCHAR(150) NOT NULL,
  description TEXT NOT NULL,
  color VARCHAR(60) DEFAULT NULL,
  brand VARCHAR(100) DEFAULT NULL,
  date_lost DATE NOT NULL,
  location_lost VARCHAR(200) NOT NULL,
  image_filename VARCHAR(255) DEFAULT NULL,
  private_identifying_details TEXT DEFAULT NULL COMMENT 'Kept private for ownership verification',
  status ENUM(
    'Reported',
    'Potential Match',
    'Claim Submitted',
    'Under Verification',
    'Approved',
    'Returned',
    'Closed'
  ) NOT NULL DEFAULT 'Reported',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_lost_user
    FOREIGN KEY (user_id) REFERENCES users(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_lost_category
    FOREIGN KEY (category_id) REFERENCES categories(id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_lost_department
    FOREIGN KEY (department_id) REFERENCES departments(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_lost_status (status),
  INDEX idx_lost_category (category_id),
  INDEX idx_lost_date (date_lost),
  INDEX idx_lost_dept (department_id)
) ENGINE=InnoDB;

-- 5. FOUND ITEMS
CREATE TABLE IF NOT EXISTS found_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  category_id INT NOT NULL,
  department_id INT DEFAULT NULL,
  item_name VARCHAR(150) NOT NULL,
  description TEXT NOT NULL,
  color VARCHAR(60) DEFAULT NULL,
  brand VARCHAR(100) DEFAULT NULL,
  date_found DATE NOT NULL,
  location_found VARCHAR(200) NOT NULL,
  current_custody_location VARCHAR(200) DEFAULT 'Central Lost & Found Desk',
  image_filename VARCHAR(255) DEFAULT NULL,
  private_identifying_details TEXT DEFAULT NULL COMMENT 'Private verification traits visible only to admins',
  status ENUM(
    'Reported',
    'Potential Match',
    'Claim Submitted',
    'Under Verification',
    'Approved',
    'Returned',
    'Closed'
  ) NOT NULL DEFAULT 'Reported',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_found_user
    FOREIGN KEY (user_id) REFERENCES users(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_found_category
    FOREIGN KEY (category_id) REFERENCES categories(id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_found_department
    FOREIGN KEY (department_id) REFERENCES departments(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_found_status (status),
  INDEX idx_found_category (category_id),
  INDEX idx_found_date (date_found),
  INDEX idx_found_dept (department_id)
) ENGINE=InnoDB;

-- 6. ITEM MATCHES (AI-generated similarity candidates)
CREATE TABLE IF NOT EXISTS item_matches (
  id INT AUTO_INCREMENT PRIMARY KEY,
  lost_item_id INT NOT NULL,
  found_item_id INT NOT NULL,
  text_similarity DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  tfidf_cosine_score DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  rapidfuzz_score DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  image_similarity DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  category_similarity DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  location_similarity DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  date_similarity DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  overall_score DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  image_engine VARCHAR(60) NOT NULL DEFAULT 'none',
  matching_reasons TEXT NOT NULL,
  status ENUM('Suggested', 'Reviewed', 'Claimed', 'Dismissed') NOT NULL DEFAULT 'Suggested',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT uq_lost_found_match UNIQUE (lost_item_id, found_item_id),
  CONSTRAINT fk_match_lost
    FOREIGN KEY (lost_item_id) REFERENCES lost_items(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_match_found
    FOREIGN KEY (found_item_id) REFERENCES found_items(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  INDEX idx_match_score (overall_score DESC)
) ENGINE=InnoDB;

-- 7. CLAIMS (ownership verification workflow)
CREATE TABLE IF NOT EXISTS claims (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claimant_id INT NOT NULL,
  found_item_id INT NOT NULL,
  lost_item_id INT DEFAULT NULL,
  match_id INT DEFAULT NULL,
  proof_description TEXT NOT NULL,
  identifying_answers TEXT DEFAULT NULL,
  additional_evidence_request TEXT DEFAULT NULL,
  additional_evidence_response TEXT DEFAULT NULL,
  evidence_image_filename VARCHAR(255) DEFAULT NULL,
  status ENUM(
    'Pending',
    'Under Verification',
    'Evidence Requested',
    'Approved',
    'Rejected',
    'Returned',
    'Closed'
  ) NOT NULL DEFAULT 'Pending',
  reviewed_by INT DEFAULT NULL,
  admin_notes TEXT DEFAULT NULL,
  reviewed_at TIMESTAMP NULL DEFAULT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_claim_claimant
    FOREIGN KEY (claimant_id) REFERENCES users(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_claim_found
    FOREIGN KEY (found_item_id) REFERENCES found_items(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_claim_lost
    FOREIGN KEY (lost_item_id) REFERENCES lost_items(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_claim_match
    FOREIGN KEY (match_id) REFERENCES item_matches(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_claim_reviewer
    FOREIGN KEY (reviewed_by) REFERENCES users(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_claims_status (status),
  INDEX idx_claims_claimant (claimant_id)
) ENGINE=InnoDB;

-- 8. NOTIFICATIONS
CREATE TABLE IF NOT EXISTS notifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  title VARCHAR(160) NOT NULL,
  message TEXT NOT NULL,
  type ENUM('match', 'claim', 'status', 'system', 'evidence') NOT NULL DEFAULT 'system',
  related_entity_type VARCHAR(40) DEFAULT NULL,
  related_entity_id INT DEFAULT NULL,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_notif_user
    FOREIGN KEY (user_id) REFERENCES users(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  INDEX idx_notif_user_read (user_id, is_read),
  INDEX idx_notif_created (created_at DESC)
) ENGINE=InnoDB;

-- 9. RECOVERY RECORDS (immutable audit trail of status transitions & handovers)
CREATE TABLE IF NOT EXISTS recovery_records (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_type ENUM('lost', 'found') NOT NULL,
  lost_item_id INT DEFAULT NULL,
  found_item_id INT DEFAULT NULL,
  claim_id INT DEFAULT NULL,
  previous_status VARCHAR(40) DEFAULT NULL,
  new_status VARCHAR(40) NOT NULL,
  handled_by INT DEFAULT NULL,
  handover_location VARCHAR(200) DEFAULT NULL,
  recipient_name VARCHAR(120) DEFAULT NULL,
  verification_code VARCHAR(40) DEFAULT NULL,
  notes TEXT DEFAULT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_rec_lost
    FOREIGN KEY (lost_item_id) REFERENCES lost_items(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_rec_found
    FOREIGN KEY (found_item_id) REFERENCES found_items(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_rec_claim
    FOREIGN KEY (claim_id) REFERENCES claims(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_rec_handler
    FOREIGN KEY (handled_by) REFERENCES users(id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  INDEX idx_recovery_created (created_at DESC)
) ENGINE=InnoDB;
