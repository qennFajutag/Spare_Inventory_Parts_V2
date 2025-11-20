-- Create database and tables for Spare Parts Inventory System
CREATE DATABASE IF NOT EXISTS spareparts_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE spareparts_db;

-- Users table (optional auth)
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin','staff') NOT NULL DEFAULT 'staff',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Categories
CREATE TABLE IF NOT EXISTS categories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE
);

-- Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(200) NOT NULL UNIQUE,
  contact VARCHAR(200) NULL,
  email VARCHAR(200) NULL,
  address VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Parts
CREATE TABLE IF NOT EXISTS parts (
  id INT AUTO_INCREMENT PRIMARY KEY,
  part_name VARCHAR(200) NOT NULL,
  category_id INT NOT NULL,
  supplier_id INT NULL,
  supplier_name VARCHAR(200) NULL,
  supplier_contact VARCHAR(200) NULL,
  quantity INT NOT NULL DEFAULT 0,
  price DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  compatibility VARCHAR(255) NULL,
  `condition` ENUM('NEW','USED','REPAIRED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED') NOT NULL DEFAULT 'NEW',
  image_filename VARCHAR(255) NULL,
  added_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_parts_category FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_parts_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL ON UPDATE CASCADE
);

-- Stock movement logs
CREATE TABLE IF NOT EXISTS stock_logs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  part_id INT NOT NULL,
  user_id INT NULL,
  change_type ENUM('in','out') NOT NULL,
  quantity_change INT NOT NULL,
  note VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_logs_part FOREIGN KEY (part_id) REFERENCES parts(id) ON DELETE CASCADE,
  CONSTRAINT fk_logs_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

-- Activity logs (general actions)
CREATE TABLE IF NOT EXISTS activity_logs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  action VARCHAR(50) NOT NULL,
  entity VARCHAR(50) NULL,
  entity_id INT NULL,
  details VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_activity_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

-- Seed categories
INSERT IGNORE INTO categories (id, name) VALUES
(1, 'Computer'), (2, 'Car'), (3, 'Machine');

-- Seed suppliers
INSERT IGNORE INTO suppliers (id, name, contact, email, address) VALUES
(1, 'TechSupplier', 'N/A', 'support@techsupplier.com', '123 Tech St'),
(2, 'AutoParts Co', '555-0100', NULL, '45 Auto Ave'),
(3, 'MachineWorks', 'N/A', 'sales@machineworks.com', '789 Machine Rd');

-- Seed admin user (username: admin, password: admin123) — change after first login
INSERT IGNORE INTO users (id, username, password_hash, role)
VALUES (1, 'admin', '$pbkdf2-sha256$600000$xq2F3Q3utY5euvxxc7j3yg$6r8sKq5r4V0cYp0l9s9fOpm9b0XshvLDSgq8gW2d6D8', 'admin'),
       (2, 'staff', '$pbkdf2-sha256$600000$xq2F3Q3utY5euvxxc7j3yg$6r8sKq5r4V0cYp0l9s9fOpm9b0XshvLDSgq8gW2d6D8', 'staff');

-- Sample parts
INSERT INTO parts (part_name, category_id, supplier_id, supplier_name, supplier_contact, quantity, price, compatibility, image_filename)
VALUES
('SSD 512GB', 1, 1, 'TechSupplier', 'support@techsupplier.com', 10, 59.99, 'Desktop/Laptop', NULL),
('Brake Pad', 2, 2, 'AutoParts Co', '555-0100', 3, 24.50, 'Sedan', NULL),
('Hydraulic Pump', 3, 3, 'MachineWorks', 'sales@machineworks.com', 2, 199.99, 'Model X', NULL);
