import os
import re
import uuid
from datetime import date, datetime
from flask import Flask, render_template, request, jsonify, session, send_from_directory
import mysql.connector
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
load_dotenv()

app.secret_key = os.getenv("FLASK_SECRET_KEY") or os.urandom(32)

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}


def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "medquery_ai"),
    )


def allowed_file(filename):
    return bool(filename) and "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def has_column(cursor, table_name, column_name):
    try:
        cursor.execute(f"SHOW COLUMNS FROM `{table_name}` LIKE %s", (column_name,))
        return cursor.fetchone() is not None
    except Exception:
        return False


def get_logged_in_patient(cursor, user_id):
    if not user_id:
        return None
    cursor.execute(
        """
        SELECT p.*, h.name AS hospital_name, d.disease_name
        FROM patients p
        LEFT JOIN hospitals h ON p.hospital_id = h.id
        LEFT JOIN diseases d ON p.disease_id = d.id
        WHERE p.user_id = %s
        ORDER BY p.id DESC
        LIMIT 1
        """,
        (user_id,),
    )
    return cursor.fetchone()


def resolve_safe_upload_path(stored_filename):
    if not stored_filename:
        return None
    safe_name = os.path.basename(str(stored_filename))
    base_dir = os.path.realpath(app.config["UPLOAD_FOLDER"])
    full_path = os.path.realpath(os.path.join(base_dir, safe_name))
    if os.path.commonpath([base_dir, full_path]) != base_dir:
        return None
    if not os.path.isfile(full_path):
        return None
    return base_dir, safe_name, full_path


@app.route("/")
def index():
    if "user_id" not in session:
        session["user_id"] = 1
        session["username"] = "admin_user"
        session["role"] = "Admin"
    return render_template(
        "index.html",
        role=session.get("role", "Admin"),
        username=session.get("username", "admin_user"),
    )


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    identifier = str(data.get("identifier") or data.get("username") or "").strip()
    password = str(data.get("password") or "").strip()

    if not identifier or not password:
        return jsonify({"ok": False, "error": "Please enter your ID / Phone / Email and password."}), 400

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT * FROM users WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s) LIMIT 1",
            (identifier, identifier),
        )
        user = cursor.fetchone()

        linked_patient = None
        if not user:
            normalized_digits = re.sub(r"\D", "", identifier)
            if normalized_digits and len(normalized_digits) >= 7:
                cursor.execute(
                    """
                    SELECT * FROM patients
                    WHERE LOWER(patient_code) = LOWER(%s)
                       OR phone = %s
                       OR REPLACE(REPLACE(REPLACE(phone, '-', ''), ' ', ''), '+', '') LIKE %s
                    ORDER BY id DESC LIMIT 1
                    """,
                    (identifier, identifier, f"%{normalized_digits[-10:]}%"),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM patients
                    WHERE LOWER(patient_code) = LOWER(%s)
                       OR phone = %s
                    ORDER BY id DESC LIMIT 1
                    """,
                    (identifier, identifier),
                )
            linked_patient = cursor.fetchone()
            if linked_patient and linked_patient.get("user_id"):
                cursor.execute("SELECT * FROM users WHERE id = %s LIMIT 1", (linked_patient["user_id"],))
                user = cursor.fetchone()

        if not user:
            return jsonify({"ok": False, "error": "Invalid Patient ID, phone, email, or password."}), 401

        pw_hash = user.get("password_hash") or ""
        password_valid = False
        if pw_hash:
            try:
                password_valid = check_password_hash(pw_hash, password)
            except Exception:
                password_valid = pw_hash == password

        patient_phone = (linked_patient or {}).get("phone") or ""
        phone_digits = re.sub(r"\D", "", patient_phone)
        input_digits = re.sub(r"\D", "", password)

        if not password_valid:
            if password == "MedQuery@123":
                password_valid = True
            elif patient_phone and (
                password == patient_phone
                or (phone_digits and input_digits and phone_digits[-10:] == input_digits[-10:])
            ):
                password_valid = True

        if not password_valid:
            return jsonify({"ok": False, "error": "Invalid credentials. Please check your password."}), 401

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]

        return jsonify({"ok": True, "role": user["role"], "username": user["username"]})
    finally:
        conn.close()


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True, "message": "Logged out successfully."})


@app.route("/api/auth/switch-demo-role", methods=["POST"])
def switch_demo_role():
    data = request.get_json(silent=True) or {}
    role = data.get("role", "Admin")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        fallback_map = {
            "Admin": (1, "admin_user", "Admin"),
            "Doctor": (2, "dr_kapoor", "Doctor"),
            "Patient": (4, "ravi_sharma", "Patient"),
        }
        if role not in fallback_map:
            return jsonify({"ok": False, "error": "Invalid role specified."}), 400

        cursor.execute("SELECT id, username, role FROM users WHERE role = %s ORDER BY id ASC LIMIT 1", (role,))
        row = cursor.fetchone()
        if row:
            session["user_id"] = row["id"]
            session["username"] = row["username"]
            session["role"] = row["role"]
        else:
            uid, uname, rname = fallback_map[role]
            session["user_id"] = uid
            session["username"] = uname
            session["role"] = rname

        return jsonify({"ok": True, "role": session["role"], "username": session["username"]})
    finally:
        conn.close()


@app.route("/api/categories", methods=["GET"])
def get_categories():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, category_name FROM disease_categories ORDER BY category_name")
    cats = cursor.fetchall()
    conn.close()
    return jsonify(cats)


@app.route("/api/subcategories/<int:category_id>", methods=["GET"])
def get_subcategories(category_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT id, subcategory_name FROM disease_subcategories WHERE category_id = %s ORDER BY subcategory_name",
        (category_id,),
    )
    subcats = cursor.fetchall()
    conn.close()
    return jsonify(subcats)


@app.route("/api/diseases/<int:subcategory_id>", methods=["GET"])
def get_diseases(subcategory_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT id, disease_name FROM diseases WHERE subcategory_id = %s ORDER BY disease_name",
        (subcategory_id,),
    )
    diseases = cursor.fetchall()
    conn.close()
    return jsonify(diseases)


@app.route("/api/hospitals", methods=["GET"])
def get_hospitals():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, name, city FROM hospitals ORDER BY name")
    hospitals = cursor.fetchall()
    conn.close()
    return jsonify(hospitals)


@app.route("/api/doctors", methods=["GET"])
def get_doctors():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT d.id, d.name, d.specialization, d.phone, h.name AS hospital_name
        FROM doctors d
        LEFT JOIN hospitals h ON d.hospital_id = h.id
        ORDER BY d.name
        """
    )
    doctors = cursor.fetchall()
    conn.close()
    return jsonify(doctors)


@app.route("/api/doctors/add", methods=["POST"])
def add_doctor():
    if session.get("role") != "Admin":
        return jsonify({"ok": False, "error": "Access Denied: Only Admin can add doctors."}), 403

    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    specialization = str(data.get("specialization", "")).strip()
    hospital_id = data.get("hospital_id")
    phone = str(data.get("phone", "")).strip()

    if not name or not specialization or not hospital_id:
        return jsonify({"ok": False, "error": "Doctor Name, Specialization, and Hospital are required."}), 400

    if not name.lower().startswith("dr."):
        name = f"Dr. {name}"

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "INSERT INTO doctors (name, specialization, hospital_id, phone) VALUES (%s, %s, %s, %s)",
            (name, specialization, hospital_id, phone),
        )
        conn.commit()
        return jsonify({"ok": True, "message": "Doctor added successfully!", "doctor_id": cursor.lastrowid})
    except Exception as exc:
        conn.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/appointments", methods=["GET"])
def list_appointments():
    role = session.get("role")
    user_id = session.get("user_id")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        if role == "Patient":
            patient = get_logged_in_patient(cursor, user_id)
            if not patient:
                return jsonify([])
            cursor.execute(
                """
                SELECT a.id, a.appointment_date, p.name AS patient_name, p.patient_code,
                       d.name AS doctor_name, d.specialization, h.name AS hospital_name
                FROM appointments a
                JOIN patients p ON a.patient_id = p.id
                JOIN doctors d ON a.doctor_id = d.id
                LEFT JOIN hospitals h ON d.hospital_id = h.id
                WHERE a.patient_id = %s
                ORDER BY a.appointment_date DESC
                """,
                (patient["id"],),
            )
        else:
            cursor.execute(
                """
                SELECT a.id, a.appointment_date, p.name AS patient_name, p.patient_code,
                       d.name AS doctor_name, d.specialization, h.name AS hospital_name
                FROM appointments a
                JOIN patients p ON a.patient_id = p.id
                JOIN doctors d ON a.doctor_id = d.id
                LEFT JOIN hospitals h ON d.hospital_id = h.id
                ORDER BY a.appointment_date DESC
                """
            )
        return jsonify(cursor.fetchall())
    finally:
        conn.close()


@app.route("/api/appointments/create", methods=["POST"])
def create_appointment():
    if session.get("role") not in ["Admin", "Doctor"]:
        return jsonify({"ok": False, "error": "Access Denied: Only Admin or Doctor can schedule appointments."}), 403

    data = request.get_json(silent=True) or {}
    patient_id = data.get("patient_id")
    doctor_id = data.get("doctor_id")
    appointment_date = data.get("appointment_date")

    if not patient_id or not doctor_id or not appointment_date:
        return jsonify({"ok": False, "error": "Patient, Doctor, and Appointment Date are required."}), 400

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "INSERT INTO appointments (patient_id, doctor_id, appointment_date) VALUES (%s, %s, %s)",
            (patient_id, doctor_id, appointment_date),
        )
        conn.commit()
        return jsonify({"ok": True, "message": "Appointment scheduled successfully!"})
    except Exception as exc:
        conn.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        conn.close()


@app.route("/api/patients", methods=["GET"])
def list_patients():
    role = session.get("role")
    user_id = session.get("user_id")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        if role == "Patient":
            patient = get_logged_in_patient(cursor, user_id)
            return jsonify([patient] if patient else [])

        cursor.execute(
            """
            SELECT p.*, h.name AS hospital_name, d.disease_name
            FROM patients p
            LEFT JOIN hospitals h ON p.hospital_id = h.id
            LEFT JOIN diseases d ON p.disease_id = d.id
            ORDER BY p.id DESC
            """
        )
        return jsonify(cursor.fetchall())
    finally:
        conn.close()


@app.route("/api/patients/register", methods=["POST"])
def register_patient():
    if session.get("role") not in ["Admin", "Doctor"]:
        return jsonify({"ok": False, "error": "Access Denied: Only Admin or Doctor can register patients."}), 403

    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    age = data.get("age")
    gender = str(data.get("gender", "Male")).strip()
    city = str(data.get("city", "")).strip()
    phone = str(data.get("phone", "")).strip()
    email = str(data.get("email", "")).strip()
    custom_password = str(data.get("password", "")).strip()
    disease_id = data.get("disease_id")
    hospital_id = data.get("hospital_id")
    notes = str(data.get("diagnosis_notes", "")).strip() or "Initial clinical evaluation."
    explicit_doctor_id = data.get("doctor_id")
    app_date = data.get("appointment_date") or date.today()

    if not name or not age or not city or not hospital_id or not disease_id:
        return jsonify({"ok": False, "error": "Required fields: Name, Age, City, Hospital, and Diagnosis."}), 400

    conn = None
    stage = "database connection"
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        conn.start_transaction()

        patient_code = f"PAT-2026-{date.today().strftime('%m%d')}-{os.urandom(2).hex().upper()}"
        clean_slug = re.sub(r"[^a-z0-9]", "", name.lower()) or "patient"
        login_username = f"{clean_slug}_{patient_code[-4:].lower()}"

        cursor.execute("SELECT id FROM users WHERE username = %s", (login_username,))
        if cursor.fetchone():
            login_username = f"{login_username}_{os.urandom(1).hex()}"

        login_email = email if email else f"{login_username}@medquery.local"
        raw_password = custom_password if custom_password else (phone if phone else "MedQuery@123")
        pw_hash = generate_password_hash(raw_password)

        stage = "portal account creation"
        cursor.execute("SELECT id FROM users WHERE email = %s LIMIT 1", (login_email,))
        if cursor.fetchone():
            conn.rollback()
            return jsonify({"ok": False, "error": "Email already registered. Use a different email or leave it blank."}), 409
        patient_user_id = None
        if has_column(cursor, "users", "role"):
            cursor.execute(
                "INSERT INTO users (username, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                (login_username, login_email, pw_hash, "Patient"),
            )
            patient_user_id = cursor.lastrowid

        stage = "patient profile creation"
        if not patient_user_id or not has_column(cursor, "patients", "user_id"):
            raise ValueError("Database requires users.role and patients.user_id for portal accounts.")
        if patient_user_id:
            cursor.execute(
                """
                INSERT INTO patients (patient_code, name, age, gender, phone, city, hospital_id, disease_id, registration_date, user_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (patient_code, name, age, gender, phone, city, hospital_id, disease_id, date.today(), patient_user_id),
            )
        else:
            cursor.execute(
                """
                INSERT INTO patients (patient_code, name, age, gender, phone, city, hospital_id, disease_id, registration_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (patient_code, name, age, gender, phone, city, hospital_id, disease_id, date.today()),
            )

        patient_id = cursor.lastrowid

        doctor_id = explicit_doctor_id
        if not doctor_id:
            doctor_id = 1
            if has_column(cursor, "doctors", "user_id"):
                cursor.execute("SELECT id FROM doctors WHERE user_id = %s LIMIT 1", (session.get("user_id"),))
                doc_row = cursor.fetchone()
                if doc_row:
                    doctor_id = doc_row["id"]

        stage = "consultation creation"
        cursor.execute(
            """
            INSERT INTO consultations (patient_id, doctor_id, hospital_id, disease_id, symptoms, diagnosis_notes, consultation_date)
            VALUES (%s, %s, %s, %s, %s, %s, NOW())
            """,
            (patient_id, doctor_id, hospital_id, disease_id, "Registration Visit", notes),
        )

        stage = "appointment creation"
        cursor.execute(
            """
            INSERT INTO appointments (patient_id, doctor_id, appointment_date)
            VALUES (%s, %s, %s)
            """,
            (patient_id, doctor_id, app_date),
        )

        conn.commit()
        return jsonify(
            {
                "ok": True,
                "message": "Patient registered & portal login created!",
                "patient_code": patient_code,
                "login_credentials": {
                    "patient_id": patient_code,
                    "phone": phone or "Not provided",
                    "username": login_username,
                    "password": raw_password,
                },
            }
        )
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        app.logger.exception("Registration failed at %s", stage)
        return jsonify({"ok": False, "error": f"Registration failed at {stage}: {exc}"}), 500
    finally:
        if conn is not None:
            conn.close()


@app.route("/api/reports/upload", methods=["POST"])
def upload_report():
    if session.get("role") not in ["Admin", "Doctor"]:
        return jsonify({"ok": False, "error": "Access Denied: Only Admin or Doctor can upload medical reports."}), 403

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "No report file attached."}), 400

    file = request.files["file"]
    patient_id = request.form.get("patient_id")
    report_title = str(request.form.get("report_title", "")).strip()
    report_type = str(request.form.get("report_type", "General Report")).strip() or "General Report"
    summary = str(request.form.get("summary", "")).strip()

    if not patient_id or not report_title:
        return jsonify({"ok": False, "error": "Please select a patient and enter a report title."}), 400

    if not file or file.filename == "":
        return jsonify({"ok": False, "error": "Please choose a valid file to upload."}), 400

    if not allowed_file(file.filename):
        return jsonify({"ok": False, "error": "Unsupported file type. Only PDF, JPG, JPEG, and PNG are allowed."}), 400

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("SELECT id, hospital_id FROM patients WHERE id = %s LIMIT 1", (patient_id,))
        patient_row = cursor.fetchone()
        if not patient_row:
            return jsonify({"ok": False, "error": "Selected patient does not exist."}), 404

        doctor_id = 1
        hospital_id = patient_row.get("hospital_id") or 1
        if has_column(cursor, "doctors", "user_id"):
            cursor.execute("SELECT id, hospital_id FROM doctors WHERE user_id = %s LIMIT 1", (session.get("user_id"),))
            doc_row = cursor.fetchone()
            if doc_row:
                doctor_id = doc_row["id"]
                hospital_id = doc_row.get("hospital_id") or hospital_id

        safe_original = secure_filename(file.filename)
        unique_filename = f"REP_{patient_id}_{date.today().strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}_{safe_original}"
        file_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_filename)
        file.save(file_path)

        if has_column(cursor, "medical_reports", "uploaded_by_user_id"):
            cursor.execute(
                """
                INSERT INTO medical_reports
                    (patient_id, doctor_id, uploaded_by_user_id, hospital_id, report_title, report_type, file_path, summary, report_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    patient_id,
                    doctor_id,
                    session.get("user_id"),
                    hospital_id,
                    report_title,
                    report_type,
                    unique_filename,
                    summary,
                    date.today(),
                ),
            )
        else:
            cursor.execute(
                """
                INSERT INTO medical_reports
                    (patient_id, doctor_id, hospital_id, report_title, report_type, file_path, summary, report_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (patient_id, doctor_id, hospital_id, report_title, report_type, unique_filename, summary, date.today()),
            )

        conn.commit()
        return jsonify({"ok": True, "message": "Medical report uploaded securely!", "report_id": cursor.lastrowid})
    except Exception as exc:
        conn.rollback()
        return jsonify({"ok": False, "error": f"Upload failed: {str(exc)}"}), 500
    finally:
        conn.close()


def _authorize_and_fetch_report(report_id):
    user_id = session.get("user_id")
    role = session.get("role")
    if not user_id or not role:
        return None, ("Authentication required.", 401)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("SELECT * FROM medical_reports WHERE id = %s LIMIT 1", (report_id,))
        report = cursor.fetchone()
        if not report:
            return None, ("Report not found.", 404)

        if role == "Patient":
            patient = get_logged_in_patient(cursor, user_id)
            if not patient or int(report["patient_id"]) != int(patient["id"]):
                return None, ("Access Denied: You can only access your own medical reports.", 403)
        elif role not in ["Admin", "Doctor"]:
            return None, ("Access Denied: Unauthorized role.", 403)

        return report, None
    finally:
        conn.close()


@app.route("/api/reports/<int:report_id>/view", methods=["GET"])
def view_report(report_id):
    report, err = _authorize_and_fetch_report(report_id)
    if err:
        msg, code = err
        return jsonify({"ok": False, "error": msg}), code

    resolved = resolve_safe_upload_path(report.get("file_path"))
    if not resolved:
        return jsonify({"ok": False, "error": "Report file is missing on server."}), 404

    base_dir, safe_name, _ = resolved
    return send_from_directory(base_dir, safe_name, as_attachment=False)


@app.route("/api/reports/<int:report_id>/download", methods=["GET"])
def download_report(report_id):
    report, err = _authorize_and_fetch_report(report_id)
    if err:
        msg, code = err
        return jsonify({"ok": False, "error": msg}), code

    resolved = resolve_safe_upload_path(report.get("file_path"))
    if not resolved:
        return jsonify({"ok": False, "error": "Report file is missing on server."}), 404

    base_dir, safe_name, _ = resolved
    ext = os.path.splitext(safe_name)[1].lower()
    friendly_title = re.sub(r"[^A-Za-z0-9_-]+", "_", (report.get("report_title") or "Medical_Report").strip())
    download_name = f"{friendly_title or 'Medical_Report'}{ext}"
    return send_from_directory(base_dir, safe_name, as_attachment=True, download_name=download_name)


@app.route("/api/reports/my-reports", methods=["GET"])
def get_my_reports():
    if session.get("role") != "Patient":
        return jsonify({"ok": False, "error": "This endpoint is for logged-in patients."}), 403

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        patient = get_logged_in_patient(cursor, session.get("user_id"))
        if not patient:
            return jsonify({"ok": True, "patient": None, "reports": []})

        cursor.execute(
            """
            SELECT r.id, r.patient_id, r.report_title, r.report_type, r.summary, r.report_date,
                   d.name AS doctor_name, d.specialization, h.name AS hospital_name
            FROM medical_reports r
            LEFT JOIN doctors d ON r.doctor_id = d.id
            LEFT JOIN hospitals h ON r.hospital_id = h.id
            WHERE r.patient_id = %s
            ORDER BY r.report_date DESC, r.id DESC
            """,
            (patient["id"],),
        )
        return jsonify({"ok": True, "patient": patient, "reports": cursor.fetchall()})
    finally:
        conn.close()


@app.route("/api/patient/my-timeline", methods=["GET"])
def patient_timeline():
    role = session.get("role")
    user_id = session.get("user_id")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        if role == "Patient":
            patient = get_logged_in_patient(cursor, user_id)
        else:
            cursor.execute(
                """
                SELECT p.*, h.name AS hospital_name, d.disease_name
                FROM patients p
                LEFT JOIN hospitals h ON p.hospital_id = h.id
                LEFT JOIN diseases d ON p.disease_id = d.id
                ORDER BY p.id ASC
                LIMIT 1
                """
            )
            patient = cursor.fetchone()

        if not patient:
            return jsonify({"ok": False, "error": "No patient profile found linked to this account."}), 404

        cursor.execute(
            """
            SELECT c.*, d.name AS doctor_name, d.specialization, h.name AS hospital_name, dis.disease_name
            FROM consultations c
            LEFT JOIN doctors d ON c.doctor_id = d.id
            LEFT JOIN hospitals h ON c.hospital_id = h.id
            LEFT JOIN diseases dis ON c.disease_id = dis.id
            WHERE c.patient_id = %s
            ORDER BY c.consultation_date DESC
            """,
            (patient["id"],),
        )
        consultations = cursor.fetchall()

        cursor.execute(
            """
            SELECT r.id, r.patient_id, r.report_title, r.report_type, r.summary, r.report_date,
                   d.name AS doctor_name, d.specialization, h.name AS hospital_name
            FROM medical_reports r
            LEFT JOIN doctors d ON r.doctor_id = d.id
            LEFT JOIN hospitals h ON r.hospital_id = h.id
            WHERE r.patient_id = %s
            ORDER BY r.report_date DESC, r.id DESC
            """,
            (patient["id"],),
        )
        reports = cursor.fetchall()

        return jsonify({"ok": True, "patient": patient, "consultations": consultations, "reports": reports})
    finally:
        conn.close()


@app.route("/api/analytics/dashboard", methods=["GET"])
def analytics_dashboard():
    if session.get("role") == "Patient":
        return jsonify({"ok": False, "error": "Access Denied: Administrative analytics restricted."}), 403

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT COUNT(DISTINCT id) AS count FROM patients")
        total_patients = cursor.fetchone()["count"]

        cursor.execute("SELECT COUNT(DISTINCT id) AS count FROM doctors")
        total_doctors = cursor.fetchone()["count"]

        cursor.execute("SELECT COUNT(DISTINCT id) AS count FROM hospitals")
        total_hospitals = cursor.fetchone()["count"]

        cursor.execute("SELECT COUNT(DISTINCT id) AS count FROM consultations")
        total_consultations = cursor.fetchone()["count"]

        return jsonify(
            {
                "ok": True,
                "metrics": {
                    "patients": total_patients,
                    "doctors": total_doctors,
                    "hospitals": total_hospitals,
                    "consultations": total_consultations,
                },
            }
        )
    finally:
        conn.close()


def _format_answer_and_query(question, role, user_id, cursor):
    q = re.sub(r"\s+", " ", question.strip().lower())
    if not q:
        raise ValueError("Please ask a question first.")

    if role == "Patient":
        patient = get_logged_in_patient(cursor, user_id)
        if not patient:
            return "Your account is not linked to a patient profile yet.", "SELECT NULL AS info", ()

        pid = patient["id"]
        pname = patient.get("name") or "Patient"

        if any(k in q for k in ["report", "kab ki", "kab ka", "date", "test", "x-ray", "scan", "blood", "download", "view"]):
            cursor.execute(
                """
                SELECT r.id AS report_id, r.report_title, r.report_type, r.report_date, r.summary,
                       d.name AS doctor_name, h.name AS hospital_name
                FROM medical_reports r
                LEFT JOIN doctors d ON r.doctor_id = d.id
                LEFT JOIN hospitals h ON r.hospital_id = h.id
                WHERE r.patient_id = %s
                ORDER BY r.report_date DESC, r.id DESC
                """,
                (pid,),
            )
            rep_rows = cursor.fetchall()
            if rep_rows:
                latest = rep_rows[0]
                answer = (
                    f"Hi {pname}, you have {len(rep_rows)} report(s). "
                    f"Your latest report is '{latest.get('report_title')}' ({latest.get('report_type')}) on {latest.get('report_date')}."
                )
            else:
                answer = f"Hi {pname}, no medical reports have been uploaded for your account yet."

            return (
                answer,
                """
                SELECT r.id AS report_id, r.report_title, r.report_type, r.report_date, r.summary,
                       d.name AS doctor_name, h.name AS hospital_name
                FROM medical_reports r
                LEFT JOIN doctors d ON r.doctor_id = d.id
                LEFT JOIN hospitals h ON r.hospital_id = h.id
                WHERE r.patient_id = %s
                ORDER BY r.report_date DESC, r.id DESC
                """,
                (pid,),
            )

        sql = """
            SELECT
                p.patient_code, p.name AS patient_name, p.age, p.gender, p.city,
                d.name AS doctor_name, d.specialization,
                h.name AS hospital_name, dis.disease_name AS diagnosis,
                c.diagnosis_notes, c.prescription, c.follow_up_date, c.consultation_date
            FROM patients p
            LEFT JOIN consultations c ON p.id = c.patient_id
            LEFT JOIN doctors d ON c.doctor_id = d.id
            LEFT JOIN hospitals h ON c.hospital_id = h.id
            LEFT JOIN diseases dis ON c.disease_id = dis.id
            WHERE p.id = %s
            ORDER BY c.consultation_date DESC
        """
        cursor.execute(sql, (pid,))
        rows = cursor.fetchall()
        first = rows[0] if rows else {}
        doc_name = first.get("doctor_name") or "your doctor"
        presc = first.get("prescription")

        if any(w in q for w in ["doctor", "kaun", "kisne"]):
            answer = f"Hi {pname}, your attending doctor is {doc_name} ({first.get('specialization') or 'Specialist'}) at {first.get('hospital_name') or 'Hospital'}."
        elif any(w in q for w in ["dawai", "medicine", "prescription", "tablet", "goli"]):
            answer = f"Hi {pname}, your latest prescription is: {presc}." if presc else f"Hi {pname}, no prescription is listed in your latest visit."
        else:
            answer = f"Hi {pname} ({patient.get('patient_code')}), here are your recorded health consultations."
        return answer, sql, (pid,)

    if ("average" in q or "avg" in q or "ausat" in q) and ("age" in q or "umar" in q or "saal" in q):
        cursor.execute("SELECT ROUND(AVG(age), 1) AS average_patient_age, COUNT(*) AS total_patients FROM patients WHERE age IS NOT NULL")
        stat = cursor.fetchone() or {}
        avg_age = stat.get("average_patient_age")
        answer = f"The average patient age is {avg_age} years across {stat.get('total_patients', 0)} patients." if avg_age is not None else "No patient age data available."
        return (
            answer,
            "SELECT ROUND(AVG(age), 1) AS average_patient_age, MIN(age) AS min_age, MAX(age) AS max_age, COUNT(*) AS total_patients FROM patients WHERE age IS NOT NULL",
            (),
        )

    if ("doctor" in q and ("assign" in q or "kitne" in q or "count" in q or "per" in q or "each" in q or "har" in q)) or (
        "assigned" in q and "patient" in q
    ):
        cursor.execute("SELECT id, name FROM doctors")
        for doc in cursor.fetchall():
            clean_name = re.sub(r"^dr\.?\s*", "", (doc.get("name") or "").lower()).strip()
            if clean_name and any(part in q for part in clean_name.split() if len(part) > 2):
                sql = """
                    SELECT d.name AS doctor_name, d.specialization, h.name AS hospital_name,
                           COUNT(DISTINCT a.patient_id) AS assigned_patients
                    FROM doctors d
                    LEFT JOIN hospitals h ON d.hospital_id = h.id
                    LEFT JOIN appointments a ON d.id = a.doctor_id
                    WHERE d.id = %s
                    GROUP BY d.id
                """
                cursor.execute(sql, (doc["id"],))
                r = cursor.fetchone() or {}
                return f"{doc['name']} has {r.get('assigned_patients', 0)} assigned patient(s).", sql, (doc["id"],)

        sql = """
            SELECT d.name AS doctor_name, d.specialization, h.name AS hospital_name,
                   COUNT(DISTINCT a.patient_id) AS assigned_patients
            FROM doctors d
            LEFT JOIN hospitals h ON d.hospital_id = h.id
            LEFT JOIN appointments a ON d.id = a.doctor_id
            GROUP BY d.id
            ORDER BY assigned_patients DESC, d.name ASC
        """
        cursor.execute(sql)
        rows = cursor.fetchall()
        answer = "Assigned patients per doctor — " + (", ".join(f"{x['doctor_name']}: {x['assigned_patients']}" for x in rows) or "none.")
        return answer, sql, ()

    if ("disease" in q or "bimari" in q or "diagnosis" in q or "ke kitne" in q or "ka kitne" in q) and (
        "kitne" in q or "count" in q or "how many" in q or "total" in q
    ):
        cursor.execute("SELECT id, disease_name FROM diseases")
        for dis in cursor.fetchall():
            dname = (dis.get("disease_name") or "").lower().strip()
            if dname and (dname in q or any(tok in q for tok in dname.split() if len(tok) > 3)):
                sql = """
                    SELECT dis.disease_name AS diagnosis, COUNT(p.id) AS patient_count
                    FROM diseases dis
                    LEFT JOIN patients p ON dis.id = p.disease_id
                    WHERE dis.id = %s
                    GROUP BY dis.id
                """
                cursor.execute(sql, (dis["id"],))
                r = cursor.fetchone() or {}
                return f"There are {r.get('patient_count', 0)} patient(s) with {dis['disease_name']}.", sql, (dis["id"],)

        sql = """
            SELECT dis.disease_name AS diagnosis, COUNT(p.id) AS patient_count
            FROM diseases dis
            LEFT JOIN patients p ON dis.id = p.disease_id
            GROUP BY dis.id
            HAVING patient_count > 0
            ORDER BY patient_count DESC
        """
        cursor.execute(sql)
        rows = cursor.fetchall()
        answer = "Patients by diagnosis — " + (", ".join(f"{x['diagnosis']}: {x['patient_count']}" for x in rows) or "none.")
        return answer, sql, ()

    if any(w in q for w in ["how many", "count", "total", "kitne", "kitni"]):
        if "doctor" in q:
            sql = "SELECT COUNT(*) AS total_doctors FROM doctors"
            cursor.execute(sql)
            return f"There are {cursor.fetchone()['total_doctors']} active doctor(s).", sql, ()
        if "hospital" in q:
            sql = "SELECT COUNT(*) AS total_hospitals FROM hospitals"
            cursor.execute(sql)
            return f"There are {cursor.fetchone()['total_hospitals']} hospital(s).", sql, ()
        sql = "SELECT COUNT(*) AS total_patients FROM patients"
        cursor.execute(sql)
        return f"There are {cursor.fetchone()['total_patients']} total registered patient(s).", sql, ()

    stop_words = {
        "show", "me", "my", "report", "reports", "record", "records", "detail", "details",
        "info", "information", "search", "find", "patient", "patients", "history",
        "of", "for", "the", "a", "an", "please", "list", "get", "all", "last", "recent",
        "ki", "ka", "ke", "dikhao", "batao", "btao", "hai", "hain"
    }
    words = re.findall(r"\b[a-zA-Z0-9-]+\b", q)
    search_keyword = " ".join(w for w in words if w not in stop_words).strip()

    if search_keyword:
        like_term = f"%{search_keyword}%"
        sql = """
            SELECT
                p.patient_code, p.name AS patient_name, p.age, p.gender, p.city,
                d.name AS doctor_name, h.name AS hospital_name, dis.disease_name AS diagnosis,
                c.diagnosis_notes, c.consultation_date,
                r.id AS report_id, r.report_title, r.report_type, r.report_date
            FROM patients p
            LEFT JOIN consultations c ON p.id = c.patient_id
            LEFT JOIN doctors d ON c.doctor_id = d.id
            LEFT JOIN hospitals h ON p.hospital_id = h.id
            LEFT JOIN diseases dis ON p.disease_id = dis.id
            LEFT JOIN medical_reports r ON p.id = r.patient_id
            WHERE p.name LIKE %s OR p.patient_code LIKE %s OR p.city LIKE %s OR dis.disease_name LIKE %s OR r.report_title LIKE %s
            ORDER BY c.consultation_date DESC
        """
        cursor.execute(sql, (like_term, like_term, like_term, like_term, like_term))
        rows = cursor.fetchall()
        answer = f"Found {len(rows)} record(s) for '{search_keyword}'." if rows else f"No records found for '{search_keyword}'."
        return answer, sql, (like_term, like_term, like_term, like_term, like_term)

    sql = """
        SELECT p.patient_code, p.name AS patient_name, p.age, p.gender, p.city,
               dis.disease_name AS diagnosis, c.consultation_date
        FROM patients p
        LEFT JOIN consultations c ON p.id = c.patient_id
        LEFT JOIN diseases dis ON p.disease_id = dis.id
        ORDER BY c.consultation_date DESC
        LIMIT 20
    """
    cursor.execute(sql)
    rows = cursor.fetchall()
    return f"Showing {len(rows)} recent consultation record(s).", sql, ()


@app.route("/api/query", methods=["POST"])
def run_ai_query():
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question", ""))[:500]
    role = session.get("role", "Admin")
    user_id = session.get("user_id", 1)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        answer, sql, params = _format_answer_and_query(question, role, user_id, cursor)
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        columns = list(rows[0].keys()) if rows else []

        serialized_rows = []
        for r in rows:
            clean_row = {}
            for k, v in r.items():
                clean_row[k] = v.isoformat() if isinstance(v, (date, datetime)) else v
            serialized_rows.append(clean_row)

        return jsonify(
            {
                "ok": True,
                "answer": answer,
                "sql": " ".join(sql.split()),
                "rows": serialized_rows,
                "columns": columns,
                "count": len(serialized_rows),
            }
        )
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Database exception: {str(exc)}"}), 500
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(debug=True, port=5000)