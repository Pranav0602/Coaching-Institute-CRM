-- =============================================================================
-- Production-Ready 3NF Database Schema (PostgreSQL DDL)
-- Coaching Institute CRM / ERP
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. ROLE Table
CREATE TABLE roles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    description TEXT
);

-- 2. BRANCH Table
CREATE TABLE branches (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(20) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    city VARCHAR(100) NOT NULL,
    address TEXT NOT NULL,
    phone VARCHAR(20) NOT NULL,
    email VARCHAR(150) NOT NULL,
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. USER Table (Custom User with RBAC)
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    username VARCHAR(150) NOT NULL UNIQUE,
    password VARCHAR(128) NOT NULL,
    email VARCHAR(254) NOT NULL,
    first_name VARCHAR(150),
    last_name VARCHAR(150),
    phone VARCHAR(20),
    role_id UUID REFERENCES roles(id) ON DELETE PROTECT,
    branch_id UUID REFERENCES branches(id) ON DELETE SET NULL,
    cognito_sub VARCHAR(128) UNIQUE,
    profile_picture VARCHAR(500),
    is_active BOOLEAN DEFAULT TRUE,
    is_deleted BOOLEAN DEFAULT FALSE,
    version INT DEFAULT 1,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. COURSE Table
CREATE TABLE courses (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(50) NOT NULL UNIQUE,
    title VARCHAR(150) NOT NULL,
    description TEXT,
    duration_months INT DEFAULT 6,
    total_fee NUMERIC(10, 2) NOT NULL,
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    -- structured checkbox software (+ Mechanical domain) selection; safe defaults
    software_options JSONB DEFAULT '[]'::jsonb,
    mandatory_softwares JSONB DEFAULT '[]'::jsonb,
    selectable_software_count INT NULL,
    domain_options JSONB DEFAULT '[]'::jsonb,
    mandatory_domains JSONB DEFAULT '[]'::jsonb,
    selectable_domain_count INT NULL
);

-- 5. SUBJECT Table
CREATE TABLE subjects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    code VARCHAR(50) NOT NULL,
    title VARCHAR(150) NOT NULL,
    description TEXT,
    CONSTRAINT uk_course_subject UNIQUE (course_id, code)
);

-- 6. BATCH Table
CREATE TABLE batches (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    max_capacity INT DEFAULT 40,
    is_deleted BOOLEAN DEFAULT FALSE
);

-- 6b. COURSE_ENROLMENT Table (Student to Course / Batch roster link)
-- Live Django table: `academics_courseenrolment`
-- History-preserving: many rows per (student, course); at most ONE live row.
-- Status: ACTIVE (ongoing), PENDING (scheduled future), COMPLETED, DROPPED.
CREATE TABLE course_enrolments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    batch_id UUID NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    enrolled_at DATE DEFAULT CURRENT_DATE,
    status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PENDING', 'COMPLETED', 'DROPPED')),
    softwares JSONB DEFAULT '[]'::jsonb,
    is_deleted BOOLEAN DEFAULT FALSE
);
-- partial unique index: one live enrolment per student + course
CREATE UNIQUE INDEX uniq_live_enrolment_student_course
    ON course_enrolments (student_id, course_id)
    WHERE is_deleted = FALSE AND status IN ('ACTIVE', 'PENDING');

-- 7. STUDENT_PROFILE Table
-- NOTE: this file is a human-readable reference schema. The live Django table
-- is `users_profiles_studentprofile` (app label + model name, no explicit
-- db_table); the same mapping applies to the other tables below.
CREATE TABLE student_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    reg_no VARCHAR(50) NOT NULL UNIQUE,
    course_id UUID REFERENCES courses(id) ON DELETE SET NULL,
    batch_id UUID REFERENCES batches(id) ON DELETE SET NULL,
    dob DATE,
    gender VARCHAR(10) CHECK (gender IN ('MALE', 'FEMALE', 'OTHER')),
    blood_group VARCHAR(10),
    address TEXT,
    emergency_contact VARCHAR(20),
    secondary_phone VARCHAR(20),
    college_name VARCHAR(200) NOT NULL DEFAULT '',
    guardian_name VARCHAR(150),
    guardian_phone VARCHAR(20),
    guardian_relationship VARCHAR(50),
    agreed_fee NUMERIC(10, 2) NOT NULL DEFAULT 0,
    fee_notes TEXT,
    documents_url JSONB DEFAULT '[]'::jsonb,
    is_deleted BOOLEAN DEFAULT FALSE
);

-- 8. TEACHER_PROFILE Table
CREATE TABLE teacher_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    employee_id VARCHAR(50) NOT NULL UNIQUE,
    qualification VARCHAR(200),
    specialization VARCHAR(200),
    joining_date DATE DEFAULT CURRENT_DATE
);

-- 9. PARENT_PROFILE & JUNCTION TABLE
CREATE TABLE parent_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    occupation VARCHAR(100),
    relationship_type VARCHAR(50) DEFAULT 'FATHER'
);

CREATE TABLE student_parents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
    parent_id UUID NOT NULL REFERENCES parent_profiles(id) ON DELETE CASCADE,
    is_primary BOOLEAN DEFAULT TRUE,
    CONSTRAINT uk_student_parent UNIQUE (student_id, parent_id)
);

-- 10. LEAD & FOLLOW_UP Tables
CREATE TABLE leads (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(150) NOT NULL,
    email VARCHAR(254) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    target_course VARCHAR(150),
    source VARCHAR(50) DEFAULT 'WALK_IN',
    stage VARCHAR(50) DEFAULT 'New' CHECK (stage IN ('New', 'Contacted', 'Interested', 'Demo Scheduled', 'Demo Attended', 'Admission Pending', 'Admitted', 'Lost')),
    lead_owner_id UUID REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT,
    demo_schedule_date TIMESTAMP WITH TIME ZONE,
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE follow_ups (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    counselor_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scheduled_date TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR(20) DEFAULT 'PENDING',
    remarks TEXT
);

-- 11. TIMETABLE, LECTURE & ATTENDANCE
CREATE TABLE timetables (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    batch_id UUID NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    subject_id UUID NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    teacher_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day_of_week VARCHAR(15) NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    room_number VARCHAR(50) DEFAULT 'Room 101'
);

CREATE TABLE lectures (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    timetable_id UUID NOT NULL REFERENCES timetables(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    topic VARCHAR(200) NOT NULL,
    status VARCHAR(20) DEFAULT 'SCHEDULED'
);

CREATE TABLE attendances (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    lecture_id UUID NOT NULL REFERENCES lectures(id) ON DELETE CASCADE,
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status VARCHAR(20) DEFAULT 'PRESENT' CHECK (status IN ('PRESENT', 'ABSENT', 'LATE', 'EXCUSED')),
    remarks VARCHAR(255),
    CONSTRAINT uk_lecture_student UNIQUE (lecture_id, student_id)
);

-- 12. FINANCE & PAYMENTS
CREATE TABLE fee_structures (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    total_amount NUMERIC(10, 2) NOT NULL,
    deposit_amount NUMERIC(10, 2) NOT NULL,
    num_installments INT DEFAULT 3
);

-- Per-student customized fee plan; scheduled installments reconcile exactly to total_amount.
CREATE TABLE student_fee_plans (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    total_amount NUMERIC(10, 2) NOT NULL DEFAULT 0,
    num_installments INT NOT NULL DEFAULT 1,
    fee_structure_id UUID REFERENCES fee_structures(id) ON DELETE SET NULL,
    created_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    source VARCHAR(30) DEFAULT 'ADMISSION',
    notes TEXT,
    is_deleted BOOLEAN DEFAULT FALSE
);

CREATE TABLE installments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fee_structure_id UUID REFERENCES fee_structures(id) ON DELETE SET NULL,
    fee_plan_id UUID REFERENCES student_fee_plans(id) ON DELETE CASCADE,
    installment_number INT NOT NULL,
    due_date DATE NOT NULL,
    amount NUMERIC(10, 2) NOT NULL,
    status VARCHAR(20) DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PARTIALLY_PAID', 'PAID', 'OVERDUE'))
);

CREATE TABLE payments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    installment_id UUID REFERENCES installments(id) ON DELETE SET NULL,
    amount NUMERIC(10, 2) NOT NULL,
    payment_mode VARCHAR(20) NOT NULL,
    reference_number VARCHAR(100) NOT NULL UNIQUE,
    payment_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    recorded_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    amount_updated_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    amount_updated_at TIMESTAMP WITH TIME ZONE
);

-- Finance-owned snapshot preserving legacy per-student fee adjustments (written by migration; immutable audit).
CREATE TABLE legacy_fee_adjustments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reg_no VARCHAR(50) DEFAULT '',
    original_agreed_fee NUMERIC(10, 2) NOT NULL DEFAULT 0,
    discount_amount NUMERIC(10, 2) NOT NULL DEFAULT 0,
    concession_amount NUMERIC(10, 2) NOT NULL DEFAULT 0,
    scholarship_amount NUMERIC(10, 2) NOT NULL DEFAULT 0,
    effective_billed_fee NUMERIC(10, 2) NOT NULL DEFAULT 0,
    scheduled_total NUMERIC(10, 2) NOT NULL DEFAULT 0,
    billed_total NUMERIC(10, 2) NOT NULL DEFAULT 0,
    total_paid_snapshot NUMERIC(10, 2) NOT NULL DEFAULT 0,
    pending_balance_snapshot NUMERIC(10, 2) NOT NULL DEFAULT 0,
    note TEXT
);

CREATE TABLE receipts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    receipt_number VARCHAR(100) NOT NULL UNIQUE,
    payment_id UUID NOT NULL UNIQUE REFERENCES payments(id) ON DELETE CASCADE,
    issue_date DATE DEFAULT CURRENT_DATE,
    pdf_url VARCHAR(500)
);

CREATE TABLE refunds (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount NUMERIC(10, 2) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(20) DEFAULT 'REQUESTED' CHECK (status IN ('REQUESTED', 'APPROVED', 'REJECTED')),
    processed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    installment_id UUID REFERENCES installments(id) ON DELETE SET NULL
);

-- INDEXES FOR HIGH PERFORMANCE
CREATE INDEX idx_users_role ON users(role_id);
CREATE INDEX idx_users_branch ON users(branch_id);
CREATE INDEX idx_leads_stage ON leads(stage);
CREATE INDEX idx_leads_branch ON leads(branch_id);
CREATE INDEX idx_attendance_lecture ON attendances(lecture_id);
CREATE INDEX idx_payments_reference ON payments(reference_number);
