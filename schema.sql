-- Poorna Pragna Medical and Neuro Centre
-- Database Schema (SQLite)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_uid TEXT UNIQUE,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    age INTEGER NOT NULL CHECK (age > 0 AND age <= 120),
    gender TEXT NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
    address TEXT DEFAULT '',
    password_hash TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    specialization TEXT NOT NULL,
    qualification TEXT NOT NULL,
    experience_years INTEGER NOT NULL DEFAULT 5,
    consultation_fee INTEGER NOT NULL DEFAULT 500,
    available_days TEXT NOT NULL,      -- Comma-separated e.g. 'Mon,Wed,Thu,Sat'
    start_time TEXT NOT NULL,          -- 24h format e.g. '10:00'
    end_time TEXT NOT NULL,            -- 24h format e.g. '17:00'
    slot_duration_mins INTEGER NOT NULL DEFAULT 30,
    is_available INTEGER NOT NULL DEFAULT 1,
    bio TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS doctor_blocked_dates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id INTEGER NOT NULL,
    blocked_date TEXT NOT NULL,        -- YYYY-MM-DD
    reason TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    UNIQUE (doctor_id, blocked_date)
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_number TEXT NOT NULL UNIQUE,
    patient_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    appointment_date TEXT NOT NULL,    -- YYYY-MM-DD
    time_slot TEXT NOT NULL,           -- e.g. '10:00 AM'
    symptoms TEXT NOT NULL,
    vitals TEXT DEFAULT '',
    diagnosis TEXT DEFAULT '',
    prescription TEXT DEFAULT '',
    consultation_notes TEXT DEFAULT '',
    follow_up_date TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Confirmed', 'Completed', 'Cancelled')),
    is_walk_in INTEGER NOT NULL DEFAULT 0,
    payment_status TEXT NOT NULL DEFAULT 'Unpaid' CHECK (payment_status IN ('Unpaid', 'Paid', 'Refunded')),
    payment_method TEXT DEFAULT '',
    payment_amount INTEGER NOT NULL DEFAULT 0,
    transaction_ref TEXT DEFAULT '',
    paid_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE
);

-- Prevent double-booking of active (non-cancelled) appointments for the same doctor, date, and slot
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_slot
ON appointments (doctor_id, appointment_date, time_slot)
WHERE status != 'Cancelled';

CREATE TABLE IF NOT EXISTS clinic_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
