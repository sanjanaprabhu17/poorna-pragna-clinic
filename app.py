import os
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import (
    DAY_ABBR,
    generate_patient_uid,
    generate_time_slots,
    generate_token_number,
    get_db,
    init_db,
)
from dsa import PatientQueue, merge_sort_appointments
from models import build_user_from_row

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "poorna-pragna-neuro-hubballi-secret-2026")

# Initialize database and seed sample data on startup
init_db()


CLINIC_INFO = {
    "name": "Poorna Pragna Medical and Neuro Centre",
    "short_name": "Poorna Pragna",
    "address": "Empire Square, Hosur - Unkal Bypass Rd, Shirur Park, Vidya Nagar, Hubballi, Karnataka 580021",
    "reception_phone": "+91 836 237 4500",
    "emergency_phone": "+91 98450 12345",
    "email": "care@poornapragna.in",
    "hours": "Mon – Sat: 9:30 AM – 7:00 PM | Emergency: 24/7",
}


@app.context_processor
def inject_clinic_info():
    """Make clinic info, current date, and live OPD token available to all templates."""
    live_token = "Token #01"
    try:
        conn = get_db()
        row = conn.execute("SELECT value FROM clinic_settings WHERE key = 'live_token'").fetchone()
        if row and row["value"]:
            live_token = row["value"]
        conn.close()
    except Exception:
        pass
    return {
        "clinic": CLINIC_INFO,
        "today_iso": date.today().isoformat(),
        "live_token": live_token,
    }


@app.template_filter("fmt_time_24")
def fmt_time_24(time_24_str):
    """Format '10:00' / '17:00' as '10:00 AM' / '5:00 PM'."""
    try:
        return datetime.strptime(time_24_str, "%H:%M").strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return time_24_str


def format_indian_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        return "91" + digits
    return digits


def build_whatsapp_message(patient_name: str, token_number: str, doctor_name: str, time_slot: str) -> str:
    return (
        f"Hello {patient_name}, your appointment token {token_number} with {doctor_name} "
        f"at Poorna Pragna Medical and Neuro Centre, Vidya Nagar, Hubballi is UP NEXT "
        f"(scheduled at {time_slot}). Please visit the clinic now!"
    )


@app.template_filter("whatsapp_url")
def whatsapp_url_filter(appt):
    """Generate a pre-filled wa.me link to alert the patient that their token is next."""
    from urllib.parse import quote
    phone = format_indian_phone(appt["phone"] if "phone" in appt.keys() else appt["patient_phone"])
    doc_name = appt["doctor_name"] if "doctor_name" in appt.keys() else "your doctor"
    msg = build_whatsapp_message(appt["patient_name"], appt["token_number"], doc_name, appt["time_slot"])
    return f"https://wa.me/{phone}?text={quote(msg)}"


def send_whatsapp_alert(phone: str, message: str) -> bool:
    """Send automatic WhatsApp alert via Twilio API if configured; returns True if sent."""
    import base64
    import urllib.parse
    import urllib.request

    sid = os.environ.get("TWILIO_ACCOUNT_SID")
    token = os.environ.get("TWILIO_AUTH_TOKEN")
    from_num = os.environ.get("TWILIO_WHATSAPP_FROM")
    if not (sid and token and from_num):
        return False
    clean_phone = format_indian_phone(phone)
    if not clean_phone:
        return False
    try:
        payload = urllib.parse.urlencode({
            "From": f"whatsapp:{from_num}" if not from_num.startswith("whatsapp:") else from_num,
            "To": f"whatsapp:+{clean_phone}",
            "Body": message,
        }).encode("utf-8")
        auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data=payload,
            headers={"Authorization": f"Basic {auth}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8):
            return True
    except Exception:
        return False


def login_required(role=None):
    """Decorator to enforce session authentication and optional role check."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session or "role" not in session:
                flash("Please log in to continue.", "warning")
                next_target = request.full_path.rstrip("?")
                return redirect(url_for("login", next=next_target))
            if role and session.get("role") != role:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def validate_slot_availability(conn, doctor_id: int, appt_date_str: str, time_slot: str, exclude_appt_id=None):
    """
    Verify that doctor exists, date is >= today, weekday is in doctor's schedule,
    date is not blocked, time_slot is valid, and no active booking exists.
    Returns (is_valid: bool, error_message: str | None).
    """
    doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
    if not doctor:
        return False, "Selected doctor was not found."
    if not doctor["is_available"]:
        return False, f"{doctor['name']} is currently marked as Not Available."

    try:
        appt_date = datetime.strptime(appt_date_str, "%Y-%m-%d").date()
    except ValueError:
        return False, "Invalid appointment date format."

    if appt_date < date.today():
        return False, "Past dates cannot be selected for appointments."

    weekday_abbr = DAY_ABBR[appt_date.weekday()]
    allowed_days = [d.strip() for d in doctor["available_days"].split(",") if d.strip()]
    if weekday_abbr not in allowed_days:
        return False, f"{doctor['name']} is not available on {weekday_abbr} ({doctor['available_days']})."

    blocked = conn.execute(
        "SELECT reason FROM doctor_blocked_dates WHERE doctor_id = ? AND blocked_date = ?",
        (doctor_id, appt_date_str),
    ).fetchone()
    if blocked:
        reason = f" ({blocked['reason']})" if blocked["reason"] else ""
        return False, f"{doctor['name']} is unavailable on {appt_date_str}{reason}."

    valid_slots = generate_time_slots(
        doctor["start_time"], doctor["end_time"], doctor["slot_duration_mins"]
    )
    if time_slot not in valid_slots:
        return False, "Selected time slot is outside the doctor's consultation hours."

    if exclude_appt_id:
        conflict = conn.execute(
            """
            SELECT id FROM appointments
            WHERE doctor_id = ? AND appointment_date = ? AND time_slot = ?
              AND status != 'Cancelled' AND id != ?
            """,
            (doctor_id, appt_date_str, time_slot, exclude_appt_id),
        ).fetchone()
    else:
        conflict = conn.execute(
            """
            SELECT id FROM appointments
            WHERE doctor_id = ? AND appointment_date = ? AND time_slot = ?
              AND status != 'Cancelled'
            """,
            (doctor_id, appt_date_str, time_slot),
        ).fetchone()

    if conflict:
        return False, f"The {time_slot} slot on {appt_date_str} is already booked. Please choose another slot."

    return True, None


# ---------------------------------------------------------------------------
# Public Routes: Home & Auth
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    conn = get_db()
    doctors = conn.execute("SELECT * FROM doctors ORDER BY specialization, id").fetchall()
    conn.close()
    palette = [
        ("#0f5c7a", "#0a4258", "#efe6d4"),
        ("#1f4a3a", "#163629", "#efe6d4"),
        ("#1d4fd6", "#153ba3", "#f4f1ea"),
        ("#c9520f", "#9e3d08", "#141414"),
        ("#6d28d9", "#4c1d95", "#f4f1ea"),
    ]
    tilts = [-14, 11, -8, 15, -11, 9, -16, 12]
    photo_map = {}
    doctors_data = []
    for idx, doc in enumerate(doctors):
        c_bg, c_spine, c_end = palette[idx % len(palette)]
        photo_rel = photo_map.get(doc["email"], "images/logo.jpg")
        doctors_data.append({
            "id": doc["id"],
            "name": doc["name"],
            "specialization": doc["specialization"],
            "qualification": doc["qualification"],
            "experience_years": doc["experience_years"],
            "consultation_fee": doc["consultation_fee"],
            "available_days": doc["available_days"],
            "hours": f"{fmt_time_24(doc['start_time'])} – {fmt_time_24(doc['end_time'])}",
            "bio": doc["bio"] or "Specialist consultation at Poorna Pragna Medical and Neuro Centre.",
            "photo_url": url_for("static", filename=photo_rel),
            "cover": c_bg,
            "spine": c_spine,
            "endpaper": c_end,
            "tilt": tilts[idx % len(tilts)],
        })
    return render_template("index.html", doctors=doctors, doctors_data=doctors_data)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        age_raw = request.form.get("age", "").strip()
        gender = request.form.get("gender", "").strip()
        password = request.form.get("password", "")

        if not all([name, email, phone, age_raw, gender, password]):
            flash("All fields are required.", "danger")
            return render_template("register.html")

        try:
            age = int(age_raw)
            if age <= 0 or age > 120:
                raise ValueError
        except ValueError:
            flash("Please enter a valid age between 1 and 120.", "danger")
            return render_template("register.html")

        if gender not in ("Male", "Female", "Other"):
            flash("Please select a valid gender.", "danger")
            return render_template("register.html")

        conn = get_db()
        existing = conn.execute("SELECT id FROM patients WHERE email = ?", (email,)).fetchone()
        if existing:
            conn.close()
            flash("An account with this email already exists. Please log in.", "warning")
            return redirect(url_for("login", role="patient"))

        patient_uid = generate_patient_uid(conn)
        conn.execute(
            """
            INSERT INTO patients (patient_uid, name, email, phone, age, gender, address, password_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (patient_uid, name, email, phone, age, gender, address, generate_password_hash(password)),
        )
        conn.commit()
        conn.close()
        flash(f"Registration successful! Your Unique Patient ID is {patient_uid}. You can now log in.", "success")
        return redirect(url_for("login", role="patient"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    selected_role = request.args.get("role", "patient")
    if request.method == "POST":
        role = request.form.get("role", "patient")
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        selected_role = role

        table_map = {
            "patient": "patients",
            "doctor": "doctors",
            "admin": "admins",
        }
        if role not in table_map:
            flash("Invalid role selected.", "danger")
            return render_template("login.html", selected_role=selected_role)

        conn = get_db()
        user = conn.execute(
            f"SELECT * FROM {table_map[role]} WHERE email = ?", (email,)
        ).fetchone()
        conn.close()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html", selected_role=selected_role)

        domain_user = build_user_from_row(role, user)
        session.clear()
        session["user_id"] = domain_user.id
        session["role"] = domain_user.role
        session["user_name"] = domain_user.name

        flash(f"Welcome back, {domain_user.name}!", "success")
        next_url = request.args.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)

        return redirect(url_for(domain_user.dashboard_endpoint()))

    return render_template("login.html", selected_role=selected_role)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        role = request.form.get("role", "patient").strip()
        email = request.form.get("email", "").strip().lower()
        verify_value = request.form.get("verify_value", "").strip()
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")

        table_map = {
            "patient": "patients",
            "doctor": "doctors",
            "admin": "admins",
        }
        if role not in table_map:
            flash("Invalid account role.", "danger")
            return render_template("forgot_password.html")

        if not new_pw or len(new_pw) < 6:
            flash("New password must be at least 6 characters.", "danger")
            return render_template("forgot_password.html")

        if new_pw != confirm_pw:
            flash("Passwords do not match.", "danger")
            return render_template("forgot_password.html")

        conn = get_db()
        user = conn.execute(
            f"SELECT * FROM {table_map[role]} WHERE email = ?", (email,)
        ).fetchone()
        if not user:
            conn.close()
            flash("No account found with that email for the selected role.", "danger")
            return render_template("forgot_password.html")

        if role == "patient":
            if user["phone"].strip() != verify_value:
                conn.close()
                flash("Phone number does not match our records.", "danger")
                return render_template("forgot_password.html")
        else:
            clinic_reset_code = os.environ.get("CLINIC_RESET_CODE", "PPMNC2026")
            if verify_value != clinic_reset_code:
                conn.close()
                flash("Invalid Clinic Security Reset Code.", "danger")
                return render_template("forgot_password.html")

        conn.execute(
            f"UPDATE {table_map[role]} SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_pw), user["id"]),
        )
        conn.commit()
        conn.close()
        flash("Password reset successful! Please sign in with your new password.", "success")
        return redirect(url_for("login", role=role))

    return render_template("forgot_password.html")


@app.route("/change-password", methods=["GET", "POST"])
@login_required()
def change_password():
    if request.method == "POST":
        current_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")

        table_map = {
            "patient": "patients",
            "doctor": "doctors",
            "admin": "admins",
        }
        role = session.get("role")
        uid = session.get("user_id")
        if role not in table_map:
            flash("Invalid session.", "danger")
            return redirect(url_for("index"))

        if not new_pw or len(new_pw) < 6:
            flash("New password must be at least 6 characters.", "danger")
            return render_template("change_password.html")

        if new_pw != confirm_pw:
            flash("New passwords do not match.", "danger")
            return render_template("change_password.html")

        conn = get_db()
        user = conn.execute(
            f"SELECT * FROM {table_map[role]} WHERE id = ?", (uid,)
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], current_pw):
            conn.close()
            flash("Current password is incorrect.", "danger")
            return render_template("change_password.html")

        conn.execute(
            f"UPDATE {table_map[role]} SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_pw), uid),
        )
        conn.commit()
        conn.close()
        flash("Your password has been updated successfully!", "success")

        if role == "patient":
            return redirect(url_for("patient_dashboard"))
        if role == "doctor":
            return redirect(url_for("doctor_dashboard"))
        return redirect(url_for("admin_dashboard"))

    return render_template("change_password.html")


# ---------------------------------------------------------------------------
# API: Dynamic Slot Availability
# ---------------------------------------------------------------------------

@app.route("/api/live-token")
def api_live_token():
    conn = get_db()
    row = conn.execute("SELECT value FROM clinic_settings WHERE key = 'live_token'").fetchone()
    conn.close()
    return jsonify({"live_token": row["value"] if row else "Token #01"})


@app.route("/api/available-slots")
def api_available_slots():
    doctor_id_raw = request.args.get("doctor_id", "")
    appt_date_str = request.args.get("date", "")

    if not doctor_id_raw or not appt_date_str:
        return jsonify({"available": False, "reason": "Doctor and date are required.", "slots": []})

    try:
        doctor_id = int(doctor_id_raw)
        appt_date = datetime.strptime(appt_date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"available": False, "reason": "Invalid doctor or date.", "slots": []})

    if appt_date < date.today():
        return jsonify({"available": False, "reason": "Past dates are disabled.", "slots": []})

    conn = get_db()
    doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
    if not doctor:
        conn.close()
        return jsonify({"available": False, "reason": "Doctor not found.", "slots": []})
    if not doctor["is_available"]:
        conn.close()
        return jsonify({"available": False, "reason": f"{doctor['name']} is currently Not Available.", "slots": []})

    weekday_abbr = DAY_ABBR[appt_date.weekday()]
    allowed_days = [d.strip() for d in doctor["available_days"].split(",") if d.strip()]
    if weekday_abbr not in allowed_days:
        conn.close()
        return jsonify({
            "available": False,
            "reason": f"{doctor['name']} consults only on {doctor['available_days']}.",
            "slots": [],
        })

    blocked = conn.execute(
        "SELECT reason FROM doctor_blocked_dates WHERE doctor_id = ? AND blocked_date = ?",
        (doctor_id, appt_date_str),
    ).fetchone()
    if blocked:
        conn.close()
        reason_text = f" ({blocked['reason']})" if blocked["reason"] else ""
        return jsonify({
            "available": False,
            "reason": f"Doctor has blocked this date{reason_text}.",
            "slots": [],
        })

    all_slots = generate_time_slots(
        doctor["start_time"], doctor["end_time"], doctor["slot_duration_mins"]
    )
    booked_rows = conn.execute(
        """
        SELECT time_slot FROM appointments
        WHERE doctor_id = ? AND appointment_date = ? AND status != 'Cancelled'
        """,
        (doctor_id, appt_date_str),
    ).fetchall()
    conn.close()

    booked_set = {row["time_slot"] for row in booked_rows}
    slots_payload = [{"time": s, "booked": s in booked_set} for s in all_slots]
    return jsonify({"available": True, "reason": "", "slots": slots_payload})


# ---------------------------------------------------------------------------
# Patient Module
# ---------------------------------------------------------------------------

@app.route("/book", methods=["GET", "POST"])
@login_required(role="patient")
def book_appointment():
    conn = get_db()
    doctors = conn.execute("SELECT * FROM doctors ORDER BY specialization, name").fetchall()
    preselect_doctor = request.args.get("doctor_id", type=int)

    if request.method == "POST":
        doctor_id = request.form.get("doctor_id", type=int)
        appt_date_str = request.form.get("appointment_date", "").strip()
        time_slot = request.form.get("time_slot", "").strip()
        symptoms = request.form.get("symptoms", "").strip()

        if not all([doctor_id, appt_date_str, time_slot, symptoms]):
            conn.close()
            flash("Please select a doctor, date, time slot, and enter your symptoms.", "danger")
            return render_template("book.html", doctors=doctors, preselect_doctor=doctor_id)

        ok, err = validate_slot_availability(conn, doctor_id, appt_date_str, time_slot)
        if not ok:
            conn.close()
            flash(err, "danger")
            return render_template("book.html", doctors=doctors, preselect_doctor=doctor_id)

        token_number = generate_token_number(conn, appt_date_str)
        try:
            cur = conn.execute(
                """
                INSERT INTO appointments (
                    token_number, patient_id, doctor_id, appointment_date,
                    time_slot, symptoms, status
                ) VALUES (?, ?, ?, ?, ?, ?, 'Pending')
                """,
                (token_number, session["user_id"], doctor_id, appt_date_str, time_slot, symptoms),
            )
            conn.commit()
            new_id = cur.lastrowid
        except sqlite3.IntegrityError:
            conn.close()
            flash("That slot was just booked by another patient. Please pick a different time.", "danger")
            return render_template("book.html", doctors=doctors, preselect_doctor=doctor_id)

        conn.close()
        flash(f"Appointment booked! Your Token Number is {token_number}.", "success")
        return redirect(url_for("appointment_slip", appt_id=new_id))

    conn.close()
    return render_template("book.html", doctors=doctors, preselect_doctor=preselect_doctor)


@app.route("/appointment/<int:appt_id>/slip")
@login_required()
def appointment_slip(appt_id):
    conn = get_db()
    appt = conn.execute(
        """
        SELECT a.*,
               p.patient_uid, p.name AS patient_name, p.email AS patient_email, p.phone AS patient_phone,
               p.age AS patient_age, p.gender AS patient_gender, p.address AS patient_address,
               d.name AS doctor_name, d.specialization, d.qualification, d.consultation_fee
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
        """,
        (appt_id,),
    ).fetchone()
    conn.close()

    if not appt:
        flash("Appointment not found.", "danger")
        return redirect(url_for("index"))

    role = session.get("role")
    uid = session.get("user_id")
    if role == "patient" and appt["patient_id"] != uid:
        flash("Unauthorized access to appointment slip.", "danger")
        return redirect(url_for("patient_dashboard"))
    if role == "doctor" and appt["doctor_id"] != uid:
        flash("Unauthorized access to appointment slip.", "danger")
        return redirect(url_for("doctor_dashboard"))

    return render_template("appointment_slip.html", appt=appt)


@app.route("/appointment/<int:appt_id>/prescription")
@login_required(role="admin")
def prescription_slip(appt_id):
    conn = get_db()
    appt = conn.execute(
        """
        SELECT a.*,
               p.patient_uid, p.name AS patient_name, p.email AS patient_email, p.phone AS patient_phone,
               p.age AS patient_age, p.gender AS patient_gender, p.address AS patient_address,
               d.name AS doctor_name, d.specialization, d.qualification
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
        """,
        (appt_id,),
    ).fetchone()
    conn.close()

    if not appt:
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    return render_template("prescription_slip.html", appt=appt)


@app.route("/patient/dashboard")
@login_required(role="patient")
def patient_dashboard():
    conn = get_db()
    patient = conn.execute("SELECT * FROM patients WHERE id = ?", (session["user_id"],)).fetchone()
    rows = conn.execute(
        """
        SELECT a.*, d.name AS doctor_name, d.specialization, d.consultation_fee
        FROM appointments a
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.patient_id = ?
        ORDER BY a.appointment_date DESC, a.id DESC
        """,
        (session["user_id"],),
    ).fetchall()
    conn.close()

    today_str = date.today().isoformat()
    upcoming = [r for r in rows if r["appointment_date"] >= today_str and r["status"] in ("Pending", "Confirmed")]
    past = [r for r in rows if r not in upcoming]

    return render_template(
        "patient_dashboard.html",
        patient=patient,
        upcoming=upcoming,
        past=past,
    )


@app.route("/patient/appointment/<int:appt_id>/cancel", methods=["POST"])
@login_required(role="patient")
def patient_cancel_appointment(appt_id):
    conn = get_db()
    appt = conn.execute(
        "SELECT * FROM appointments WHERE id = ? AND patient_id = ?",
        (appt_id, session["user_id"]),
    ).fetchone()
    if not appt:
        conn.close()
        flash("Appointment not found.", "danger")
        return redirect(url_for("patient_dashboard"))

    if appt["status"] in ("Completed", "Cancelled"):
        conn.close()
        flash(f"Cannot cancel an appointment that is already {appt['status']}.", "warning")
        return redirect(url_for("patient_dashboard"))

    conn.execute("UPDATE appointments SET status = 'Cancelled' WHERE id = ?", (appt_id,))
    conn.commit()
    conn.close()
    flash(f"Appointment {appt['token_number']} has been cancelled.", "info")
    return redirect(url_for("patient_dashboard"))


# ---------------------------------------------------------------------------
# Doctor Module
# ---------------------------------------------------------------------------

@app.route("/doctor/dashboard")
@login_required(role="doctor")
def doctor_dashboard():
    doc_id = session["user_id"]
    today_str = date.today().isoformat()
    conn = get_db()

    doctor = conn.execute("SELECT * FROM doctors WHERE id = ?", (doc_id,)).fetchone()
    today_rows = conn.execute(
        """
        SELECT a.*, p.name AS patient_name, p.age, p.gender, p.phone, d.name AS doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.doctor_id = ? AND a.appointment_date = ? AND a.status != 'Cancelled'
        """,
        (doc_id, today_str),
    ).fetchall()

    # Sort today's queue chronologically using hand-built Merge Sort & FIFO PatientQueue
    sorted_today = merge_sort_appointments(today_rows)
    fifo_queue = PatientQueue()
    for row in sorted_today:
        fifo_queue.enqueue(row)
    today_queue = fifo_queue.to_list()

    upcoming_rows = conn.execute(
        """
        SELECT a.*, p.name AS patient_name, p.age, p.gender, p.phone
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        WHERE a.doctor_id = ? AND a.appointment_date > ? AND a.status != 'Cancelled'
        ORDER BY a.appointment_date ASC
        """,
        (doc_id, today_str),
    ).fetchall()

    blocked_dates = conn.execute(
        "SELECT * FROM doctor_blocked_dates WHERE doctor_id = ? AND blocked_date >= ? ORDER BY blocked_date ASC",
        (doc_id, today_str),
    ).fetchall()
    completed_rows = conn.execute(
        """
        SELECT a.*, p.name AS patient_name, p.age, p.gender, p.phone
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        WHERE a.doctor_id = ? AND a.status = 'Completed'
        ORDER BY a.appointment_date DESC, a.id DESC
        LIMIT 30
        """,
        (doc_id,),
    ).fetchall()
    live_row = conn.execute("SELECT value FROM clinic_settings WHERE key = 'live_token'").fetchone()
    current_live_tok = live_row["value"] if live_row else ""
    serving_patient = conn.execute(
        """
        SELECT a.token_number, a.time_slot, a.symptoms,
               p.name AS patient_name, p.age, p.gender, p.phone,
               d.name AS doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.token_number = ?
        LIMIT 1
        """,
        (current_live_tok,),
    ).fetchone()

    next_patient = None
    active_today = [r for r in today_queue if r["status"] in ("Confirmed", "Pending")]
    for idx, r in enumerate(active_today):
        if r["token_number"] == current_live_tok and idx + 1 < len(active_today):
            next_patient = active_today[idx + 1]
            break
    if not next_patient and active_today and active_today[0]["token_number"] != current_live_tok:
        next_patient = active_today[0]

    conn.close()

    doc_stats = {
        "today_total": len(today_queue),
        "today_completed": sum(1 for r in today_queue if r["status"] == "Completed"),
        "upcoming_total": len(upcoming_rows),
        "blocked_total": len(blocked_dates),
    }

    return render_template(
        "doctor_dashboard.html",
        doctor=doctor,
        doc_stats=doc_stats,
        serving_patient=serving_patient,
        next_patient=next_patient,
        today_queue=today_queue,
        upcoming_rows=upcoming_rows,
        completed_rows=completed_rows,
        blocked_dates=blocked_dates,
    )


@app.route("/doctor/appointment/<int:appt_id>/update", methods=["POST"])
@login_required(role="doctor")
def doctor_update_appointment(appt_id):
    vitals = request.form.get("vitals", "").strip()
    diagnosis = request.form.get("diagnosis", "").strip()
    prescription = request.form.get("prescription", "").strip()
    notes = request.form.get("consultation_notes", "").strip()
    follow_up_date = request.form.get("follow_up_date", "").strip()
    mark_completed = request.form.get("mark_completed") == "1"

    conn = get_db()
    appt = conn.execute(
        "SELECT * FROM appointments WHERE id = ? AND doctor_id = ?",
        (appt_id, session["user_id"]),
    ).fetchone()
    if not appt:
        conn.close()
        flash("Appointment not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    new_status = "Completed" if mark_completed else appt["status"]
    conn.execute(
        """
        UPDATE appointments
        SET vitals = ?, diagnosis = ?, prescription = ?,
            consultation_notes = ?, follow_up_date = ?, status = ?
        WHERE id = ?
        """,
        (vitals, diagnosis, prescription, notes, follow_up_date, new_status, appt_id),
    )

    # Auto-advance Live OPD Token when doctor completes an appointment
    if mark_completed:
        next_row = conn.execute(
            """
            SELECT token_number FROM appointments
            WHERE appointment_date = ? AND status IN ('Confirmed', 'Pending') AND id != ?
            ORDER BY id ASC LIMIT 1
            """,
            (date.today().isoformat(), appt_id),
        ).fetchone()
        next_tok = next_row["token_number"] if next_row else appt["token_number"]
        conn.execute(
            "INSERT OR REPLACE INTO clinic_settings (key, value) VALUES ('live_token', ?)",
            (next_tok,),
        )

    conn.commit()
    conn.close()
    flash(f"Updated medical record & prescription for {appt['token_number']}.", "success")
    return redirect(url_for("doctor_dashboard"))


@app.route("/doctor/call-token/<int:appt_id>", methods=["POST"])
@login_required(role="doctor")
def doctor_call_token(appt_id):
    conn = get_db()
    appt = conn.execute(
        """
        SELECT a.token_number, a.time_slot, p.name AS patient_name, p.phone, d.name AS doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ? AND a.doctor_id = ?
        """,
        (appt_id, session["user_id"]),
    ).fetchone()
    if appt:
        conn.execute(
            "INSERT OR REPLACE INTO clinic_settings (key, value) VALUES ('live_token', ?)",
            (appt["token_number"],),
        )
        conn.commit()
        msg = build_whatsapp_message(appt["patient_name"], appt["token_number"], appt["doctor_name"], appt["time_slot"])
        auto_sent = send_whatsapp_alert(appt["phone"], msg)
        extra = " (WhatsApp alert sent automatically!)" if auto_sent else " Click 'WhatsApp' to alert the patient."
        flash(f"Now serving {appt['token_number']} on Live OPD Queue.{extra}", "success")
    conn.close()
    return redirect(url_for("doctor_dashboard"))


@app.route("/doctor/next-token", methods=["POST"])
@login_required(role="doctor")
def doctor_next_token():
    doc_id = session["user_id"]
    today_str = date.today().isoformat()
    conn = get_db()
    cur_row = conn.execute("SELECT value FROM clinic_settings WHERE key = 'live_token'").fetchone()
    current_tok = cur_row["value"] if cur_row else ""

    rows = conn.execute(
        """
        SELECT token_number, time_slot FROM appointments
        WHERE doctor_id = ? AND appointment_date = ? AND status IN ('Confirmed', 'Pending')
        """,
        (doc_id, today_str),
    ).fetchall()
    ordered = merge_sort_appointments(rows)

    if not ordered:
        conn.close()
        flash("No pending or confirmed patients left in today's queue.", "info")
        return redirect(url_for("doctor_dashboard"))

    tokens = [r["token_number"] for r in ordered]
    if current_tok in tokens:
        next_idx = (tokens.index(current_tok) + 1) % len(tokens)
        next_tok = tokens[next_idx]
    else:
        next_tok = tokens[0]

    conn.execute(
        "INSERT OR REPLACE INTO clinic_settings (key, value) VALUES ('live_token', ?)",
        (next_tok,),
    )
    conn.commit()
    conn.close()
    flash(f"Live OPD Queue advanced to {next_tok}.", "success")
    return redirect(url_for("doctor_dashboard"))


@app.route("/doctor/block-date", methods=["POST"])
@login_required(role="doctor")
def doctor_block_date():
    blocked_date = request.form.get("blocked_date", "").strip()
    reason = request.form.get("reason", "").strip()

    if not blocked_date or blocked_date < date.today().isoformat():
        flash("Please choose today or a future date to block.", "danger")
        return redirect(url_for("doctor_dashboard"))

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO doctor_blocked_dates (doctor_id, blocked_date, reason) VALUES (?, ?, ?)",
            (session["user_id"], blocked_date, reason),
        )
        conn.commit()
        flash(f"Blocked {blocked_date} on your schedule.", "success")
    except sqlite3.IntegrityError:
        flash(f"{blocked_date} is already blocked.", "warning")
    finally:
        conn.close()

    return redirect(url_for("doctor_dashboard"))


@app.route("/doctor/unblock-date/<int:block_id>", methods=["POST"])
@login_required(role="doctor")
def doctor_unblock_date(block_id):
    conn = get_db()
    conn.execute(
        "DELETE FROM doctor_blocked_dates WHERE id = ? AND doctor_id = ?",
        (block_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Unblocked date.", "info")
    return redirect(url_for("doctor_dashboard"))


# ---------------------------------------------------------------------------
# Admin / Receptionist Module
# ---------------------------------------------------------------------------

@app.route("/admin/dashboard")
@login_required(role="admin")
def admin_dashboard():
    conn = get_db()
    stats = {
        "total_appointments": conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0],
        "pending_appointments": conn.execute("SELECT COUNT(*) FROM appointments WHERE status = 'Pending'").fetchone()[0],
        "total_doctors": conn.execute("SELECT COUNT(*) FROM doctors").fetchone()[0],
        "total_patients": conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0],
        "total_revenue": conn.execute("SELECT COALESCE(SUM(payment_amount), 0) FROM appointments WHERE payment_status = 'Paid'").fetchone()[0],
        "unpaid_count": conn.execute("SELECT COUNT(*) FROM appointments WHERE payment_status = 'Unpaid' AND status != 'Cancelled'").fetchone()[0],
    }
    doctors = conn.execute("SELECT * FROM doctors ORDER BY id ASC").fetchall()
    patients = conn.execute("SELECT id, patient_uid, name, phone, email, address FROM patients ORDER BY name ASC").fetchall()
    appointments = conn.execute(
        """
        SELECT a.*, p.patient_uid, p.name AS patient_name, p.phone AS patient_phone,
               p.email AS patient_email, p.age AS patient_age, p.gender AS patient_gender,
               p.address AS patient_address,
               d.name AS doctor_name, d.specialization, d.consultation_fee
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        ORDER BY a.appointment_date DESC, a.id DESC
        """
    ).fetchall()
    conn.close()

    return render_template(
        "admin_dashboard.html",
        stats=stats,
        doctors=doctors,
        patients=patients,
        appointments=appointments,
    )


@app.route("/admin/doctor/add", methods=["POST"])
@login_required(role="admin")
def admin_add_doctor():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip() or "Doctor@123"
    specialization = request.form.get("specialization", "").strip()
    qualification = request.form.get("qualification", "").strip()
    experience_years = request.form.get("experience_years", type=int) or 5
    consultation_fee = request.form.get("consultation_fee", type=int) or 500
    available_days_list = request.form.getlist("available_days")
    available_days = ",".join(available_days_list) if available_days_list else request.form.get("available_days_text", "Mon,Wed,Fri")
    start_time = request.form.get("start_time", "10:00").strip()
    end_time = request.form.get("end_time", "17:00").strip()
    slot_duration_mins = request.form.get("slot_duration_mins", type=int) or 30
    bio = request.form.get("bio", "").strip()

    if not all([name, email, specialization, qualification]):
        flash("Doctor name, email, specialization, and qualification are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO doctors (
                name, email, password_hash, specialization, qualification,
                experience_years, consultation_fee, available_days,
                start_time, end_time, slot_duration_mins, bio
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                email,
                generate_password_hash(password),
                specialization,
                qualification,
                experience_years,
                consultation_fee,
                available_days,
                start_time,
                end_time,
                slot_duration_mins,
                bio,
            ),
        )
        conn.commit()
        flash(f"Added {name} to the clinic directory.", "success")
    except sqlite3.IntegrityError:
        flash("A doctor with that email already exists.", "danger")
    finally:
        conn.close()

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/doctor/<int:doc_id>/edit", methods=["POST"])
@login_required(role="admin")
def admin_edit_doctor(doc_id):
    name = request.form.get("name", "").strip()
    specialization = request.form.get("specialization", "").strip()
    qualification = request.form.get("qualification", "").strip()
    consultation_fee = request.form.get("consultation_fee", type=int) or 500
    available_days = request.form.get("available_days", "").strip()
    start_time = request.form.get("start_time", "10:00").strip()
    end_time = request.form.get("end_time", "17:00").strip()

    conn = get_db()
    conn.execute(
        """
        UPDATE doctors
        SET name = ?, specialization = ?, qualification = ?, consultation_fee = ?,
            available_days = ?, start_time = ?, end_time = ?
        WHERE id = ?
        """,
        (name, specialization, qualification, consultation_fee, available_days, start_time, end_time, doc_id),
    )
    conn.commit()
    conn.close()
    flash(f"Updated schedule and profile for {name}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/doctor/<int:doc_id>/delete", methods=["POST"])
@login_required(role="admin")
def admin_delete_doctor(doc_id):
    conn = get_db()
    conn.execute("DELETE FROM doctors WHERE id = ?", (doc_id,))
    conn.commit()
    conn.close()
    flash("Doctor removed from the system.", "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/doctor/<int:doc_id>/toggle-availability", methods=["POST"])
@login_required(role="admin")
def admin_toggle_doctor_availability(doc_id):
    conn = get_db()
    doc = conn.execute("SELECT name, is_available FROM doctors WHERE id = ?", (doc_id,)).fetchone()
    if doc:
        new_val = 0 if doc["is_available"] else 1
        conn.execute("UPDATE doctors SET is_available = ? WHERE id = ?", (new_val, doc_id))
        conn.commit()
        status_label = "Available" if new_val else "Not Available"
        flash(f"{doc['name']} marked as {status_label}.", "info")
    conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/appointment/<int:appt_id>/update", methods=["POST"])
@login_required(role="admin")
def admin_update_appointment(appt_id):
    action = request.form.get("action", "")
    conn = get_db()
    appt = conn.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
    if not appt:
        conn.close()
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    if action == "approve":
        conn.execute("UPDATE appointments SET status = 'Confirmed' WHERE id = ?", (appt_id,))
        conn.commit()
        flash(f"Appointment {appt['token_number']} confirmed.", "success")
    elif action == "cancel":
        conn.execute("UPDATE appointments SET status = 'Cancelled' WHERE id = ?", (appt_id,))
        conn.commit()
        flash(f"Appointment {appt['token_number']} cancelled.", "info")
    elif action == "reschedule":
        new_date = request.form.get("new_date", "").strip()
        new_slot = request.form.get("new_slot", "").strip()
        ok, err = validate_slot_availability(
            conn, appt["doctor_id"], new_date, new_slot, exclude_appt_id=appt_id
        )
        if not ok:
            conn.close()
            flash(err, "danger")
            return redirect(url_for("admin_dashboard"))
        conn.execute(
            "UPDATE appointments SET appointment_date = ?, time_slot = ?, status = 'Confirmed' WHERE id = ?",
            (new_date, new_slot, appt_id),
        )
        conn.commit()
        flash(f"Rescheduled {appt['token_number']} to {new_date} at {new_slot}.", "success")

    conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/appointment/<int:appt_id>/payment", methods=["POST"])
@login_required(role="admin")
def admin_update_payment(appt_id):
    payment_status = request.form.get("payment_status", "Unpaid").strip()
    payment_method = request.form.get("payment_method", "").strip()
    payment_amount = request.form.get("payment_amount", type=int) or 0
    transaction_ref = request.form.get("transaction_ref", "").strip()

    if payment_status not in ("Unpaid", "Paid", "Refunded"):
        flash("Invalid payment status.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn = get_db()
    appt = conn.execute("SELECT token_number FROM appointments WHERE id = ?", (appt_id,)).fetchone()
    if not appt:
        conn.close()
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    paid_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if payment_status == "Paid" else None
    conn.execute(
        """
        UPDATE appointments
        SET payment_status = ?, payment_method = ?, payment_amount = ?,
            transaction_ref = ?, paid_at = COALESCE(?, paid_at)
        WHERE id = ?
        """,
        (payment_status, payment_method, payment_amount, transaction_ref, paid_at, appt_id),
    )
    conn.commit()
    conn.close()
    flash(f"Payment updated for {appt['token_number']} ({payment_status}).", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/appointment/<int:appt_id>/medical", methods=["POST"])
@login_required(role="admin")
def admin_update_medical(appt_id):
    vitals = request.form.get("vitals", "").strip()
    diagnosis = request.form.get("diagnosis", "").strip()
    prescription = request.form.get("prescription", "").strip()
    notes = request.form.get("consultation_notes", "").strip()
    follow_up_date = request.form.get("follow_up_date", "").strip()

    conn = get_db()
    appt = conn.execute("SELECT token_number FROM appointments WHERE id = ?", (appt_id,)).fetchone()
    if not appt:
        conn.close()
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn.execute(
        """
        UPDATE appointments
        SET vitals = ?, diagnosis = ?, prescription = ?,
            consultation_notes = ?, follow_up_date = ?
        WHERE id = ?
        """,
        (vitals, diagnosis, prescription, notes, follow_up_date, appt_id),
    )
    conn.commit()
    conn.close()
    flash(f"Updated illness & prescription record for {appt['token_number']}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/live-token", methods=["POST"])
@login_required(role="admin")
def admin_update_live_token():
    new_token = request.form.get("live_token", "").strip()
    if new_token:
        conn = get_db()
        conn.execute(
            "INSERT OR REPLACE INTO clinic_settings (key, value) VALUES ('live_token', ?)",
            (new_token,),
        )
        conn.commit()
        conn.close()
        flash(f"Live OPD Queue updated to: {new_token}", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/assistant", methods=["POST"])
@login_required(role="admin")
def admin_assistant():
    import json
    import re
    import urllib.request

    data = request.get_json(silent=True) or {}
    raw_q = (data.get("question") or "").strip()
    q = raw_q.lower()
    if not q:
        return jsonify({
            "reply": "Ask me anything — for example: 'Who is coming today?', 'Find Rahul', 'Who hasn't paid?', 'Dr. Pradeep schedule', or 'How do I update a prescription?'.",
            "panel": None,
        })

    conn = get_db()
    today_str = date.today().isoformat()
    today_appts = conn.execute(
        """
        SELECT a.token_number, a.time_slot, a.status, a.payment_status,
               p.name AS patient_name, d.name AS doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status != 'Cancelled'
        ORDER BY a.id ASC
        """,
        (today_str,),
    ).fetchall()
    pending_cnt = conn.execute("SELECT COUNT(*) FROM appointments WHERE status = 'Pending'").fetchone()[0]
    unpaid_rows = conn.execute(
        """
        SELECT a.token_number, p.name AS patient_name, d.consultation_fee
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.payment_status = 'Unpaid' AND a.status != 'Cancelled'
        """
    ).fetchall()
    total_rev = conn.execute(
        "SELECT COALESCE(SUM(payment_amount), 0) FROM appointments WHERE payment_status = 'Paid'"
    ).fetchone()[0]
    all_doctors = conn.execute("SELECT * FROM doctors").fetchall()
    all_patients = conn.execute("SELECT id, name, phone, email, age, gender FROM patients").fetchall()

    # 1. Check if user is asking about a specific token, patient, or doctor by name
    token_match = re.search(r"ppmnc-[\w-]+", q)
    if token_match:
        tok = token_match.group(0).upper()
        row = conn.execute(
            """
            SELECT a.*, p.name AS patient_name, p.phone, d.name AS doctor_name
            FROM appointments a
            JOIN patients p ON a.patient_id = p.id
            JOIN doctors d ON a.doctor_id = d.id
            WHERE UPPER(a.token_number) = ?
            """,
            (tok,),
        ).fetchone()
        conn.close()
        if row:
            return jsonify({
                "reply": (
                    f"Token {row['token_number']}:\n"
                    f"• Patient: {row['patient_name']} ({row['phone']})\n"
                    f"• Doctor: {row['doctor_name']} on {row['appointment_date']} at {row['time_slot']}\n"
                    f"• Status: {row['status']} | Payment: {row['payment_status']} (₹{row['payment_amount']})\n"
                    f"• Symptoms: {row['symptoms']}\n"
                    f"• Diagnosis: {row['diagnosis'] or 'Not recorded'}\n"
                    f"• Prescription: {row['prescription'] or 'Not recorded'}"
                ),
                "panel": "panel-patients",
            })

    # Check if any patient's name or phone appears in the question
    matched_patient = None
    for p in all_patients:
        parts = [pt.lower() for pt in p["name"].split() if len(pt) >= 3]
        if any(pt in q for pt in parts) or p["phone"] in q:
            matched_patient = p
            break

    if matched_patient:
        p_appts = conn.execute(
            """
            SELECT a.*, d.name AS doctor_name
            FROM appointments a
            JOIN doctors d ON a.doctor_id = d.id
            WHERE a.patient_id = ?
            ORDER BY a.appointment_date DESC, a.id DESC LIMIT 3
            """,
            (matched_patient["id"],),
        ).fetchall()
        conn.close()
        if not p_appts:
            return jsonify({
                "reply": f"{matched_patient['name']} ({matched_patient['age']}y, {matched_patient['gender']}, {matched_patient['phone']}) has no appointments yet.",
                "panel": "panel-patients",
            })
        lines = [f"Records for {matched_patient['name']} ({matched_patient['phone']}):"]
        for a in p_appts:
            lines.append(
                f"• {a['token_number']} ({a['appointment_date']} {a['time_slot']}) with {a['doctor_name']} — "
                f"{a['status']}, {a['payment_status']}. Illness: {a['diagnosis'] or a['symptoms']}. "
                f"Rx: {a['prescription'] or 'Pending'}"
            )
        return jsonify({"reply": "\n".join(lines), "panel": "panel-patients"})

    # Check if a specific doctor is mentioned
    matched_doc = None
    for d in all_doctors:
        parts = [pt.lower() for pt in d["name"].replace("Dr.", "").split() if len(pt) >= 3]
        if any(pt in q for pt in parts):
            matched_doc = d
            break

    if matched_doc and not any(w in q for w in ("add", "walk", "new")):
        conn.close()
        avail_txt = "Available" if matched_doc["is_available"] else "Not Available"
        return jsonify({
            "reply": (
                f"{matched_doc['name']} ({matched_doc['specialization']})\n"
                f"• Qualification: {matched_doc['qualification']}\n"
                f"• Schedule: {matched_doc['available_days']} ({fmt_time_24(matched_doc['start_time'])} – {fmt_time_24(matched_doc['end_time'])})\n"
                f"• Status: {avail_txt}"
            ),
            "panel": "panel-schedules",
        })

    # Optional Gemini API call if GEMINI_API_KEY is configured in environment
    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        try:
            context_summary = (
                f"You are the Clinic Admin Assistant for Poorna Pragna Medical and Neuro Centre, Hubballi. "
                f"Today is {today_str}. Today's appointments: {len(today_appts)}. Pending approvals: {pending_cnt}. "
                f"Unpaid appointments: {len(unpaid_rows)}. Revenue collected: Rs {total_rev}. "
                f"Doctors: {', '.join(d['name'] + ' (' + d['specialization'] + ')' for d in all_doctors)}. "
                f"Admin tabs available: Patient Records & Slips, Add Walk-In Appointment, Add New Doctor, "
                f"Manage Appointments & Payments, Manage Weekly Schedules. "
                f"Answer concisely and helpfully for: {raw_q}"
            )
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}",
                data=json.dumps({"contents": [{"parts": [{"text": context_summary}]}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                ai_text = body["candidates"][0]["content"]["parts"][0]["text"]
                conn.close()
                return jsonify({"reply": ai_text, "panel": None})
        except Exception:
            pass

    conn.close()

    # 2. Intent matching for any natural phrasing
    if any(k in q for k in ("today", "queue", "coming", "schedule today", "summary")):
        if not today_appts:
            return jsonify({"reply": f"No active appointments scheduled for today ({today_str}). Pending approvals: {pending_cnt}.", "panel": "panel-patients"})
        q_lines = [f"Today's Queue ({today_str}) — {len(today_appts)} patient(s):"]
        for r in today_appts:
            q_lines.append(f"• {r['time_slot']} | {r['token_number']} — {r['patient_name']} ({r['doctor_name']}) [{r['status']}, {r['payment_status']}]")
        return jsonify({"reply": "\n".join(q_lines), "panel": "panel-patients"})

    if any(k in q for k in ("revenue", "money", "collected", "unpaid", "paid", "due", "pending pay", "owe")):
        unpaid_names = ", ".join(f"{r['patient_name']} ({r['token_number']})" for r in unpaid_rows[:5]) or "None"
        return jsonify({
            "reply": (
                f"Total Revenue Collected: ₹{total_rev}\n"
                f"Unpaid Active Appointments ({len(unpaid_rows)}): {unpaid_names}\n"
                "Open 'Manage Appointments & Payments' to record Cash, UPI, or Card payments."
            ),
            "panel": "panel-appointments",
        })

    if any(k in q for k in ("walk-in", "walkin", "walk in", "new patient", "book", "register patient")):
        return jsonify({
            "reply": (
                "To add a Walk-In patient:\n"
                "1. Click 'Add Walk-In Appointment'.\n"
                "2. Select an existing patient or enter New Patient Name, Phone, Age, and Gender.\n"
                "3. Choose Doctor, Date, Time Slot, and Payment Status.\n"
                "4. Click 'Create Walk-In & Print Slip'."
            ),
            "panel": "panel-walkin",
        })

    if any(k in q for k in ("payment", "pay", "upi", "cash", "card", "receipt", "refund")):
        return jsonify({
            "reply": (
                f"There are currently {len(unpaid_rows)} unpaid active appointment(s).\n"
                "Open 'Manage Appointments & Payments', select Paid/Unpaid/Refunded, Method, Amount, and Txn Ref, then click 'Update Payment'. "
                "Click 'Payment Slip' in Patient Records to print."
            ),
            "panel": "panel-appointments",
        })

    if any(k in q for k in ("prescription", "rx", "illness", "diagnosis", "vitals", "medicine", "tablet")):
        return jsonify({
            "reply": (
                "To update a patient's Illness & Prescription (Rx Slip):\n"
                "1. Open 'Manage Appointments & Payments'.\n"
                "2. Enter Vitals, Diagnosed Illness, Prescription (Rx), Notes, and Follow-Up Date.\n"
                "3. Click 'Save Illness & Rx'. Then click 'Rx Slip' in Patient Records to print."
            ),
            "panel": "panel-appointments",
        })

    if any(k in q for k in ("not available", "unavailable", "leave", "holiday", "schedule", "doctor", "add doctor", "timing", "delete")):
        if "add" in q or "new" in q:
            return jsonify({
                "reply": (
                    "To add a new doctor, click 'Add New Doctor', enter their Name, Email, Specialization, Qualification, Fee, Days, and Hours, and click 'Add Doctor'."
                ),
                "panel": "panel-add-doctor",
            })
        return jsonify({
            "reply": (
                "Open 'Manage Weekly Schedules' to edit a doctor's days/hours ('Save'), mark them 'Not Available' / 'Set Available', or remove them ('Delete')."
            ),
            "panel": "panel-schedules",
        })

    if any(k in q for k in ("search", "find", "forgot", "record", "history", "slip", "print")):
        return jsonify({
            "reply": (
                "Use the 'Search Patient' bar at the top to search by Name, Phone, Email, Token, Illness, or Prescription. "
                "Every matching record has separate 'Payment Slip' and 'Rx Slip' print buttons."
            ),
            "panel": "panel-patients",
        })

    if any(k in q for k in ("approve", "cancel", "reschedule", "pending", "confirm")):
        return jsonify({
            "reply": (
                f"You have {pending_cnt} pending appointment(s). Open 'Manage Appointments & Payments' to Approve, Cancel, or Reschedule."
            ),
            "panel": "panel-appointments",
        })

    return jsonify({
        "reply": (
            f"I checked your live clinic data ({len(today_appts)} appointments today, {pending_cnt} pending, {len(unpaid_rows)} unpaid).\n"
            "You can ask me things like:\n"
            "• 'Who is coming today?'\n"
            "• 'Show Rahul's details' or a token like 'PPMNC-...'\n"
            "• 'Who hasn't paid?'\n"
            "• 'Dr. Pradeep schedule'\n"
            "• 'How do I update a prescription or payment slip?'"
        ),
        "panel": None,
    })


@app.route("/admin/walkin/add", methods=["POST"])
@login_required(role="admin")
def admin_add_walkin():
    patient_id = request.form.get("patient_id", type=int)
    new_patient_name = request.form.get("new_patient_name", "").strip()
    new_patient_phone = request.form.get("new_patient_phone", "").strip()
    new_patient_address = request.form.get("new_patient_address", "").strip()
    new_patient_age = request.form.get("new_patient_age", type=int) or 30
    new_patient_gender = request.form.get("new_patient_gender", "Male")

    doctor_id = request.form.get("doctor_id", type=int)
    appt_date_str = request.form.get("appointment_date", "").strip()
    time_slot = request.form.get("time_slot", "").strip()
    symptoms = request.form.get("symptoms", "").strip() or "Walk-in consultation"
    payment_status = request.form.get("payment_status", "Unpaid").strip()
    payment_method = request.form.get("payment_method", "").strip()
    payment_amount = request.form.get("payment_amount", type=int) or 0
    transaction_ref = request.form.get("transaction_ref", "").strip()

    conn = get_db()

    if not patient_id:
        if not new_patient_name or not new_patient_phone:
            conn.close()
            flash("Select an existing patient or enter new walk-in patient name & phone.", "danger")
            return redirect(url_for("admin_dashboard"))
        walkin_email = f"walkin_{datetime.now().strftime('%Y%m%d%H%M%S')}@poornapragna.in"
        new_uid = generate_patient_uid(conn)
        cur = conn.execute(
            """
            INSERT INTO patients (patient_uid, name, email, phone, age, gender, address, password_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_uid,
                new_patient_name,
                walkin_email,
                new_patient_phone,
                new_patient_age,
                new_patient_gender,
                new_patient_address,
                generate_password_hash("Walkin@123"),
            ),
        )
        patient_id = cur.lastrowid

    ok, err = validate_slot_availability(conn, doctor_id, appt_date_str, time_slot)
    if not ok:
        conn.close()
        flash(err, "danger")
        return redirect(url_for("admin_dashboard"))

    paid_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if payment_status == "Paid" else None
    token_number = generate_token_number(conn, appt_date_str)
    cur = conn.execute(
        """
        INSERT INTO appointments (
            token_number, patient_id, doctor_id, appointment_date,
            time_slot, symptoms, status, is_walk_in,
            payment_status, payment_method, payment_amount, transaction_ref, paid_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'Confirmed', 1, ?, ?, ?, ?, ?)
        """,
        (
            token_number,
            patient_id,
            doctor_id,
            appt_date_str,
            time_slot,
            symptoms,
            payment_status if payment_status in ("Unpaid", "Paid", "Refunded") else "Unpaid",
            payment_method,
            payment_amount,
            transaction_ref,
            paid_at,
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    flash(f"Walk-in booking created! Token: {token_number}", "success")
    return redirect(url_for("appointment_slip", appt_id=new_id))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
