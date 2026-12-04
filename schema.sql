CREATE DATABASE IF NOT EXISTS medquery_ai;
USE medquery_ai;

SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS audit_logs;
DROP TABLE IF EXISTS medical_reports;
DROP TABLE IF EXISTS consultations;
DROP TABLE IF EXISTS appointments;
DROP TABLE IF EXISTS patient_reports;
DROP TABLE IF EXISTS patients;
DROP TABLE IF EXISTS doctors;
DROP TABLE IF EXISTS diseases;
DROP TABLE IF EXISTS disease_subcategories;
DROP TABLE IF EXISTS disease_categories;
DROP TABLE IF EXISTS hospitals;
DROP TABLE IF EXISTS users;

-- 1. Users Table (Role-Based Access Control)
CREATE TABLE users (
    id INT PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('Admin', 'Doctor', 'Patient') NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 2. Hospitals Table
CREATE TABLE hospitals (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(150) NOT NULL,
    address VARCHAR(255),
    city VARCHAR(100) NOT NULL,
    contact_phone VARCHAR(20)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3. Disease Categories & Subcategories
CREATE TABLE disease_categories (
    id INT PRIMARY KEY AUTO_INCREMENT,
    category_name VARCHAR(100) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE disease_subcategories (
    id INT PRIMARY KEY AUTO_INCREMENT,
    category_id INT NOT NULL,
    subcategory_name VARCHAR(100) NOT NULL,
    FOREIGN KEY (category_id) REFERENCES disease_categories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE diseases (
    id INT PRIMARY KEY AUTO_INCREMENT,
    subcategory_id INT NOT NULL,
    disease_name VARCHAR(150) NOT NULL,
    FOREIGN KEY (subcategory_id) REFERENCES disease_subcategories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 4. Doctors Table
CREATE TABLE doctors (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT UNIQUE,
    hospital_id INT,
    name VARCHAR(100) NOT NULL,
    specialization VARCHAR(100) NOT NULL,
    phone VARCHAR(20),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 5. Patients Table
CREATE TABLE patients (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT UNIQUE,
    patient_code VARCHAR(50) UNIQUE NOT NULL,
    hospital_id INT,
    disease_id INT,
    name VARCHAR(100) NOT NULL,
    age INT NOT NULL,
    gender VARCHAR(20) NOT NULL,
    phone VARCHAR(20),
    email VARCHAR(150),
    address VARCHAR(255),
    city VARCHAR(100) NOT NULL,
    emergency_contact VARCHAR(100),
    allergies VARCHAR(255),
    registration_date DATE NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE SET NULL,
    FOREIGN KEY (disease_id) REFERENCES diseases(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 6. Consultations Table (Chronological Patient Medical History)
CREATE TABLE consultations (
    id INT PRIMARY KEY AUTO_INCREMENT,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    hospital_id INT NOT NULL,
    disease_id INT NOT NULL,
    symptoms TEXT,
    diagnosis_notes TEXT NOT NULL,
    prescription TEXT,
    follow_up_date DATE,
    consultation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE,
    FOREIGN KEY (disease_id) REFERENCES diseases(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 7. Medical Reports (File Attachments)
CREATE TABLE medical_reports (
    id INT PRIMARY KEY AUTO_INCREMENT,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    hospital_id INT NOT NULL,
    report_title VARCHAR(200) NOT NULL,
    report_type VARCHAR(100) NOT NULL,
    file_path VARCHAR(500),
    summary TEXT,
    report_date DATE NOT NULL,
    FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 8. Audit Logs Table
CREATE TABLE audit_logs (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT,
    action_type VARCHAR(100) NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET FOREIGN_KEY_CHECKS = 1;

-- Default Seed Users (Password for all default users: MedQuery@123)
-- Hash generated using werkzeug pbkdf2:sha256
INSERT INTO users (id, username, email, password_hash, role) VALUES 
(1, 'admin_user', 'admin@medquery.com', 'scrypt:32768:8:1$kG9p9M5E9T4Q$6cf8a5fa6edfb0a90df713f01905380537be6c0bc83a152342be33583ee9bd47169f448c59f0b1b1f0a202bd21482f3ef841fb2b13cb2438332906df9a5dfbf3', 'Admin'),
(2, 'dr_kapoor', 'dr.kapoor@maxhealth.com', 'scrypt:32768:8:1$kG9p9M5E9T4Q$6cf8a5fa6edfb0a90df713f01905380537be6c0bc83a152342be33583ee9bd47169f448c59f0b1b1f0a202bd21482f3ef841fb2b13cb2438332906df9a5dfbf3', 'Doctor'),
(3, 'dr_malhotra', 'dr.malhotra@fortis.com', 'scrypt:32768:8:1$kG9p9M5E9T4Q$6cf8a5fa6edfb0a90df713f01905380537be6c0bc83a152342be33583ee9bd47169f448c59f0b1b1f0a202bd21482f3ef841fb2b13cb2438332906df9a5dfbf3', 'Doctor'),
(4, 'ravi_sharma', 'ravi.sharma@gmail.com', 'scrypt:32768:8:1$kG9p9M5E9T4Q$6cf8a5fa6edfb0a90df713f01905380537be6c0bc83a152342be33583ee9bd47169f448c59f0b1b1f0a202bd21482f3ef841fb2b13cb2438332906df9a5dfbf3', 'Patient'),
(5, 'anita_verma', 'anita.verma@gmail.com', 'scrypt:32768:8:1$kG9p9M5E9T4Q$6cf8a5fa6edfb0a90df713f01905380537be6c0bc83a152342be33583ee9bd47169f448c59f0b1b1f0a202bd21482f3ef841fb2b13cb2438332906df9a5dfbf3', 'Patient');

INSERT INTO hospitals (id, name, address, city, contact_phone) VALUES 
(1, 'Max Healthcare', 'Press Enclave Road, Saket', 'Delhi', '+91-11-26515050'),
(2, 'Fortis Hospital', 'Sector 62', 'Noida', '+91-120-4300222'),
(3, 'Apollo Hospital', 'Sarita Vihar', 'Delhi', '+91-11-71791090'),
(4, 'Metro Hospital', 'Garh Road', 'Meerut', '+91-121-2600500');

INSERT INTO disease_categories (id, category_name) VALUES 
(1, 'Cardiovascular System'),
(2, 'Respiratory System'),
(3, 'Endocrine & Metabolic');

INSERT INTO disease_subcategories (id, category_id, subcategory_name) VALUES 
(1, 1, 'Hypertensive Diseases'),
(2, 1, 'Ischemic Heart Diseases'),
(3, 2, 'Chronic Lower Respiratory'),
(4, 3, 'Glucose Regulation Disorders');

INSERT INTO diseases (id, subcategory_id, disease_name) VALUES 
(1, 1, 'Essential Primary Hypertension'),
(2, 2, 'Coronary Artery Disease'),
(3, 3, 'Bronchial Asthma'),
(4, 3, 'Chronic Obstructive Pulmonary Disease (COPD)'),
(5, 4, 'Type 2 Diabetes Mellitus');

INSERT INTO doctors (id, user_id, hospital_id, name, specialization, phone) VALUES 
(1, 2, 1, 'Dr. Meera Kapoor', 'Cardiology', '+91-9810012345'),
(2, 3, 2, 'Dr. Arjun Malhotra', 'Endocrinology', '+91-9810054321');

INSERT INTO patients (id, user_id, patient_code, hospital_id, disease_id, name, age, gender, phone, email, address, city, emergency_contact, allergies, registration_date) VALUES 
(1, 4, 'PAT-2026-001', 1, 1, 'Ravi Sharma', 54, 'Male', '+91-9871112233', 'ravi.sharma@gmail.com', 'A-12 Connaught Place', 'Delhi', '+91-9871112234', 'Penicillin', '2026-10-01'),
(2, 5, 'PAT-2026-002', 2, 5, 'Anita Verma', 61, 'Female', '+91-9872223344', 'anita.verma@gmail.com', 'B-45 Sector 15', 'Noida', '+91-9872223345', 'Dust, Sulfa Drugs', '2026-10-05'),
(3, NULL, 'PAT-2026-003', 4, 3, 'Mohan Das', 58, 'Male', '+91-9873334455', 'mohan.das@gmail.com', '12 Shastri Nagar', 'Meerut', '+91-9873334456', 'None', '2026-10-10'),
(4, NULL, 'PAT-2026-004', 1, 2, 'Priya Singh', 34, 'Female', '+91-9874445566', 'priya.singh@gmail.com', 'C-88 South Ext', 'Delhi', '+91-9874445567', 'Peanuts', '2026-10-12');

INSERT INTO consultations (id, patient_id, doctor_id, hospital_id, disease_id, symptoms, diagnosis_notes, prescription, follow_up_date, consultation_date) VALUES 
(1, 1, 1, 1, 1, 'High BP, Dizziness', 'Stage 2 Hypertension observed. Advised low sodium diet.', 'Amlodipine 5mg - Once daily for 30 days', '2026-11-15', '2026-10-15 10:30:00'),
(2, 2, 2, 2, 5, 'Increased thirst, Fatigue', 'HbA1c level is 7.8%. Adjusted insulin dosage.', 'Metformin 500mg - Twice daily after meals', '2026-11-18', '2026-10-18 11:15:00');

INSERT INTO medical_reports (id, patient_id, doctor_id, hospital_id, report_title, report_type, summary, report_date) VALUES
(1, 1, 1, 1, 'Echocardiogram & ECG Summary', 'Cardiology Report', 'Normal sinus rhythm. Mild left ventricular hypertrophy.', '2026-10-15'),
(2, 2, 2, 2, 'Fasting Blood Sugar & HbA1c Panel', 'Lab Test', 'Fasting Blood Sugar: 142 mg/dL, HbA1c: 7.8%', '2026-10-18');