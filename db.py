import os
import sqlite3
from datetime import date, datetime, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "clinic.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

DAY_ABBR = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def get_db():
    """Return a SQLite connection with row_factory and foreign keys enabled."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def generate_time_slots(start_time_str: str, end_time_str: str, duration_mins: int = 30):
    """Generate formatted 12-hour time slot strings (e.g., '10:00 AM') between start and end."""
    start_dt = datetime.strptime(start_time_str, "%H:%M")
    end_dt = datetime.strptime(end_time_str, "%H:%M")
    slots = []
    current = start_dt
    while current + timedelta(minutes=duration_mins) <= end_dt:
        slots.append(current.strftime("%I:%M %p").lstrip("0"))
        current += timedelta(minutes=duration_mins)
    return slots


def slot_sort_key(slot_str: str):
    """Convert '10:00 AM' or '02:30 PM' to a time object for chronological sorting."""
    try:
        return datetime.strptime(slot_str.strip(), "%I:%M %p").time()
    except ValueError:
        return datetime.strptime("11:59 PM", "%I:%M %p").time()


def generate_patient_uid(conn) -> str:
    """Generate a unique Patient ID like PPMNC-P0001."""
    row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM patients").fetchone()
    seq = row[0] if row else 1
    while True:
        candidate = f"PPMNC-P{seq:04d}"
        exists = conn.execute("SELECT 1 FROM patients WHERE patient_uid = ?", (candidate,)).fetchone()
        if not exists:
            return candidate
        seq += 1


def generate_token_number(conn, appt_date_str: str) -> str:
    """Generate a unique appointment token like PPMNC-20261126-001."""
    compact_date = appt_date_str.replace("-", "")
    prefix = f"PPMNC-{compact_date}-"
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM appointments WHERE token_number LIKE ?",
        (prefix + "%",),
    ).fetchone()
    seq = (row["cnt"] if row else 0) + 1
    while True:
        candidate = f"{prefix}{seq:03d}"
        exists = conn.execute(
            "SELECT 1 FROM appointments WHERE token_number = ?", (candidate,)
        ).fetchone()
        if not exists:
            return candidate
        seq += 1


def init_db():
    """Create tables from schema.sql and seed initial data if database is empty."""
    conn = get_db()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Check if already seeded
    admin_count = conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
    if admin_count == 0:
        seed_data(conn)

    # Ensure payment columns exist on existing databases
    cols = {r[1] for r in conn.execute("PRAGMA table_info(appointments)").fetchall()}
    if "payment_status" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'Unpaid'")
    if "payment_method" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN payment_method TEXT DEFAULT ''")
    if "payment_amount" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN payment_amount INTEGER NOT NULL DEFAULT 0")
    if "transaction_ref" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN transaction_ref TEXT DEFAULT ''")
    if "paid_at" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN paid_at TIMESTAMP")
    if "vitals" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN vitals TEXT DEFAULT ''")
    if "diagnosis" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN diagnosis TEXT DEFAULT ''")
    if "prescription" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN prescription TEXT DEFAULT ''")
    if "follow_up_date" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN follow_up_date TEXT DEFAULT ''")

    doc_cols = {r[1] for r in conn.execute("PRAGMA table_info(doctors)").fetchall()}
    if "is_available" not in doc_cols:
        conn.execute("ALTER TABLE doctors ADD COLUMN is_available INTEGER NOT NULL DEFAULT 1")

    pat_cols = {r[1] for r in conn.execute("PRAGMA table_info(patients)").fetchall()}
    if "patient_uid" not in pat_cols:
        conn.execute("ALTER TABLE patients ADD COLUMN patient_uid TEXT")
    if "address" not in pat_cols:
        conn.execute("ALTER TABLE patients ADD COLUMN address TEXT DEFAULT ''")
    for p_row in conn.execute("SELECT id FROM patients WHERE patient_uid IS NULL OR patient_uid = ''").fetchall():
        conn.execute("UPDATE patients SET patient_uid = ? WHERE id = ?", (f"PPMNC-P{p_row['id']:04d}", p_row["id"]))
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_patient_uid ON patients(patient_uid)")

    conn.execute(
        "CREATE TABLE IF NOT EXISTS clinic_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    existing_tok = conn.execute(
        "SELECT value FROM clinic_settings WHERE key = 'live_token'"
    ).fetchone()
    if not existing_tok:
        conn.execute(
            "INSERT INTO clinic_settings (key, value) VALUES ('live_token', 'Token #01')"
        )

    conn.commit()
    conn.close()


def seed_data(conn):
    """Insert sample data for Poorna Pragna Medical and Neuro Centre."""
    # 1. Admin / Receptionist
    conn.execute(
        "INSERT INTO admins (name, email, password_hash) VALUES (?, ?, ?)",
        ("Reception Desk (Admin)", "admin@poornapragna.in", generate_password_hash("Admin@123")),
    )

    # 2. Doctors (Neurology & General Medicine)
    doctor_pw = generate_password_hash("Doctor@123")
    doctors = [
        (
            "Dr. Pradeep Kallollimath",
            "pradeep@poornapragna.in",
            doctor_pw,
            "Neurology",
            "MBBS, MD (General Medicine), DM (Neurology - NIMHANS)",
            12,
            750,
            "Mon,Tue,Wed,Thu,Fri,Sat",
            "10:00",
            "17:00",
            30,
            "Consultant Neurophysician & Neurologist specializing in headaches, stroke, epilepsy, nerve pain, and brain & spine disorders.",
        ),
        (
            "Dr. Raghavendra Kulkarni",
            "raghavendra@poornapragna.in",
            doctor_pw,
            "Neurology",
            "MBBS, MD (Medicine), DM (Neurology)",
            16,
            700,
            "Mon,Wed,Thu,Sat",
            "10:00",
            "17:00",
            30,
            "Senior Consultant Neurologist specializing in epilepsy, migraine, movement disorders, and neuro-rehabilitation.",
        ),
        (
            "Dr. Sneha Deshpande",
            "sneha@poornapragna.in",
            doctor_pw,
            "Neurology",
            "MBBS, MD, DNB (Neurology)",
            11,
            650,
            "Tue,Thu,Fri,Sat",
            "10:00",
            "16:00",
            30,
            "Consultant Neurologist with expertise in stroke management, neuropathy, and neuromuscular disorders.",
        ),
        (
            "Dr. Arvind Joshi",
            "arvind@poornapragna.in",
            doctor_pw,
            "General Medicine",
            "MBBS, MD (General Medicine)",
            14,
            400,
            "Mon,Tue,Wed,Thu,Fri,Sat",
            "09:30",
            "13:30",
            30,
            "Senior Physician focusing on diabetes, hypertension, thyroid disorders, and preventive adult care.",
        ),
        (
            "Dr. Meenakshi Patil",
            "meenakshi@poornapragna.in",
            doctor_pw,
            "General Medicine",
            "MBBS, MD (Internal Medicine)",
            9,
            450,
            "Mon,Wed,Fri,Sat",
            "15:00",
            "19:00",
            30,
            "Consultant Physician experienced in infectious diseases, respiratory ailments, and chronic care.",
        ),
    ]
    conn.executemany(
        """
        INSERT INTO doctors (
            name, email, password_hash, specialization, qualification,
            experience_years, consultation_fee, available_days,
            start_time, end_time, slot_duration_mins, bio
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        doctors,
    )

    # 3. Sample Patients
    patient_pw = generate_password_hash("Patient@123")
    patients = [
        ("Rahul Sharma", "rahul@example.com", "9845111222", 34, "Male", patient_pw),
        ("Ananya Desai", "ananya@example.com", "9845333444", 29, "Female", patient_pw),
        ("Basavaraj Hiremath", "basavaraj@example.com", "9448555666", 58, "Male", patient_pw),
    ]
    conn.executemany(
        "INSERT INTO patients (name, email, phone, age, gender, password_hash) VALUES (?, ?, ?, ?, ?, ?)",
        patients,
    )

    # 4. Sample Appointments (Today, Past, and Upcoming)
    today = date.today()
    today_str = today.isoformat()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    tomorrow_str = (today + timedelta(days=1)).isoformat()

    sample_appts = [
        (
            f"PPMNC-{today_str.replace('-', '')}-001",
            1,
            1,
            today_str,
            "10:00 AM",
            "Recurring migraine headaches and mild dizziness since 1 week",
            "",
            "Confirmed",
            0,
        ),
        (
            f"PPMNC-{today_str.replace('-', '')}-002",
            2,
            1,
            today_str,
            "11:30 AM",
            "Tingling sensation in left hand fingers",
            "",
            "Pending",
            0,
        ),
        (
            f"PPMNC-{today_str.replace('-', '')}-003",
            3,
            3,
            today_str,
            "10:30 AM",
            "Routine blood sugar and blood pressure follow-up",
            "",
            "Confirmed",
            0,
        ),
        (
            f"PPMNC-{yesterday_str.replace('-', '')}-001",
            1,
            3,
            yesterday_str,
            "10:00 AM",
            "Seasonal fever and throat irritation",
            "Prescribed paracetamol 650mg SOS and warm saline gargles. Advised rest for 3 days.",
            "Completed",
            0,
        ),
        (
            f"PPMNC-{tomorrow_str.replace('-', '')}-001",
            2,
            2,
            tomorrow_str,
            "11:00 AM",
            "Post-viral fatigue and sleep disturbance consultation",
            "",
            "Confirmed",
            0,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO appointments (
            token_number, patient_id, doctor_id, appointment_date,
            time_slot, symptoms, consultation_notes, status, is_walk_in
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        sample_appts,
    )
