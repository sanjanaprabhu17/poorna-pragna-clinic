# Poorna Pragna Medical and Neuro Centre — Doctor Appointment & Clinic Management System

A full-stack web application built with **Python (Flask)**, **SQLite**, and **HTML5/CSS3/JavaScript** for **Poorna Pragna Medical and Neuro Centre** (*Empire Square, Hosur - Unkal Bypass Rd, Shirur Park, Vidya Nagar, Hubballi, Karnataka 580021*).

## Folder Structure

```
c:\doctor\
├── app.py                     # Flask application, routes, role-based auth, live token & AI assistant
├── db.py                      # SQLite connection, schema init, migrations & sample data seeder
├── schema.sql                 # Complete SQLite schema (PKs, FKs, unique slot index, clinic_settings)
├── clinic.db                  # SQLite database (auto-created/migrated on startup)
├── requirements.txt           # Python dependencies (Flask, Werkzeug)
├── static/
│   ├── css/
│   │   ├── home_modern.css    # Modern healthcare homepage styles (#F8FAFC, #0F766E)
│   │   └── style.css          # Shared dashboard, forms, print slips & AI assistant styles
│   ├── js/
│   │   ├── home_modern.js     # Quick appointment finder, department filter tabs & live OPD polling
│   │   └── app.js             # Dynamic time-slot loader & past-date guard
│   └── images/
│       └── logo.jpg           # Official Poorna Pragna Medical & Neuro Centre logo
└── templates/
    ├── base.html              # Shared navbar, flash alerts & footer
    ├── index.html             # Modern healthcare homepage, Live OPD strip & Specialists grid
    ├── login.html             # Split-screen animated portal login (Patient / Doctor / Admin)
    ├── register.html          # Patient registration
    ├── book.html              # Appointment booking form with smart slot validation
    ├── appointment_slip.html  # Printable Appointment & Payment Receipt Slip
    ├── prescription_slip.html # Printable Doctor Prescription (Rx) Slip
    ├── patient_dashboard.html # Upcoming/past appointments, diagnosis, Rx & slip downloads
    ├── doctor_dashboard.html  # Chronological queue, vitals/diagnosis/Rx editor, date blocking
    └── admin_dashboard.html   # 5-tab console, Patient Search, Live OPD Token, Billing & AI Assistant
```

## Core Features

1. **Modern Homepage (`/`)**:
   - Sticky navbar with clinic logo, live OPD token pill, Login & Register actions.
   - Split-screen hero with Quick Appointment Finder (checks live slots via `/api/available-slots`).
   - Live OPD Queue status strip (auto-refreshes every 10s via `/api/live-token`).
   - Department-filterable Specialists grid (`All Specialists`, `Neurology`, `General Medicine`) with real-time `Available` / `Not Available` status.
2. **Patient Module (`/register`, `/login`, `/book`, `/patient/dashboard`)**:
   - Secure registration & login with password hashing (`Werkzeug`).
   - Smart booking validation preventing past dates, off-days, blocked dates, and double-booking.
   - Instant unique Token Number (`PPMNC-YYYYMMDD-XXX`) and separate printable **Payment Slip** & **Rx Prescription Slip**.
3. **Doctor Module (`/doctor/dashboard`)**:
   - Today's chronological patient queue with **Vitals**, **Diagnosed Illness**, **Prescription (Rx)**, **Clinical Notes**, and **Follow-Up Date**.
   - **Mark Completed** automatically advances the Live OPD Token.
   - Block/unblock unavailable dates.
4. **Admin / Receptionist Module (`/admin/dashboard`)**:
   - **Always-visible Patient Search** (by name, phone, email, token, illness, or prescription) & **Live OPD Token** updater.
   - **5 Dedicated Sections**: Patient Records & Slips, Add Walk-In Appointment, Add New Doctor, Manage Appointments & Payments (Cash/UPI/Card + Illness & Rx), and Manage Weekly Schedules (Save / Not Available / Delete).
   - **Clinic AI Admin Assistant**: Floating assistant answering natural-language admin questions using live database context.

## Local Setup & Run Instructions

1. **Activate the virtual environment**:
   ```powershell
   cd c:\doctor
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install dependencies** (if not already installed):
   ```powershell
   pip install -r requirements.txt
   ```
3. **Start the server**:
   ```powershell
   python app.py
   ```
   Open **http://127.0.0.1:5000** in your browser.

## Login Credentials (Evaluation)

| Role | Email | Password |
| :--- | :--- | :--- |
| **Admin / Receptionist** | `admin@poornapragna.in` | `Admin@123` |
| **Doctor (Dr. Pradeep Kallollimath)** | `pradeep@poornapragna.in` | `Doctor@123` |
| **Doctor (Dr. Raghavendra Kulkarni)** | `raghavendra@poornapragna.in` | `Doctor@123` |
| **Doctor (Dr. Sneha Deshpande)** | `sneha@poornapragna.in` | `Doctor@123` |
| **Doctor (Dr. Arvind Joshi)** | `arvind@poornapragna.in` | `Doctor@123` |
| **Doctor (Dr. Meenakshi Patil)** | `meenakshi@poornapragna.in` | `Doctor@123` |
| **Patient (Rahul Sharma)** | `rahul@example.com` | `Patient@123` |
