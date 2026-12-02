# Software Engineering & SDLC Report
**Project:** Poorna Pragna Medical and Neuro Centre — Doctor Appointment & Clinic Management System

---

## 1. Software Requirements Specification (Summary)
- **FR-1:** Public clinic portal displaying Neurology & General Medicine specialists, live OPD queue status, and quick slot availability checker.
- **FR-2:** Patient registration, login, password reset/change, online appointment booking with double-booking prevention, and printable Payment & Rx slips.
- **FR-3:** Doctor consultation portal with chronological patient queue, Live OPD Token control (`Next Patient` / `Call Token`), Vitals/Diagnosis/Prescription editor, and date blocking.
- **FR-4:** Admin/Receptionist console with patient search, walk-in booking, doctor/schedule/availability management, payment tracking, and AI Admin Assistant.
- **NFR-1:** Password hashing via Werkzeug (`PBKDF2-SHA256`), role-based session access control, and responsive mobile/desktop UI.

---

## 2. Five Subject Areas Mapping (Gate 0 Checklist)
| Subject Area | Implementation in `C:\doctor` |
| :--- | :--- |
| **1. Database Management Systems** | `schema.sql`, `db.py`, `clinic.db` — 6 tables (`patients`, `doctors`, `admins`, `appointments`, `doctor_blocked_dates`, `clinic_settings`), Primary & Foreign Keys (`ON DELETE CASCADE`), `CHECK` & `UNIQUE` constraints, partial unique index `idx_unique_active_slot`, transactional commits, and SQL `JOIN` / aggregate queries. |
| **2. Data Structures & Programming** | `dsa.py` — Hand-built `PatientQueue` (singly linked-list FIFO queue with O(1) enqueue/dequeue), `merge_sort_appointments()` (O(n log n) Merge Sort for chronological slot ordering), and `binary_search_by_token()` (O(log n) token search). |
| **3. Web Technologies** | `app.py`, `templates/`, `static/` — Flask HTTP routes (`GET`/`POST`), JSON REST endpoints (`/api/available-slots`, `/api/live-token`, `/admin/assistant`), server-side validation, and `@login_required(role=...)` access control. |
| **4. Software Engineering & SDLC** | Git version control (`.git`), `tests/test_app.py` (`unittest` suite), `docs/SDLC_REPORT.md`, and `README.md`. |
| **5. Object-Oriented Programming** | `models.py` — `User` base class with `Patient`, `Doctor`, and `Admin` subclasses (inheritance & polymorphic `dashboard_endpoint()`), `build_user_from_row()` factory, and custom `ClinicError` / `BookingConflictError` exceptions. |

---

## 3. Defect Log
| ID | Defect Description | Root Cause | Resolution | Status |
| :--- | :--- | :--- | :--- | :--- |
| **DEF-01** | Hero CTA & filter buttons unclickable on initial 3D orbit layout | `#stage` overlay (`z-index: 50`) sat above `.hero-copy` (`z-index: 40`) | Raised `.hero-copy` z-index above stage while keeping `pointer-events: none` on wrapper | Fixed |
| **DEF-02** | Newly added doctors had empty Today's Queue on `/doctor/dashboard` | Initial seed data only populated earlier dates | Seeded active today appointments for all 5 doctors and enabled Rx editing on upcoming rows | Fixed |
| **DEF-03** | Consultation schedule text cluttered doctor headers & cards | `available_days` and `start_time`/`end_time` rendered in UI headers | Removed schedule text from visible doctor headers/cards while keeping slot generation intact | Fixed |
| **DEF-04** | Temporary tunnel URLs expired/rotated during remote phone testing | Free `localhost.run` / `serveo` tunnels throttle or expire on idle | Added `Procfile` + `gunicorn` + `doctor_deploy.zip` for permanent cloud hosting | Resolved |

---

## 4. Test Execution
Run the automated test suite from `C:\doctor`:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
