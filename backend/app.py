import os
import random
import time
import requests
import json
import mysql.connector
import smtplib

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from flask import Flask, request, jsonify, send_from_directory, abort
from flask_cors import CORS
from dotenv import load_dotenv
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


# =========================================================
# LOAD ENVIRONMENT VARIABLES
# =========================================================

# app.py is expected inside the backend/ folder. The .env file is
# expected in the project root (one directory above backend/).
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(dotenv_path=ENV_PATH, override=False)

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME")
DB_PORT = int(os.getenv("DB_PORT", "3306"))

# SMTP
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

# Twilio
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")


# =========================================================
# FLASK CONFIGURATION
# =========================================================

app = Flask(__name__)

CORS(app)

# Admin tokens are signed instead of kept in process memory so they keep
# working on Vercel, where each request may hit a different instance.
# Set SECRET_KEY in the environment; without it tokens only survive until
# the process restarts.
SECRET_KEY = os.getenv("SECRET_KEY") or os.urandom(32).hex()
ADMIN_TOKEN_MAX_AGE = 7200
admin_token_serializer = URLSafeTimedSerializer(SECRET_KEY, salt="rgukt-admin")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")


# =========================================================
# TEMPORARY STORAGE
# =========================================================

otp_storage = {}


# =========================================================
# DATABASE CONNECTION
# =========================================================

def get_db_connection():
    """Open a MySQL connection using the project-root .env settings."""
    missing = [name for name, value in (("DB_USER", DB_USER), ("DB_NAME", DB_NAME)) if not value]
    if missing:
        raise RuntimeError(
            "Missing database setting(s) in " + ENV_PATH + ": " + ", ".join(missing)
        )

    return mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        port=DB_PORT,
        connection_timeout=10,
        charset="utf8mb4",
        use_unicode=True
    )


# =========================================================
# STARTUP DATABASE TEST
# =========================================================

print()
print("========================================")
print("RGUKT PLACEMENT PORTAL")
print("========================================")
print("Environment file:", ENV_PATH)
print("Environment file exists:", os.path.isfile(ENV_PATH))
print("Database host:", DB_HOST)
print("Database user configured:", bool(DB_USER))
print("Database name configured:", bool(DB_NAME))

try:

    db = get_db_connection()

    print(
        "Database connected:",
        db.is_connected()
    )

    db.close()

except Exception as e:

    print(
        "DATABASE ERROR:",
        e
    )

    print(
        "Database connected: False"
    )

print(
    "Homepage: http://127.0.0.1:5000/"
)

print(
    "Admin Panel: http://127.0.0.1:5000/admin"
)

print("========================================")
print()


# =========================================================
# HOMEPAGE
# =========================================================

@app.route("/")
def homepage():

    return send_from_directory(
        BASE_DIR,
        "index.html"
    )


# =========================================================
# STATIC FILES
# =========================================================

@app.route("/assets/<path:filename>")
def asset_files(filename):

    return send_from_directory(
        os.path.join(BASE_DIR, "assets"),
        filename
    )


# BASE_DIR also holds the backend source and .env, so only pages
# and stylesheets may be served from it.
@app.route("/<filename>")
def page_files(filename):

    if not filename.endswith((".html", ".css")):
        abort(404)

    return send_from_directory(
        BASE_DIR,
        filename
    )


# =========================================================
# SEND REGISTRATION OTP
# =========================================================

@app.route(
    "/api/send-register-otp",
    methods=["POST"]
)
def send_register_otp():

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error": "No data received."
            }), 400

        email = str(
            data.get("email", "")
        ).strip()

        mobile = str(
            data.get("mobile", "")
        ).strip()

        if not email and not mobile:

            return jsonify({
                "success": False,
                "error": "Email or mobile number is required."
            }), 400

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT id
            FROM students
            WHERE email = %s
               OR mobile = %s
            LIMIT 1
            """,
            (
                email,
                mobile
            )
        )

        existing = cursor.fetchone()

        if existing:

            return jsonify({
                "success": False,
                "error":
                    "Email or mobile number already registered. Please login instead."
            }), 409

        otp = f"{random.randint(100000, 999999):06d}"

        otp_entry = {
            "otp": otp,
            "created_at": time.time(),
            "used": False,
            "purpose": "registration"
        }

        if email:
            otp_storage[email] = otp_entry

        if mobile:
            otp_storage[mobile] = otp_entry

        print()
        print("========================================")
        print("REGISTRATION OTP")
        print("Email :", email)
        print("Mobile:", mobile)
        print("OTP   :", otp)
        print("========================================")
        print()

        email_sent = False

        if email:

            email_sent, email_msg = send_otp_via_email(
                email,
                otp,
                "New Student"
            )

            if not email_sent:

                print(
                    "[REGISTRATION EMAIL]",
                    email_msg
                )

        if mobile:

            mobile_number = mobile

            if not mobile_number.startswith("+"):

                mobile_number = "+" + mobile_number

            sms_sent, sms_msg = send_otp_via_sms(
                mobile_number,
                otp,
                "New Student"
            )

            if not sms_sent:

                print(
                    "[REGISTRATION SMS]",
                    sms_msg
                )

        return jsonify({

            "success": True,

            "message":
                "OTP sent successfully to your Email / Mobile number."

        }), 200

    except Exception as e:

        print(
            "SEND REGISTER OTP ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error": str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# STUDENT REGISTRATION
# =========================================================

@app.route(
    "/api/register",
    methods=["POST"]
)
def register():

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error": "No registration data received."
            }), 400

        full_name = str(
            data.get("full_name", "")
        ).strip()

        roll_number = str(
            data.get("roll_number", "")
        ).strip()

        email = str(
            data.get("email", "")
        ).strip()

        mobile = str(
            data.get("mobile", "")
        ).strip()

        department = str(
            data.get("department", "")
        ).strip()

        year = str(
            data.get("year", "")
        ).strip()

        password = str(
            data.get("password", "")
        )

        entered_otp = str(
            data.get("otp", "")
        ).strip()

        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not full_name:
            return jsonify({
                "success": False,
                "error": "Full name is required."
            }), 400

        if not roll_number:
            return jsonify({
                "success": False,
                "error": "Roll number is required."
            }), 400

        if not email:
            return jsonify({
                "success": False,
                "error": "Email is required."
            }), 400

        if not mobile:
            return jsonify({
                "success": False,
                "error": "Mobile number is required."
            }), 400

        if not department:
            return jsonify({
                "success": False,
                "error": "Department is required."
            }), 400

        if not year:
            return jsonify({
                "success": False,
                "error": "Year is required."
            }), 400

        if not password:
            return jsonify({
                "success": False,
                "error": "Password is required."
            }), 400

        if not entered_otp:
            return jsonify({
                "success": False,
                "error": "OTP verification is required."
            }), 400

        # -------------------------------------------------
        # VERIFY REGISTRATION OTP
        # -------------------------------------------------

        stored_data = (
            otp_storage.get(email)
            or otp_storage.get(mobile)
        )

        if not stored_data:

            return jsonify({
                "success": False,
                "error":
                    "OTP expired or invalid. Please request a new OTP."
            }), 400

        if stored_data.get("used"):

            return jsonify({
                "success": False,
                "error":
                    "OTP has already been used."
            }), 400

        if stored_data.get("purpose") != "registration":

            return jsonify({
                "success": False,
                "error":
                    "Invalid registration OTP."
            }), 400

        if (
            time.time()
            - stored_data["created_at"]
            > 300
        ):

            otp_storage.pop(
                email,
                None
            )

            otp_storage.pop(
                mobile,
                None
            )

            return jsonify({
                "success": False,
                "error":
                    "OTP has expired. Please request a new OTP."
            }), 400

        if entered_otp != stored_data["otp"]:

            return jsonify({
                "success": False,
                "error":
                    "Incorrect OTP."
            }), 401

        # -------------------------------------------------
        # DATABASE
        # -------------------------------------------------

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            SELECT id
            FROM students
            WHERE roll_number = %s
               OR email = %s
               OR mobile = %s
            LIMIT 1
            """,
            (
                roll_number,
                email,
                mobile
            )
        )

        existing_student = cursor.fetchone()

        if existing_student:

            return jsonify({
                "success": False,
                "error":
                    "Roll number, email or mobile number already registered."
            }), 409

        hashed_password = generate_password_hash(
            password
        )

        cursor.execute(
            """
            INSERT INTO students
            (
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year,
                password
            )
            VALUES
            (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            """,
            (
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year,
                hashed_password
            )
        )

        db.commit()

        student_id = cursor.lastrowid

        # -------------------------------------------------
        # REMOVE OTP
        # -------------------------------------------------

        otp_storage.pop(
            email,
            None
        )

        otp_storage.pop(
            mobile,
            None
        )

        print()
        print("========================================")
        print("STUDENT REGISTERED")
        print("ID         :", student_id)
        print("Name       :", full_name)
        print("Roll Number:", roll_number)
        print("Email      :", email)
        print("Mobile     :", mobile)
        print("Department :", department)
        print("Year       :", year)
        print("========================================")
        print()

        return jsonify({

            "success": True,

            "message":
                "Registration successful!",

            "student": {

                "id": student_id,

                "full_name":
                    full_name,

                "roll_number":
                    roll_number,

                "email":
                    email,

                "mobile":
                    mobile,

                "department":
                    department,

                "year":
                    year

            }

        }), 201

    except mysql.connector.Error as e:

        if db:
            db.rollback()

        print(
            "MYSQL REGISTRATION ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    except Exception as e:

        if db:
            db.rollback()

        print(
            "REGISTRATION ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# EMAIL OTP
# =========================================================

def send_otp_via_email(
    to_email,
    otp,
    student_name
):

    if not (
        SMTP_EMAIL
        and SMTP_PASSWORD
    ):

        print(
            f"[OTP EMAIL LOG] SMTP credentials not configured."
        )

        print(
            f"OTP for {student_name} ({to_email}): {otp}"
        )

        return False, "SMTP credentials not configured"

    try:

        msg = MIMEMultipart()

        msg["Subject"] = (
            "RGUKT Placement Portal OTP"
        )

        msg["From"] = SMTP_EMAIL

        msg["To"] = to_email

        body = f"""
Hello {student_name},

Your OTP for the RGUKT Placement Portal is:

{otp}

This OTP is valid for 5 minutes.

Please do not share this OTP with anyone.

Regards,
RGUKT Placement Cell
"""

        msg.attach(
            MIMEText(
                body,
                "plain"
            )
        )

        with smtplib.SMTP(
            SMTP_SERVER,
            SMTP_PORT
        ) as server:

            server.starttls()

            server.login(
                SMTP_EMAIL,
                SMTP_PASSWORD
            )

            server.sendmail(
                SMTP_EMAIL,
                [to_email],
                msg.as_string()
            )

        print(
            "[OTP EMAIL SUCCESS]",
            to_email
        )

        return True, "Email sent successfully"

    except Exception as e:

        print(
            "SMTP SEND ERROR:",
            e
        )

        return False, str(e)


# =========================================================
# SMS OTP
# =========================================================

def send_otp_via_sms(
    to_number,
    otp,
    student_name
):

    if not (
        TWILIO_ACCOUNT_SID
        and TWILIO_AUTH_TOKEN
        and TWILIO_FROM_NUMBER
    ):

        print(
            f"[OTP SMS LOG] Twilio credentials not configured."
        )

        print(
            f"OTP for {student_name} ({to_number}): {otp}"
        )

        return False, "Twilio credentials not configured"

    try:

        from twilio.rest import Client

        client = Client(
            TWILIO_ACCOUNT_SID,
            TWILIO_AUTH_TOKEN
        )

        message = client.messages.create(

            body=(
                f"Hello {student_name}, "
                f"your RGUKT Placement Portal OTP is "
                f"{otp}. Valid for 5 minutes."
            ),

            from_=TWILIO_FROM_NUMBER,

            to=to_number
        )

        print(
            "[OTP SMS SUCCESS]",
            message.sid
        )

        return True, "SMS sent successfully"

    except Exception as e:

        print(
            "SMS SEND ERROR:",
            e
        )

        return False, str(e)


# =========================================================
# STUDENT - SEND LOGIN OTP
# =========================================================

@app.route(
    "/api/send-otp",
    methods=["POST"]
)
def send_otp():

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error": "No data received."
            }), 400

        login_value = str(
            data.get("login", "")
        ).strip()

        if not login_value:

            return jsonify({
                "success": False,
                "error":
                    "Please enter your registered email or mobile number."
            }), 400

        # -------------------------------------------------
        # DATABASE
        # -------------------------------------------------

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year
            FROM students
            WHERE email = %s
               OR mobile = %s
            LIMIT 1
            """,
            (
                login_value,
                login_value
            )
        )

        student = cursor.fetchone()

        # -------------------------------------------------
        # IMPORTANT:
        # DO NOT AUTO CREATE STUDENT HERE
        # -------------------------------------------------

        if not student:

            return jsonify({

                "success": False,

                "error":
                    "Student not found. Please register first."

            }), 404

        # -------------------------------------------------
        # GENERATE OTP
        # -------------------------------------------------

        otp = f"{random.randint(100000, 999999):06d}"

        student_id = student["id"]

        # Remove old OTPs for this student

        for key, value in list(
            otp_storage.items()
        ):

            if value.get(
                "student_id"
            ) == student_id:

                del otp_storage[key]

        otp_entry = {

            "otp":
                otp,

            "student_id":
                student_id,

            "created_at":
                time.time(),

            "used":
                False,

            "purpose":
                "login"

        }

        otp_storage[login_value] = otp_entry

        if student.get("email"):

            otp_storage[
                student["email"]
            ] = otp_entry

        if student.get("mobile"):

            otp_storage[
                student["mobile"]
            ] = otp_entry

        # -------------------------------------------------
        # PRINT OTP FOR LOCAL DEVELOPMENT
        # -------------------------------------------------

        print()
        print("========================================")
        print("LOGIN OTP GENERATED")
        print("Student ID :", student["id"])
        print("Name       :", student["full_name"])
        print("Roll Number:", student["roll_number"])
        print("Email      :", student["email"])
        print("Mobile     :", student["mobile"])
        print("OTP        :", otp)
        print("========================================")
        print()

        # -------------------------------------------------
        # EMAIL
        # -------------------------------------------------

        if student.get("email"):

            email_success, email_message = (
                send_otp_via_email(
                    student["email"],
                    otp,
                    student["full_name"]
                )
            )

            if not email_success:

                print(
                    "[LOGIN EMAIL]",
                    email_message
                )

        # -------------------------------------------------
        # SMS
        # -------------------------------------------------

        if student.get("mobile"):

            mobile_number = str(
                student["mobile"]
            ).strip()

            if not mobile_number.startswith("+"):

                mobile_number = (
                    "+" + mobile_number
                )

            sms_success, sms_message = (
                send_otp_via_sms(
                    mobile_number,
                    otp,
                    student["full_name"]
                )
            )

            if not sms_success:

                print(
                    "[LOGIN SMS]",
                    sms_message
                )

        return jsonify({

            "success": True,

            "message":
                "OTP sent successfully to your registered Email / Mobile number."

        }), 200

    except mysql.connector.Error as e:

        print(
            "MYSQL OTP ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                "Database error: " + str(e)

        }), 500

    except Exception as e:

        print(
            "SEND OTP ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# STUDENT - VERIFY LOGIN OTP
# =========================================================

@app.route(
    "/api/verify-otp",
    methods=["POST"]
)
def verify_otp():

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error":
                    "No verification data received."
            }), 400

        login_value = str(
            data.get("login", "")
        ).strip()

        entered_otp = str(
            data.get("otp", "")
        ).strip()

        if not login_value:

            return jsonify({
                "success": False,
                "error":
                    "Email or mobile number is required."
            }), 400

        if not entered_otp:

            return jsonify({
                "success": False,
                "error":
                    "OTP is required."
            }), 400

        stored_data = otp_storage.get(
            login_value
        )

        if not stored_data:

            return jsonify({
                "success": False,
                "error":
                    "OTP expired or invalid. Please request a new OTP."
            }), 400

        if stored_data.get("used"):

            return jsonify({
                "success": False,
                "error":
                    "OTP has already been used."
            }), 400

        if stored_data.get("purpose") != "login":

            return jsonify({
                "success": False,
                "error":
                    "Invalid login OTP."
            }), 400

        # -------------------------------------------------
        # EXPIRY
        # -------------------------------------------------

        otp_age = (
            time.time()
            - stored_data["created_at"]
        )

        if otp_age > 300:

            student_id = stored_data.get(
                "student_id"
            )

            for key, value in list(
                otp_storage.items()
            ):

                if value.get(
                    "student_id"
                ) == student_id:

                    del otp_storage[key]

            return jsonify({
                "success": False,
                "error":
                    "OTP has expired. Please request a new OTP."
            }), 400

        # -------------------------------------------------
        # CHECK OTP
        # -------------------------------------------------

        if entered_otp != stored_data["otp"]:

            return jsonify({
                "success": False,
                "error":
                    "Incorrect OTP."
            }), 401

        # -------------------------------------------------
        # GET ACTUAL STUDENT FROM DATABASE
        # -------------------------------------------------

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year
            FROM students
            WHERE id = %s
            LIMIT 1
            """,
            (
                stored_data["student_id"],
            )
        )

        student = cursor.fetchone()

        if not student:

            return jsonify({
                "success": False,
                "error":
                    "Student account not found."
            }), 404

        # -------------------------------------------------
        # CONSUME OTP
        # -------------------------------------------------

        student_id = stored_data["student_id"]

        for key, value in list(
            otp_storage.items()
        ):

            if value.get(
                "student_id"
            ) == student_id:

                del otp_storage[key]

        print()
        print("========================================")
        print("LOGIN OTP VERIFIED")
        print("Student ID :", student["id"])
        print("Name       :", student["full_name"])
        print("Roll Number:", student["roll_number"])
        print("Email      :", student["email"])
        print("Mobile     :", student["mobile"])
        print("Department :", student["department"])
        print("Year       :", student["year"])
        print("========================================")
        print()

        return jsonify({

            "success": True,

            "message":
                "Login successful!",

            "student": {

                "id":
                    student["id"],

                "full_name":
                    student["full_name"],

                "roll_number":
                    student["roll_number"],

                "email":
                    student["email"],

                "mobile":
                    student["mobile"],

                "department":
                    student["department"],

                "year":
                    student["year"]

            }

        }), 200

    except mysql.connector.Error as e:

        print(
            "MYSQL VERIFY ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                "Database error: " + str(e)

        }), 500

    except Exception as e:

        print(
            "VERIFY OTP ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# STUDENT - GET PROFILE
# =========================================================

@app.route(
    "/api/student/profile",
    methods=["GET"]
)
def student_profile():

    student_id = request.args.get(
        "id",
        ""
    ).strip()

    if not student_id:

        return jsonify({
            "success": False,
            "error":
                "Student ID is required."
        }), 400

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year,
                created_at
            FROM students
            WHERE id = %s
            LIMIT 1
            """,
            (
                student_id,
            )
        )

        student = cursor.fetchone()

        if not student:

            return jsonify({
                "success": False,
                "error":
                    "Student not found."
            }), 404

        return jsonify({

            "success": True,

            "student": student

        }), 200

    except Exception as e:

        print(
            "STUDENT PROFILE ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN ACCOUNT SETUP
# =========================================================

def ensure_admins_table(db, cursor):
    """Create the admins table if missing and seed the account from
    ADMIN_USERNAME / ADMIN_PASSWORD when both are configured."""

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS admins (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(100) NOT NULL UNIQUE,
            password VARCHAR(255) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    if not ADMIN_USERNAME or not ADMIN_PASSWORD:
        return

    cursor.execute(
        "SELECT id FROM admins WHERE username = %s LIMIT 1",
        (ADMIN_USERNAME,)
    )

    if cursor.fetchone():
        return

    cursor.execute(
        "INSERT INTO admins (username, password) VALUES (%s, %s)",
        (ADMIN_USERNAME, generate_password_hash(ADMIN_PASSWORD))
    )
    db.commit()


# =========================================================
# ADMIN LOGIN
# =========================================================

@app.route(
    "/api/admin/login",
    methods=["POST"]
)
def admin_login():

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error":
                    "No login data received."
            }), 400

        username = str(
            data.get("username", "")
        ).strip()

        password = str(
            data.get("password", "")
        )

        if not username or not password:

            return jsonify({
                "success": False,
                "error":
                    "Username and password are required."
            }), 400

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        ensure_admins_table(db, cursor)

        cursor.execute(
            """
            SELECT
                id,
                username,
                password
            FROM admins
            WHERE username = %s
            LIMIT 1
            """,
            (
                username,
            )
        )

        admin = cursor.fetchone()

        if not admin:

            return jsonify({
                "success": False,
                "error":
                    "Invalid username or password."
            }), 401

        if not check_password_hash(
            admin["password"],
            password
        ):

            return jsonify({
                "success": False,
                "error":
                    "Invalid username or password."
            }), 401

        token = admin_token_serializer.dumps({
            "admin_id": admin["id"],
            "username": admin["username"],
        })

        return jsonify({

            "success": True,

            "message":
                "Admin login successful.",

            "token":
                token,

            "username":
                admin["username"]

        }), 200

    except Exception as e:

        print(
            "ADMIN LOGIN ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN AUTHENTICATION
# =========================================================

def check_admin_token():

    token = request.headers.get(
        "X-Admin-Token"
    )

    if not token:

        return None

    try:
        return admin_token_serializer.loads(
            token,
            max_age=ADMIN_TOKEN_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return None


# =========================================================
# ADMIN LOGOUT
# =========================================================

@app.route(
    "/api/admin/logout",
    methods=["POST"]
)
def admin_logout():

    return jsonify({

        "success": True,

        "message":
            "Admin logged out."

    }), 200


# =========================================================
# ADMIN - VIEW STUDENTS
# =========================================================

@app.route(
    "/api/admin/students",
    methods=["GET"]
)
def admin_students():

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                full_name,
                roll_number,
                email,
                mobile,
                department,
                year,
                created_at
            FROM students
            ORDER BY id DESC
            """
        )

        students = cursor.fetchall()

        return jsonify({

            "success": True,

            "students":
                students

        }), 200

    except Exception as e:

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - GET APTITUDE QUESTIONS
# =========================================================

@app.route(
    "/api/admin/aptitude",
    methods=["GET"]
)
def admin_get_aptitude():

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                category,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer,
                correct_answer,
                explanation,
                created_at
            FROM aptitude_questions
            ORDER BY id DESC
            """
        )

        questions = cursor.fetchall()

        return jsonify({

            "success": True,

            "questions":
                questions

        }), 200

    except Exception as e:

        print(
            "ADMIN APTITUDE ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - ADD APTITUDE QUESTION
# =========================================================

@app.route(
    "/api/admin/aptitude",
    methods=["POST"]
)
def add_aptitude_question():

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json()

        if not data:

            return jsonify({
                "success": False,
                "error":
                    "No question data received."
            }), 400

        category = str(
            data.get("category", "")
        ).strip().lower()

        question = str(
            data.get("question", "")
        ).strip()

        option_a = str(
            data.get("option_a", "")
        ).strip()

        option_b = str(
            data.get("option_b", "")
        ).strip()

        option_c = str(
            data.get("option_c", "")
        ).strip()

        option_d = str(
            data.get("option_d", "")
        ).strip()

        answer = str(
            data.get("answer", "")
        ).strip().upper()

        category_map = {

            "quantitative":
                "Quantitative Aptitude",

            "quantitative aptitude":
                "Quantitative Aptitude",

            "reasoning":
                "Logical Reasoning",

            "logical reasoning":
                "Logical Reasoning",

            "verbal":
                "Verbal Ability",

            "verbal ability":
                "Verbal Ability"

        }

        if category not in category_map:

            return jsonify({
                "success": False,
                "error":
                    "Invalid aptitude category."
            }), 400

        category_name = category_map[
            category
        ]

        if not question:

            return jsonify({
                "success": False,
                "error":
                    "Question is required."
            }), 400

        if not (
            option_a
            and option_b
            and option_c
            and option_d
        ):

            return jsonify({
                "success": False,
                "error":
                    "All four options are required."
            }), 400

        if answer not in [
            "A",
            "B",
            "C",
            "D"
        ]:

            return jsonify({
                "success": False,
                "error":
                    "Correct answer must be A, B, C or D."
            }), 400

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            INSERT INTO aptitude_questions
            (
                category,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer
            )
            VALUES
            (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            """,
            (
                category_name,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer
            )
        )

        db.commit()

        return jsonify({

            "success": True,

            "message":
                "Question added successfully!",

            "question_id":
                cursor.lastrowid

        }), 201

    except Exception as e:

        if db:
            db.rollback()

        print(
            "ADD APTITUDE ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# FRONTEND - GET ALL APTITUDE
# =========================================================

@app.route(
    "/api/aptitude",
    methods=["GET"]
)
def get_aptitude_questions():

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                category,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer
            FROM aptitude_questions
            ORDER BY id ASC
            """
        )

        questions = cursor.fetchall()

        return jsonify({

            "success": True,

            "questions":
                questions

        }), 200

    except Exception as e:

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# APTITUDE CATEGORY HELPER
# =========================================================

def get_questions_by_category(
    category_name
):

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                category,
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer,
                correct_answer,
                explanation
            FROM aptitude_questions
            WHERE category = %s
            ORDER BY id ASC
            """,
            (
                category_name,
            )
        )

        questions = cursor.fetchall()

        return jsonify({

            "success": True,

            "category":
                category_name,

            "questions":
                questions

        }), 200

    except Exception as e:

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


@app.route(
    "/api/aptitude/quantitative",
    methods=["GET"]
)
def aptitude_quantitative():

    return get_questions_by_category(
        "Quantitative Aptitude"
    )


@app.route(
    "/api/aptitude/reasoning",
    methods=["GET"]
)
def aptitude_reasoning():

    return get_questions_by_category(
        "Logical Reasoning"
    )


@app.route(
    "/api/aptitude/verbal",
    methods=["GET"]
)
def aptitude_verbal():

    return get_questions_by_category(
        "Verbal Ability"
    )


# =========================================================
# ADMIN - UPDATE APTITUDE
# =========================================================

@app.route(
    "/api/admin/aptitude/<int:question_id>",
    methods=["PUT"]
)
def update_aptitude_question(
    question_id
):

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json()

        category = str(
            data.get("category", "")
        ).strip().lower()

        question = str(
            data.get("question", "")
        ).strip()

        option_a = str(
            data.get("option_a", "")
        ).strip()

        option_b = str(
            data.get("option_b", "")
        ).strip()

        option_c = str(
            data.get("option_c", "")
        ).strip()

        option_d = str(
            data.get("option_d", "")
        ).strip()

        answer = str(
            data.get("answer", "")
        ).strip().upper()

        category_map = {

            "quantitative":
                "Quantitative Aptitude",

            "quantitative aptitude":
                "Quantitative Aptitude",

            "reasoning":
                "Logical Reasoning",

            "logical reasoning":
                "Logical Reasoning",

            "verbal":
                "Verbal Ability",

            "verbal ability":
                "Verbal Ability"

        }

        if category not in category_map:

            return jsonify({
                "success": False,
                "error":
                    "Invalid aptitude category."
            }), 400

        if not question:

            return jsonify({
                "success": False,
                "error":
                    "Question is required."
            }), 400

        if not (
            option_a
            and option_b
            and option_c
            and option_d
        ):

            return jsonify({
                "success": False,
                "error":
                    "All four options are required."
            }), 400

        if answer not in [
            "A",
            "B",
            "C",
            "D"
        ]:

            return jsonify({
                "success": False,
                "error":
                    "Correct answer must be A, B, C or D."
            }), 400

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            UPDATE aptitude_questions
            SET
                category = %s,
                question = %s,
                option_a = %s,
                option_b = %s,
                option_c = %s,
                option_d = %s,
                answer = %s
            WHERE id = %s
            """,
            (
                category_map[category],
                question,
                option_a,
                option_b,
                option_c,
                option_d,
                answer,
                question_id
            )
        )

        db.commit()

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error":
                    "Question not found."
            }), 404

        return jsonify({

            "success": True,

            "message":
                "Question updated successfully!"

        }), 200

    except Exception as e:

        if db:
            db.rollback()

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - DELETE APTITUDE
# =========================================================

@app.route(
    "/api/admin/aptitude/<int:question_id>",
    methods=["DELETE"]
)
def delete_aptitude_question(
    question_id
):

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            DELETE FROM aptitude_questions
            WHERE id = %s
            """,
            (
                question_id,
            )
        )

        db.commit()

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error":
                    "Question not found."
            }), 404

        return jsonify({

            "success": True,

            "message":
                "Question deleted successfully!"

        }), 200

    except Exception as e:

        if db:
            db.rollback()

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - GET CODING QUESTIONS
# =========================================================

@app.route(
    "/api/admin/coding",
    methods=["GET"]
)
def admin_get_coding():

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        cursor.execute(
            """
            SELECT
                id,
                title,
                category,
                description,
                difficulty,
                option_a,
                option_b,
                option_c,
                option_d,
                answer,
                created_at
            FROM coding_questions
            ORDER BY id DESC
            """
        )

        questions = cursor.fetchall()

        return jsonify({

            "success": True,

            "questions":
                questions

        }), 200

    except Exception as e:

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# CODING CATEGORY MAP
# =========================================================

def normalize_coding_category(
    category
):

    category_map = {

        "python":
            "Python",

        "c":
            "C",

        "c++":
            "C++",

        "cpp":
            "C++",

        "java":
            "Java",

        "sql":
            "SQL"

    }

    return category_map.get(
        str(category).strip().lower()
    )


# =========================================================
# ADMIN - ADD CODING
# =========================================================

@app.route(
    "/api/admin/coding",
    methods=["POST"]
)
def add_coding_question():

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json() or {}

        title = str(
            data.get("title", "")
        ).strip()

        category = normalize_coding_category(
            data.get("category", "")
        )

        description = str(
            data.get("description", "")
        ).strip()

        difficulty = str(
            data.get("difficulty", "")
        ).strip()

        option_a = str(
            data.get("option_a", "")
        ).strip()

        option_b = str(
            data.get("option_b", "")
        ).strip()

        option_c = str(
            data.get("option_c", "")
        ).strip()

        option_d = str(
            data.get("option_d", "")
        ).strip()

        answer = str(
            data.get("answer", "")
        ).strip().upper()

        if not category:

            return jsonify({
                "success": False,
                "error":
                    "Invalid coding category."
            }), 400

        if not title:

            return jsonify({
                "success": False,
                "error":
                    "Title is required."
            }), 400

        if not (
            option_a
            and option_b
            and option_c
            and option_d
        ):

            return jsonify({
                "success": False,
                "error":
                    "All four options are required."
            }), 400

        if answer not in [
            "A",
            "B",
            "C",
            "D"
        ]:

            return jsonify({
                "success": False,
                "error":
                    "Correct answer must be A, B, C or D."
            }), 400

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            INSERT INTO coding_questions
            (
                title,
                category,
                description,
                difficulty,
                option_a,
                option_b,
                option_c,
                option_d,
                answer
            )
            VALUES
            (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            """,
            (
                title,
                category,
                description,
                difficulty,
                option_a,
                option_b,
                option_c,
                option_d,
                answer
            )
        )

        db.commit()

        return jsonify({

            "success": True,

            "message":
                "Coding question added successfully!",

            "question_id":
                cursor.lastrowid

        }), 201

    except Exception as e:

        if db:
            db.rollback()

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - UPDATE CODING
# =========================================================

@app.route(
    "/api/admin/coding/<int:question_id>",
    methods=["PUT"]
)
def update_coding_question(
    question_id
):

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json() or {}

        title = str(
            data.get("title", "")
        ).strip()

        category = normalize_coding_category(
            data.get("category", "")
        )

        description = str(
            data.get("description", "")
        ).strip()

        difficulty = str(
            data.get("difficulty", "")
        ).strip()

        option_a = str(
            data.get("option_a", "")
        ).strip()

        option_b = str(
            data.get("option_b", "")
        ).strip()

        option_c = str(
            data.get("option_c", "")
        ).strip()

        option_d = str(
            data.get("option_d", "")
        ).strip()

        answer = str(
            data.get("answer", "")
        ).strip().upper()

        if not category:

            return jsonify({
                "success": False,
                "error":
                    "Invalid coding category."
            }), 400

        if not title:

            return jsonify({
                "success": False,
                "error":
                    "Title is required."
            }), 400

        if not (
            option_a
            and option_b
            and option_c
            and option_d
        ):

            return jsonify({
                "success": False,
                "error":
                    "All four options are required."
            }), 400

        if answer not in [
            "A",
            "B",
            "C",
            "D"
        ]:

            return jsonify({
                "success": False,
                "error":
                    "Correct answer must be A, B, C or D."
            }), 400

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            UPDATE coding_questions
            SET
                title = %s,
                category = %s,
                description = %s,
                difficulty = %s,
                option_a = %s,
                option_b = %s,
                option_c = %s,
                option_d = %s,
                answer = %s
            WHERE id = %s
            """,
            (
                title,
                category,
                description,
                difficulty,
                option_a,
                option_b,
                option_c,
                option_d,
                answer,
                question_id
            )
        )

        db.commit()

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error":
                    "Coding question not found."
            }), 404

        return jsonify({

            "success": True,

            "message":
                "Coding question updated successfully!"

        }), 200

    except Exception as e:

        if db:
            db.rollback()

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - DELETE CODING
# =========================================================

@app.route(
    "/api/admin/coding/<int:question_id>",
    methods=["DELETE"]
)
def delete_coding_question(
    question_id
):

    admin = check_admin_token()

    if not admin:

        return jsonify({
            "success": False,
            "error":
                "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            DELETE FROM coding_questions
            WHERE id = %s
            """,
            (
                question_id,
            )
        )

        db.commit()

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error":
                    "Coding question not found."
            }), 404

        return jsonify({

            "success": True,

            "message":
                "Coding question deleted successfully!"

        }), 200

    except Exception as e:

        if db:
            db.rollback()

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# STUDENT - GET CODING QUESTIONS
# =========================================================

@app.route(
    "/api/coding",
    methods=["GET"]
)
def get_coding_questions():

    db = None
    cursor = None

    try:

        category = request.args.get(
            "category",
            ""
        ).strip()

        db = get_db_connection()

        cursor = db.cursor(
            dictionary=True
        )

        if category:

            category_name = (
                normalize_coding_category(
                    category
                )
            )

            if not category_name:

                return jsonify({
                    "success": False,
                    "error":
                        "Invalid coding category."
                }), 400

            cursor.execute(
                """
                SELECT
                    id,
                    title,
                    category,
                    description,
                    difficulty,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    answer
                FROM coding_questions
                WHERE category = %s
                ORDER BY id ASC
                """,
                (
                    category_name,
                )
            )

        else:

            cursor.execute(
                """
                SELECT
                    id,
                    title,
                    category,
                    description,
                    difficulty,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    answer
                FROM coding_questions
                ORDER BY id ASC
                """
            )

        questions = cursor.fetchall()

        return jsonify({

            "success": True,

            "questions":
                questions

        }), 200

    except Exception as e:

        print(
            "CODING FRONTEND ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                str(e)

        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# INTERVIEW TABLE SETUP
# =========================================================

def ensure_interview_questions_table():

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS interview_questions
            (
                id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,

                category VARCHAR(50) NOT NULL,

                question TEXT NOT NULL,

                options TEXT NOT NULL,

                answer VARCHAR(10) NOT NULL,

                created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Make sure older versions of the table also get the required columns.
        cursor.execute("SHOW COLUMNS FROM interview_questions LIKE 'options'")
        if cursor.fetchone() is None:
            cursor.execute("ALTER TABLE interview_questions ADD COLUMN options TEXT NULL AFTER question")

        cursor.execute("SHOW COLUMNS FROM interview_questions LIKE 'answer'")
        if cursor.fetchone() is None:
            cursor.execute("ALTER TABLE interview_questions ADD COLUMN answer TEXT NULL AFTER options")

        # Keep the columns compatible with both HR answers and MCQ answers.
        # HR answers can be long text, so answer must be TEXT.
        cursor.execute(
            "ALTER TABLE interview_questions MODIFY COLUMN options TEXT NULL"
        )
        cursor.execute(
            "ALTER TABLE interview_questions MODIFY COLUMN answer TEXT NULL"
        )

        seed_questions = [

            (
                "HR",
                "Tell me about yourself.",
                [
                    "Give a brief introduction about your education and skills.",
                    "I don't want to answer.",
                    "I have no skills.",
                    "I don't know."
                ],
                "A"
            ),

            (
                "HR",
                "What are your strengths?",
                [
                    "Hard work and willingness to learn",
                    "I don't have any strengths",
                    "I don't like working",
                    "None"
                ],
                "A"
            ),

            (
                "HR",
                "What is your weakness?",
                [
                    "I have no weaknesses",
                    "I sometimes focus too much on details and am improving my time management.",
                    "Everything is my weakness",
                    "I cannot improve"
                ],
                "B"
            ),

            (
                "HR",
                "Why should we hire you?",
                [
                    "Because I need money",
                    "Because I am willing to learn and contribute to the organization.",
                    "Because my friends work here",
                    "I don't know"
                ],
                "B"
            ),

            (
                "HR",
                "Where do you see yourself in five years?",
                [
                    "I want to develop strong skills and take greater responsibilities.",
                    "I don't know",
                    "I will leave the company",
                    "I have no plans"
                ],
                "A"
            ),

            (
                "Technical",
                "What is OOP?",
                [
                    "Object Oriented Programming",
                    "Online Operating Program",
                    "Object Operating Process",
                    "Open Object Programming"
                ],
                "A"
            ),

            (
                "Technical",
                "Which data structure follows FIFO?",
                [
                    "Stack",
                    "Queue",
                    "Tree",
                    "Graph"
                ],
                "B"
            ),

            (
                "Technical",
                "Which data structure follows LIFO?",
                [
                    "Queue",
                    "Stack",
                    "Array",
                    "Tree"
                ],
                "B"
            ),

            (
                "Technical",
                "What does DBMS stand for?",
                [
                    "Database Management System",
                    "Data Backup Management System",
                    "Database Machine System",
                    "Data Management Software"
                ],
                "A"
            ),

            (
                "Technical",
                "Which protocol is used to access web pages?",
                [
                    "FTP",
                    "HTTP",
                    "SMTP",
                    "SSH"
                ],
                "B"
            ),

            (
                "Common",
                "Why do you want to join our company?",
                [
                    "The company offers good learning opportunities.",
                    "Because my friend works here.",
                    "Because I have no other option.",
                    "I don't know."
                ],
                "A"
            ),

            (
                "Common",
                "Are you willing to relocate?",
                [
                    "Yes, I am open to relocation based on the job requirements.",
                    "No, never.",
                    "I don't know.",
                    "I don't want to answer."
                ],
                "A"
            ),

            (
                "Common",
                "What are your career goals?",
                [
                    "To continuously learn and grow professionally.",
                    "I have no goals.",
                    "I don't know.",
                    "I want to avoid responsibility."
                ],
                "A"
            ),

            (
                "Common",
                "How do you handle pressure?",
                [
                    "I prioritize tasks and remain calm.",
                    "I give up.",
                    "I avoid the work.",
                    "I don't handle pressure."
                ],
                "A"
            ),

            (
                "Common",
                "Do you have any questions for us?",
                [
                    "Yes, I would like to know about learning and growth opportunities.",
                    "No, I don't care.",
                    "I don't know.",
                    "Nothing."
                ],
                "A"
            ),

            (
                "Communication",
                "How should you greet an interviewer?",
                [
                    "Good morning, sir/madam.",
                    "Hey!",
                    "What's up?",
                    "Hello buddy!"
                ],
                "A"
            ),

            (
                "Communication",
                "What is important during an interview?",
                [
                    "Clear communication and confidence",
                    "Speaking very fast",
                    "Avoiding eye contact",
                    "Using slang"
                ],
                "A"
            ),

            (
                "Communication",
                "How should you answer a question you don't know?",
                [
                    "Honestly say that you don't know and express willingness to learn.",
                    "Make up an answer.",
                    "Ignore the interviewer.",
                    "Leave the interview."
                ],
                "A"
            ),

            (
                "Communication",
                "What should your body language show?",
                [
                    "Confidence and professionalism",
                    "Fear",
                    "Disinterest",
                    "Anger"
                ],
                "A"
            ),

            (
                "Communication",
                "How should you speak during an interview?",
                [
                    "Clearly and confidently",
                    "Very quickly",
                    "Very softly",
                    "Aggressively"
                ],
                "A"
            )

        ]

        for (
            category,
            question,
            options,
            answer
        ) in seed_questions:

            cursor.execute(
                """
                SELECT id
                FROM interview_questions
                WHERE category = %s
                  AND question = %s
                LIMIT 1
                """,
                (
                    category,
                    question
                )
            )

            if cursor.fetchone() is None:

                cursor.execute(
                    """
                    INSERT INTO interview_questions
                    (
                        category,
                        question,
                        options,
                        answer
                    )
                    VALUES
                    (
                        %s,
                        %s,
                        %s,
                        %s
                    )
                    """,
                    (
                        category,
                        question,
                        json.dumps(options),
                        answer
                    )
                )

        # Convert old seeded HR MCQs into the new HR format.
        # If an old HR row has answer A/B/C/D, preserve the selected option
        # as the full answer, then remove its options.
        cursor.execute("""
            SELECT id, options, answer
            FROM interview_questions
            WHERE category = 'HR'
        """)
        old_hr_rows = cursor.fetchall()

        for row in old_hr_rows:
            old_answer = str(row[2] or "").strip().upper()
            try:
                old_options = json.loads(row[1] or "[]")
            except Exception:
                old_options = []

            full_answer = row[2] or ""
            if old_answer in ["A", "B", "C", "D"] and isinstance(old_options, list):
                index = {"A": 0, "B": 1, "C": 2, "D": 3}[old_answer]
                if len(old_options) > index and str(old_options[index]).strip():
                    full_answer = str(old_options[index]).strip()

            cursor.execute("""
                UPDATE interview_questions
                SET options = %s, answer = %s
                WHERE id = %s
            """, (json.dumps([]), full_answer, row[0]))

        db.commit()

        print(
            "Interview questions table ready."
        )

    except Exception as e:

        if db:
            db.rollback()

        print(
            "INTERVIEW TABLE ERROR:",
            e
        )

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


ensure_interview_questions_table()


# =========================================================
# ADMIN + STUDENT - INTERVIEW QUESTIONS API
# =========================================================

@app.route("/api/admin/interview", methods=["GET"])
def admin_get_interview_questions():
    admin = check_admin_token()
    if not admin:
        return jsonify({"success": False, "error": "Admin login required."}), 401

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        cursor.execute("""
            SELECT id, category, question, options, answer, created_at
            FROM interview_questions
            ORDER BY id ASC
        """)
        questions = cursor.fetchall()

        for q in questions:
            try:
                q["options"] = json.loads(q.get("options") or "[]")
                if not isinstance(q["options"], list):
                    q["options"] = []
            except Exception:
                q["options"] = []

        return jsonify({"success": True, "questions": questions}), 200
    except Exception as e:
        print("INTERVIEW ADMIN GET ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/admin/interview", methods=["POST"])
def add_interview_question():
    admin = check_admin_token()
    if not admin:
        return jsonify({"success": False, "error": "Admin login required."}), 401

    db = None
    cursor = None
    try:
        data = request.get_json() or {}
        category = str(data.get("category", "")).strip()
        question = str(data.get("question", "")).strip()
        options = data.get("options", [])
        answer = str(data.get("answer", "")).strip()

        allowed = {"HR", "Technical", "Common", "Communication"}
        if category not in allowed:
            return jsonify({"success": False, "error": "Invalid interview category."}), 400
        if not question:
            return jsonify({"success": False, "error": "Question is required."}), 400

        if category == "HR":
            # HR = question + complete answer only. No MCQ options.
            options = []
            if not answer:
                return jsonify({"success": False, "error": "HR answer is required."}), 400
        else:
            if not isinstance(options, list):
                return jsonify({"success": False, "error": "Options must be a list."}), 400
            options = [str(x).strip() for x in options if str(x).strip()]
            if len(options) != 4:
                return jsonify({"success": False, "error": "Please provide exactly 4 options."}), 400
            answer = answer.upper()
            if answer not in ["A", "B", "C", "D"]:
                return jsonify({"success": False, "error": "Correct answer must be A, B, C or D."}), 400

        db = get_db_connection()
        cursor = db.cursor()
        cursor.execute("""
            INSERT INTO interview_questions
                (category, question, options, answer)
            VALUES (%s, %s, %s, %s)
        """, (category, question, json.dumps(options), answer))
        db.commit()

        return jsonify({
            "success": True,
            "message": "Question added successfully!",
            "question_id": cursor.lastrowid
        }), 201
    except Exception as e:
        if db:
            db.rollback()
        print("INTERVIEW ADD ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/admin/interview/<int:question_id>", methods=["GET", "PUT", "DELETE"])
def admin_interview_question_detail(question_id):
    admin = check_admin_token()
    if not admin:
        return jsonify({"success": False, "error": "Admin login required."}), 401

    db = None
    cursor = None
    try:
        db = get_db_connection()

        if request.method == "GET":
            cursor = db.cursor(dictionary=True)
            cursor.execute("""
                SELECT id, category, question, options, answer, created_at
                FROM interview_questions
                WHERE id = %s
                LIMIT 1
            """, (question_id,))
            q = cursor.fetchone()
            if not q:
                return jsonify({"success": False, "error": "Interview question not found."}), 404
            try:
                q["options"] = json.loads(q.get("options") or "[]")
                if not isinstance(q["options"], list):
                    q["options"] = []
            except Exception:
                q["options"] = []
            return jsonify({"success": True, "question": q}), 200

        data = request.get_json() or {}
        category = str(data.get("category", "")).strip()
        question = str(data.get("question", "")).strip()
        options = data.get("options", [])
        answer = str(data.get("answer", "")).strip()

        allowed = {"HR", "Technical", "Common", "Communication"}
        if category not in allowed:
            return jsonify({"success": False, "error": "Invalid interview category."}), 400
        if not question:
            return jsonify({"success": False, "error": "Question is required."}), 400

        if category == "HR":
            options = []
            if not answer:
                return jsonify({"success": False, "error": "HR answer is required."}), 400
        else:
            if not isinstance(options, list):
                return jsonify({"success": False, "error": "Options must be a list."}), 400
            options = [str(x).strip() for x in options if str(x).strip()]
            if len(options) != 4:
                return jsonify({"success": False, "error": "Please provide exactly 4 options."}), 400
            answer = answer.upper()
            if answer not in ["A", "B", "C", "D"]:
                return jsonify({"success": False, "error": "Correct answer must be A, B, C or D."}), 400

        cursor = db.cursor()
        cursor.execute("""
            UPDATE interview_questions
            SET category=%s, question=%s, options=%s, answer=%s
            WHERE id=%s
        """, (category, question, json.dumps(options), answer, question_id))
        db.commit()

        if cursor.rowcount == 0:
            return jsonify({"success": False, "error": "Interview question not found."}), 404

        return jsonify({
            "success": True,
            "message": "Question updated successfully!"
        }), 200

    except Exception as e:
        if db:
            db.rollback()
        print("INTERVIEW DETAIL ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/interview", methods=["GET"])
def get_interview_questions():
    db = None
    cursor = None
    try:
        category = str(request.args.get("category", "")).strip()
        category_map = {
            "hr": "HR",
            "technical": "Technical",
            "common": "Common",
            "communication": "Communication"
        }

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        if category:
            key = category.lower()
            if key not in category_map:
                return jsonify({"success": False, "error": "Invalid interview category."}), 400
            cursor.execute("""
                SELECT id, category, question, options, answer, created_at
                FROM interview_questions
                WHERE category=%s
                ORDER BY id ASC
            """, (category_map[key],))
        else:
            cursor.execute("""
                SELECT id, category, question, options, answer, created_at
                FROM interview_questions
                ORDER BY id ASC
            """)

        questions = cursor.fetchall()
        for q in questions:
            try:
                q["options"] = json.loads(q.get("options") or "[]")
                if not isinstance(q["options"], list):
                    q["options"] = []
            except Exception:
                q["options"] = []

        return jsonify({"success": True, "questions": questions}), 200
    except Exception as e:
        print("INTERVIEW FRONTEND ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


# =========================================================
# AI BUILT-IN RESPONSE ENGINE
# =========================================================

def generate_rgukt_placement_ai_response(
    user_query,
    messages
):

    query_lower = (
        user_query
        .lower()
        .strip()
    )

    # -----------------------------------------------------
    # TCS
    # -----------------------------------------------------

    if any(
        k in query_lower
        for k in [
            "tcs",
            "tata consultancy"
        ]
    ):

        return (
            "🎯 **TCS Recruitment Preparation Guide**\n\n"

            "• **Exam Pattern:**\n"
            "  1. Numerical Ability\n"
            "  2. Verbal Ability\n"
            "  3. Reasoning Ability\n"
            "  4. Advanced Quantitative\n"
            "  5. Advanced Reasoning\n"
            "  6. Coding\n\n"

            "• **Important Topics:**\n"
            "  - Percentages\n"
            "  - Profit and Loss\n"
            "  - Time and Work\n"
            "  - Speed and Distance\n"
            "  - Probability\n"
            "  - Arrays\n"
            "  - Strings\n"
            "  - GCD/LCM\n"
            "  - Prime numbers\n"
            "  - Fibonacci\n\n"

            "Practice aptitude and coding regularly."
        )

    # -----------------------------------------------------
    # INFOSYS
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "infosys",
            "infy"
        ]
    ):

        return (
            "🎯 **Infosys Placement Preparation**\n\n"

            "Focus on:\n"
            "• Logical Reasoning\n"
            "• Mathematical Ability\n"
            "• Verbal Ability\n"
            "• Pseudocode\n"
            "• Data Structures\n"
            "• DBMS\n"
            "• SQL\n"
            "• OOP\n"
            "• Technical Interview\n"
            "• HR Interview"
        )

    # -----------------------------------------------------
    # OTHER SERVICE COMPANIES
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "wipro",
            "accenture",
            "cognizant",
            "deloitte"
        ]
    ):

        return (
            "🏢 **Service Company Preparation**\n\n"

            "Prepare:\n"
            "1. Quantitative Aptitude\n"
            "2. Logical Reasoning\n"
            "3. Verbal Ability\n"
            "4. Technical MCQs\n"
            "5. Pseudocode\n"
            "6. Coding\n"
            "7. Communication\n"
            "8. HR Interview"
        )

    # -----------------------------------------------------
    # PRODUCT COMPANIES
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "amazon",
            "microsoft",
            "google",
            "product"
        ]
    ):

        return (
            "🚀 **Product Company Preparation**\n\n"

            "Focus strongly on:\n"
            "• Data Structures\n"
            "• Algorithms\n"
            "• Arrays\n"
            "• Strings\n"
            "• Linked Lists\n"
            "• Trees\n"
            "• Graphs\n"
            "• Dynamic Programming\n"
            "• Recursion\n"
            "• Backtracking\n"
            "• Time Complexity\n"
            "• Space Complexity"
        )

    # -----------------------------------------------------
    # APTITUDE
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "aptitude",
            "quant",
            "math",
            "reasoning",
            "formula"
        ]
    ):

        return (
            "📊 **Aptitude Preparation**\n\n"

            "Important topics:\n"
            "• Percentages\n"
            "• Profit and Loss\n"
            "• Time and Work\n"
            "• Speed, Distance and Time\n"
            "• Simple and Compound Interest\n"
            "• Probability\n"
            "• Permutations and Combinations\n"
            "• Number Systems\n"
            "• Logical Reasoning\n"
            "• Syllogisms\n"
            "• Blood Relations\n"
            "• Seating Arrangement"
        )

    # -----------------------------------------------------
    # CODING
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "code",
            "coding",
            "python",
            "java",
            "c++",
            "sql",
            "data structure",
            "dsa"
        ]
    ):

        return (
            "💻 **Coding Preparation Roadmap**\n\n"

            "Languages available in the portal:\n"
            "• Python\n"
            "• C\n"
            "• C++\n"
            "• Java\n"
            "• SQL\n\n"

            "Important problems:\n"
            "1. Two Sum\n"
            "2. Reverse String\n"
            "3. Palindrome\n"
            "4. Linked List\n"
            "5. Binary Tree Traversal\n"
            "6. Sorting\n"
            "7. Searching\n"
            "8. Hashing\n"
            "9. Sliding Window\n"
            "10. Dynamic Programming"
        )

    # -----------------------------------------------------
    # INTERVIEW
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "interview",
            "hr",
            "star",
            "tell me about yourself",
            "mock"
        ]
    ):

        return (
            "🗣️ **Interview Preparation**\n\n"

            "**Technical Interview:**\n"
            "• DBMS\n"
            "• Operating Systems\n"
            "• Computer Networks\n"
            "• OOP\n"
            "• Data Structures\n"
            "• Projects\n\n"

            "**HR Interview:**\n"
            "• Tell me about yourself\n"
            "• Strengths\n"
            "• Weaknesses\n"
            "• Career goals\n"
            "• Why should we hire you?\n\n"

            "For behavioral questions, you can use the "
            "**STAR method**."
        )

    # -----------------------------------------------------
    # RESUME
    # -----------------------------------------------------

    elif any(
        k in query_lower
        for k in [
            "resume",
            "cv",
            "ats",
            "format"
        ]
    ):

        return (
            "📄 **Resume Preparation**\n\n"

            "For a fresher resume include:\n"
            "1. Name and contact information\n"
            "2. Education\n"
            "3. Technical skills\n"
            "4. Projects\n"
            "5. Internships\n"
            "6. Certifications\n"
            "7. Achievements\n\n"

            "Keep the resume simple and ATS-friendly."
        )

    # -----------------------------------------------------
    # DEFAULT
    # -----------------------------------------------------

    else:

        return (
            "Hello! I am your **RGUKT AI Placement Assistant** 🎓\n\n"

            "I can help you with:\n"
            "• Aptitude\n"
            "• Logical Reasoning\n"
            "• Coding\n"
            "• Python\n"
            "• C\n"
            "• C++\n"
            "• Java\n"
            "• SQL\n"
            "• Technical Interviews\n"
            "• HR Interviews\n"
            "• Resume Preparation\n"
            "• Company Preparation\n\n"

            "Try asking:\n"
            "• How should I prepare for TCS?\n"
            "• Give me SQL interview questions.\n"
            "• Explain aptitude shortcuts.\n"
            "• How can I prepare for coding?"
        )

# ============================================================
# STUDENT PROFILE UPDATE
# ============================================================

@app.route("/api/student/profile", methods=["PUT"])
def update_student_profile():
    db = None
    cursor = None

    try:
        data = request.get_json() or {}

        student_id = data.get("id")
        full_name = str(data.get("full_name", "")).strip()
        email = str(data.get("email", "")).strip()
        mobile = str(data.get("mobile", "")).strip()
        department = str(data.get("department", "")).strip()
        year = str(data.get("year", "")).strip()

        # -----------------------------
        # Validate student ID
        # -----------------------------
        if not student_id:
            return jsonify({
                "success": False,
                "error": "Student ID is required."
            }), 400

        # -----------------------------
        # Validate required fields
        # -----------------------------
        if not full_name:
            return jsonify({
                "success": False,
                "error": "Full name is required."
            }), 400

        if not email:
            return jsonify({
                "success": False,
                "error": "Email is required."
            }), 400

        if not mobile:
            return jsonify({
                "success": False,
                "error": "Mobile number is required."
            }), 400

        if not department:
            return jsonify({
                "success": False,
                "error": "Department is required."
            }), 400

        if not year:
            return jsonify({
                "success": False,
                "error": "Year is required."
            }), 400

        # -----------------------------
        # Connect to database
        # -----------------------------
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        # -----------------------------
        # Check student exists
        # -----------------------------
        cursor.execute(
            """
            SELECT id, roll_number
            FROM students
            WHERE id = %s
            """,
            (student_id,)
        )

        student = cursor.fetchone()

        if not student:
            return jsonify({
                "success": False,
                "error": "Student account not found."
            }), 404

        # -----------------------------
        # Check whether email is already
        # used by another student
        # -----------------------------
        cursor.execute(
            """
            SELECT id
            FROM students
            WHERE email = %s
              AND id != %s
            """,
            (email, student_id)
        )

        existing_email = cursor.fetchone()

        if existing_email:
            return jsonify({
                "success": False,
                "error": "This email is already registered with another student."
            }), 409

        # -----------------------------
        # Update student profile
        # -----------------------------
        cursor.execute(
            """
            UPDATE students
            SET
                full_name = %s,
                email = %s,
                mobile = %s,
                department = %s,
                year = %s
            WHERE id = %s
            """,
            (
                full_name,
                email,
                mobile,
                department,
                year,
                student_id
            )
        )

        db.commit()

        # -----------------------------
        # Return updated student data
        # -----------------------------
        return jsonify({
            "success": True,
            "message": "Profile updated successfully!",
            "student": {
                "id": student_id,
                "full_name": full_name,
                "roll_number": student["roll_number"],
                "email": email,
                "mobile": mobile,
                "department": department,
                "year": year
            }
        }), 200

    except Exception as e:

        if db:
            db.rollback()

        print("PROFILE UPDATE ERROR:", e)

        return jsonify({
            "success": False,
            "error": "Unable to update profile."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()
# ============================================================
# STUDENT CHANGE PASSWORD
# ============================================================

@app.route("/api/student/password", methods=["PUT"])
def change_student_password():
    db = None
    cursor = None

    try:
        data = request.get_json() or {}

        student_id = data.get("id")
        current_password = str(
            data.get("current_password", "")
        )
        new_password = str(
            data.get("new_password", "")
        )

        # -----------------------------
        # Validate student ID
        # -----------------------------
        if not student_id:
            return jsonify({
                "success": False,
                "error": "Student ID is required."
            }), 400

        # -----------------------------
        # Validate current password
        # -----------------------------
        if not current_password:
            return jsonify({
                "success": False,
                "error": "Current password is required."
            }), 400

        # -----------------------------
        # Validate new password
        # -----------------------------
        if not new_password:
            return jsonify({
                "success": False,
                "error": "New password is required."
            }), 400

        if len(new_password) < 6:
            return jsonify({
                "success": False,
                "error": "New password must contain at least 6 characters."
            }), 400

        # -----------------------------
        # Connect to database
        # -----------------------------
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        # -----------------------------
        # Get current password hash
        # -----------------------------
        cursor.execute(
            """
            SELECT id, password
            FROM students
            WHERE id = %s
            """,
            (student_id,)
        )

        student = cursor.fetchone()

        if not student:
            return jsonify({
                "success": False,
                "error": "Student account not found."
            }), 404

        # -----------------------------
        # Check current password
        # -----------------------------
        if not check_password_hash(
            student["password"],
            current_password
        ):
            return jsonify({
                "success": False,
                "error": "Current password is incorrect."
            }), 401

        # -----------------------------
        # Make sure new password is
        # different from old password
        # -----------------------------
        if check_password_hash(
            student["password"],
            new_password
        ):
            return jsonify({
                "success": False,
                "error": "New password must be different from your current password."
            }), 400

        # -----------------------------
        # Hash new password
        # -----------------------------
        new_password_hash = generate_password_hash(
            new_password
        )

        # -----------------------------
        # Update password
        # -----------------------------
        cursor.execute(
            """
            UPDATE students
            SET password = %s
            WHERE id = %s
            """,
            (
                new_password_hash,
                student_id
            )
        )

        db.commit()

        return jsonify({
            "success": True,
            "message": "Password changed successfully!"
        }), 200

    except Exception as e:

        if db:
            db.rollback()

        print("PASSWORD CHANGE ERROR:", e)

        return jsonify({
            "success": False,
            "error": "Unable to change password."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()
# =========================================================
# COMPANY MANAGEMENT APIs
# =========================================================

@app.route("/api/companies", methods=["GET"])
def get_companies():

    db = None
    cursor = None

    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                name,
                url,
                created_at
            FROM companies
            ORDER BY id DESC
        """)

        companies = cursor.fetchall()

        return jsonify({
            "success": True,
            "companies": companies
        }), 200

    except Exception as e:

        print("GET COMPANIES ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - GET COMPANIES
# =========================================================

@app.route("/api/admin/companies", methods=["GET"])
def admin_get_companies():

    admin = check_admin_token()

    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                name,
                url,
                created_at
            FROM companies
            ORDER BY id DESC
        """)

        companies = cursor.fetchall()

        return jsonify({
            "success": True,
            "companies": companies
        }), 200

    except Exception as e:

        print("ADMIN GET COMPANIES ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - ADD COMPANY
# =========================================================

@app.route("/api/admin/companies", methods=["POST"])
def admin_add_company():

    admin = check_admin_token()

    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json() or {}

        name = str(data.get("name", "")).strip()
        url = str(data.get("url", "")).strip()

        if not name:
            return jsonify({
                "success": False,
                "error": "Company name is required."
            }), 400

        if not url:
            return jsonify({
                "success": False,
                "error": "Company URL is required."
            }), 400

        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute("""
            INSERT INTO companies
            (name, url)
            VALUES (%s, %s)
        """, (
            name,
            url
        ))

        db.commit()

        company_id = cursor.lastrowid

        return jsonify({
            "success": True,
            "message": "Company added successfully.",
            "company_id": company_id
        }), 201

    except Exception as e:

        if db:
            db.rollback()

        print("ADD COMPANY ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - UPDATE COMPANY
# =========================================================

@app.route("/api/admin/companies/<int:company_id>", methods=["PUT"])
def admin_update_company(company_id):

    admin = check_admin_token()

    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        data = request.get_json() or {}

        name = str(data.get("name", "")).strip()
        url = str(data.get("url", "")).strip()

        if not name:
            return jsonify({
                "success": False,
                "error": "Company name is required."
            }), 400

        if not url:
            return jsonify({
                "success": False,
                "error": "Company URL is required."
            }), 400

        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute("""
            UPDATE companies
            SET
                name = %s,
                url = %s
            WHERE id = %s
        """, (
            name,
            url,
            company_id
        ))

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error": "Company not found."
            }), 404

        db.commit()

        return jsonify({
            "success": True,
            "message": "Company updated successfully."
        }), 200

    except Exception as e:

        if db:
            db.rollback()

        print("UPDATE COMPANY ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()


# =========================================================
# ADMIN - DELETE COMPANY
# =========================================================

@app.route("/api/admin/companies/<int:company_id>", methods=["DELETE"])
def admin_delete_company(company_id):

    admin = check_admin_token()

    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute("""
            DELETE FROM companies
            WHERE id = %s
        """, (
            company_id,
        ))

        if cursor.rowcount == 0:

            return jsonify({
                "success": False,
                "error": "Company not found."
            }), 404

        db.commit()

        return jsonify({
            "success": True,
            "message": "Company deleted successfully."
        }), 200

    except Exception as e:

        if db:
            db.rollback()

        print("DELETE COMPANY ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()
# =========================================================
# ADMIN DASHBOARD STATISTICS
# =========================================================

@app.route("/api/admin/statistics", methods=["GET"])
def admin_statistics():

    admin = check_admin_token()

    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required."
        }), 401

    db = None
    cursor = None

    try:

        db = get_db_connection()

        cursor = db.cursor(dictionary=True)

        # -----------------------------------------
        # REGISTERED STUDENTS
        # -----------------------------------------

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM students
        """)

        total_students = cursor.fetchone()["total"]


        # -----------------------------------------
        # APTITUDE QUESTIONS
        # -----------------------------------------

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM aptitude_questions
        """)

        total_aptitude = cursor.fetchone()["total"]


        # -----------------------------------------
        # CODING QUESTIONS
        # -----------------------------------------

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM coding_questions
        """)

        total_coding = cursor.fetchone()["total"]


        # -----------------------------------------
        # COMPANIES
        # -----------------------------------------

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM companies
        """)

        total_companies = cursor.fetchone()["total"]


        # -----------------------------------------
        # SEND COUNTS
        # -----------------------------------------

        return jsonify({

            "success": True,

            "statistics": {

                "students": total_students,

                "aptitude": total_aptitude,

                "coding": total_coding,

                "companies": total_companies

            }

        }), 200


    except mysql.connector.Error as e:

        print(
            "ADMIN STATISTICS MYSQL ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error":
                "Database error: " + str(e)

        }), 500


    except Exception as e:

        print(
            "ADMIN STATISTICS ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()

# =========================================================
# AI CHATBOT - GOOGLE GEMINI
# =========================================================

@app.route(
    "/api/chat",
    methods=["POST"]
)
def chat():

    try:

        # -------------------------------------------------
        # GET REQUEST DATA
        # -------------------------------------------------

        data = request.get_json(silent=True) or {}
        messages = data.get("messages", [])

        if not isinstance(messages, list) or not messages:
            return jsonify({
                "success": False,
                "error": "No message received."
            }), 400

        # -------------------------------------------------
        # GET GEMINI API KEY
        # -------------------------------------------------

        gemini_api_key = os.getenv(
            "GEMINI_API_KEY",
            ""
        ).strip()

        if not gemini_api_key:
            print("GEMINI API KEY NOT FOUND")
            return jsonify({
                "success": False,
                "error":
                    "Gemini API key is not configured. "
                    "Please add GEMINI_API_KEY to your .env file."
            }), 500

        # -------------------------------------------------
        # RGUKT AI SYSTEM INSTRUCTION
        # -------------------------------------------------

        system_instruction = """
You are the RGUKT Placement AI Assistant.

You are an AI assistant specially designed to help RGUKT students prepare for campus placements.

You can help students with:
1. Aptitude
2. Quantitative Aptitude
3. Logical Reasoning
4. Verbal Ability
5. Coding
6. Python
7. C
8. C++
9. Java
10. SQL
11. Technical Interviews
12. HR Interviews
13. Communication Skills
14. Resume Preparation
15. ATS Resume
16. Placement Preparation
17. Company Preparation
18. Campus Placements

Answer in a simple and student-friendly way.

For technical questions:
- Explain step by step.
- Give examples.
- Use bullet points when useful.
- Give code when requested.
- Explain code clearly.
- Avoid unnecessarily complicated language.

For placement questions:
- Give practical preparation advice.
- Mention important topics.
- Give examples of interview questions when useful.

If the student asks a general question, answer normally and helpfully.

Do not claim that you are a human.

Your name is:
RGUKT Placement AI Assistant.
"""

        # -------------------------------------------------
        # BUILD GEMINI CONTENT
        # Keep only recent history for faster requests.
        # -------------------------------------------------

        valid_messages = []

        for message in messages[-8:]:

            if not isinstance(message, dict):
                continue

            role = message.get("role", "user")
            content = str(message.get("content", "")).strip()

            if not content:
                continue

            gemini_role = "model" if role in ("assistant", "model") else "user"

            valid_messages.append({
                "role": gemini_role,
                "parts": [{"text": content}]
            })

        if not valid_messages:
            return jsonify({
                "success": False,
                "error": "No valid message found."
            }), 400

        # -------------------------------------------------
        # GEMINI REQUEST BODY
        # Gemini 3.8 Flash does not need temperature/top_p/top_k.
        # Smaller output limit also improves response speed.
        # -------------------------------------------------

        payload = {
            "systemInstruction": {
                "parts": [
                    {"text": system_instruction}
                ]
            },
            "contents": valid_messages,
            "generationConfig": {
                "maxOutputTokens": 700
            }
        }

        # -------------------------------------------------
        # FAST GEMINI MODEL FALLBACK
        # One request to each model only. No long retry loop.
        # -------------------------------------------------

        models = [
            "gemini-3.8-flash",
            "gemini-3.7-flash",
            "gemini-3.5-flash-lite"
        ]

        last_error = None

        for index, model in enumerate(models):

            gemini_url = (
                "https://generativelanguage.googleapis.com/"
                "v1beta/models/"
                + model
                + ":generateContent"
            )

            print()
            print("========================================")
            print("GEMINI AI REQUEST")
            print("Model:", model)
            print("========================================")

            try:

                response = requests.post(
                    gemini_url,
                    headers={
                        "x-goog-api-key": gemini_api_key,
                        "Content-Type": "application/json"
                    },
                    json=payload,
                    timeout=60
                )

            except requests.exceptions.Timeout:

                print(f"{model} timed out. Trying next model...")
                last_error = "Gemini request timed out."

                if index < len(models) - 1:
                    continue
                break

            except requests.exceptions.ConnectionError as e:

                print(f"{model} connection error:", e)
                last_error = "Could not connect to Gemini API."

                if index < len(models) - 1:
                    continue
                break

            except requests.exceptions.RequestException as e:

                print(f"{model} request error:", e)
                last_error = str(e)

                if index < len(models) - 1:
                    continue
                break

            # -------------------------------------------------
            # SUCCESS
            # -------------------------------------------------

            if response.status_code == 200:

                try:
                    result = response.json()
                    reply = (
                        result
                        .get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                        .strip()
                    )
                except (ValueError, AttributeError, IndexError, TypeError):
                    reply = ""

                if reply:
                    print("GEMINI RESPONSE SUCCESS")
                    return jsonify({
                        "success": True,
                        "reply": reply
                    }), 200

                last_error = "Gemini returned an empty response."

                if index < len(models) - 1:
                    continue
                break

            # -------------------------------------------------
            # TEMPORARY BUSY / RATE LIMIT
            # -------------------------------------------------

            if response.status_code in (429, 503):

                print("\\n========== GEMINI CAPACITY / QUOTA ERROR ==========")
                print("Model:", model)
                print("HTTP status:", response.status_code)
                print("Response:", response.text)
                print("===================================================\\n")

                # 429 usually means quota/rate limit; 503 means temporary overload.
                if response.status_code == 429:
                    last_error = (
                        "Gemini rate limit or quota exceeded. "
                        "Check your Google AI Studio API quota and billing settings."
                    )
                else:
                    last_error = (
                        "Gemini service is temporarily overloaded (503)."
                    )

                if index < len(models) - 1:
                    time.sleep(2)
                    continue
                break

            # -------------------------------------------------
            # OTHER API ERROR - DO NOT RETRY
            # -------------------------------------------------

            print("GEMINI API ERROR")
            print("Status:", response.status_code)
            print("Response:", response.text)

            last_error = "Gemini API error: " + response.text
            break

        # -------------------------------------------------
        # FINAL ERROR
        # -------------------------------------------------

        if last_error == "Gemini is temporarily busy.":
            user_error = (
                "Gemini is temporarily busy. "
                "Please try again in a few seconds."
            )
        else:
            user_error = last_error or "Gemini could not generate a response."

        return jsonify({
            "success": False,
            "error": user_error
        }), 503

    except Exception as e:

        print("GEMINI CHAT ERROR:", e)

        return jsonify({
            "success": False,
            "error": "AI Assistant error: " + str(e)
        }), 500



# =========================================================
# STUDENT CONTACT / MESSAGE API
# =========================================================

def ensure_student_messages_table(cursor):
    """Create the message table if it is missing in the configured database."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_messages (
            id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            student_name VARCHAR(150) NOT NULL,
            roll_number VARCHAR(50) NULL,
            email VARCHAR(190) NOT NULL,
            subject VARCHAR(200) NOT NULL,
            message TEXT NOT NULL,
            status VARCHAR(30) NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_student_messages_created (created_at),
            INDEX idx_student_messages_status (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def _save_student_message():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form.to_dict()

    student_name = str(
        data.get("student_name") or data.get("full_name") or data.get("name") or ""
    ).strip()
    roll_number = str(data.get("roll_number") or "").strip()
    email = str(data.get("email") or "").strip()
    subject = str(data.get("subject") or "Contact message").strip()
    message_text = str(data.get("message") or data.get("complaint") or "").strip()

    if not student_name or not email or not subject or not message_text:
        return jsonify({
            "success": False,
            "error": "Name, email, subject and message are required."
        }), 400

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()
        ensure_student_messages_table(cursor)
        cursor.execute("""
            INSERT INTO student_messages
                (student_name, roll_number, email, subject, message, status)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (student_name, roll_number or None, email, subject, message_text, "Pending"))
        message_id = cursor.lastrowid
        db.commit()
        app.logger.info("Student message %s saved", message_id)
        return jsonify({
            "success": True,
            "message": "Your message has been sent successfully.",
            "id": message_id
        }), 201

    except mysql.connector.Error as e:
        if db:
            db.rollback()
        app.logger.exception("STUDENT MESSAGE DATABASE ERROR")
        # The detailed error is logged only in the server terminal.
        return jsonify({
            "success": False,
            "error": "Database error while saving your message. Check the Flask terminal for the exact MySQL error."
        }), 500
    except Exception:
        if db:
            db.rollback()
        app.logger.exception("STUDENT MESSAGE SAVE ERROR")
        return jsonify({
            "success": False,
            "error": "Unable to save your message. Check the Flask terminal for details."
        }), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/messages", methods=["POST"])
def create_student_message():
    return _save_student_message()


@app.route("/api/complaints", methods=["POST"])
def create_student_complaint():
    return _save_student_message()


@app.route("/api/contact", methods=["POST"])
def create_contact_message():
    return _save_student_message()


@app.route("/api/admin/messages", methods=["GET"])
def admin_get_student_messages():
    if not check_admin_token():
        return jsonify({"success": False, "error": "Admin login required. Please log in again."}), 401

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        ensure_student_messages_table(cursor)
        db.commit()
        cursor.execute("""
    SELECT
        id,
        student_name,
        roll_number,
        email,
        subject,
        COALESCE(message, complaint) AS message,
        status,
        created_at
    FROM student_messages
    ORDER BY id DESC
""")
        rows = cursor.fetchall()
        for row in rows:
            if row.get("created_at"):
                row["created_at"] = row["created_at"].strftime("%Y-%m-%d %H:%M:%S")
        return jsonify({"success": True, "messages": rows, "total": len(rows)}), 200
    except Exception:
        if db:
            db.rollback()
        app.logger.exception("ADMIN STUDENT MESSAGES ERROR")
        return jsonify({
            "success": False,
            "error": "Unable to load student messages. Check the Flask terminal."
        }), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/admin/messages/<int:message_id>", methods=["PUT"])
def admin_update_student_message(message_id):
    if not check_admin_token():
        return jsonify({"success": False, "error": "Admin login required. Please log in again."}), 401

    data = request.get_json(silent=True) or {}
    status = str(data.get("status") or "").strip()
    if status not in ("Pending", "In Progress", "Resolved", "Closed"):
        return jsonify({"success": False, "error": "Invalid message status."}), 400

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE student_messages SET status = %s WHERE id = %s",
            (status, message_id)
        )
        if cursor.rowcount == 0:
            db.rollback()
            return jsonify({"success": False, "error": "Message not found or status unchanged."}), 404
        db.commit()
        return jsonify({"success": True, "message": "Message status updated."}), 200
    except Exception:
        if db:
            db.rollback()
        app.logger.exception("UPDATE STUDENT MESSAGE ERROR")
        return jsonify({"success": False, "error": "Unable to update message status."}), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


# =========================================================
# ADMIN - ANNOUNCEMENTS / NOTIFICATIONS
# Uses the signed admin token authentication (check_admin_token).
# Table is created automatically when these APIs are called.
# =========================================================

def ensure_notifications_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(200) NOT NULL,
            message TEXT NOT NULL,
            category VARCHAR(100) NOT NULL DEFAULT 'General',
            recipient_student_id INT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_notifications_recipient (recipient_student_id),
            INDEX idx_notifications_created (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


@app.route("/api/admin/notifications", methods=["POST"])
def admin_send_notification():
    admin = check_admin_token()
    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required. Please log in again."
        }), 401

    db = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        message = str(data.get("message", "")).strip()
        category = str(data.get("category") or "General").strip()
        student_id = data.get("recipient_student_id")

        if not title or not message:
            return jsonify({
                "success": False,
                "error": "Title and message are required."
            }), 400

        if len(title) > 200:
            return jsonify({
                "success": False,
                "error": "Title must be 200 characters or fewer."
            }), 400

        if student_id in (None, "", "null"):
            student_id = None
        else:
            try:
                student_id = int(student_id)
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "error": "Please provide a valid student ID."
                }), 400

            if student_id <= 0:
                return jsonify({
                    "success": False,
                    "error": "Please provide a valid student ID."
                }), 400

        db = get_db_connection()
        cursor = db.cursor()
        ensure_notifications_table(cursor)

        if student_id is not None:
            cursor.execute(
                "SELECT id FROM students WHERE id = %s LIMIT 1",
                (student_id,)
            )
            if cursor.fetchone() is None:
                return jsonify({
                    "success": False,
                    "error": "No registered student was found with that ID."
                }), 404

        cursor.execute("""
            INSERT INTO notifications
                (title, message, category, recipient_student_id)
            VALUES (%s, %s, %s, %s)
        """, (title, message, category, student_id))

        notification_id = cursor.lastrowid
        db.commit()

        return jsonify({
            "success": True,
            "message": "Announcement sent successfully.",
            "id": notification_id
        }), 201

    except Exception as e:
        if db:
            db.rollback()
        print("SEND NOTIFICATION ERROR:", repr(e))
        return jsonify({
            "success": False,
            "error": "Unable to save announcement. Check the Flask terminal for details."
        }), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/admin/notifications", methods=["GET"])
def admin_get_notifications():
    admin = check_admin_token()
    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required. Please log in again."
        }), 401

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        ensure_notifications_table(cursor)
        db.commit()

        cursor.execute("""
            SELECT
                id,
                title,
                message,
                category,
                recipient_student_id,
                DATE_FORMAT(created_at, '%d-%m-%Y %h:%i %p') AS created_at
            FROM notifications
            ORDER BY created_at DESC, id DESC
        """)
        notifications = cursor.fetchall()

        return jsonify({
            "success": True,
            "notifications": notifications
        }), 200
    except Exception as e:
        if db:
            db.rollback()
        print("GET NOTIFICATIONS ERROR:", repr(e))
        return jsonify({
            "success": False,
            "error": "Unable to load announcements. Check the Flask terminal for details."
        }), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


@app.route("/api/admin/notifications/<int:notification_id>", methods=["DELETE"])
def admin_delete_notification(notification_id):
    admin = check_admin_token()
    if not admin:
        return jsonify({
            "success": False,
            "error": "Admin login required. Please log in again."
        }), 401

    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()
        ensure_notifications_table(cursor)
        cursor.execute(
            "DELETE FROM notifications WHERE id = %s",
            (notification_id,)
        )

        if cursor.rowcount == 0:
            db.rollback()
            return jsonify({
                "success": False,
                "error": "Announcement not found."
            }), 404

        db.commit()
        return jsonify({
            "success": True,
            "message": "Announcement deleted successfully."
        }), 200
    except Exception as e:
        if db:
            db.rollback()
        print("DELETE NOTIFICATION ERROR:", repr(e))
        return jsonify({
            "success": False,
            "error": "Unable to delete announcement. Check the Flask terminal for details."
        }), 500
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


# =========================================================
# ADMIN LOGIN PAGE
# =========================================================

@app.route("/admin")
def admin_page():

    return send_from_directory(
        BASE_DIR,
        "admin_login.html"
    )
# ==========================================
# STUDENT - GET ANNOUNCEMENTS
# ==========================================

@app.route("/api/student/notifications", methods=["GET"])
def get_student_notifications():

    db = None
    cursor = None

    try:
        student_id = request.args.get("student_id", type=int)

        if not student_id:
            return jsonify({
                "success": False,
                "error": "Student ID is required."
            }), 400

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                title,
                message,
                category,
                created_at
            FROM notifications
            WHERE recipient_student_id IS NULL
               OR recipient_student_id = %s
            ORDER BY created_at DESC
        """, (student_id,))

        notifications = cursor.fetchall()

        for notification in notifications:
            if notification.get("created_at"):
                notification["created_at"] = (
                    notification["created_at"].strftime(
                        "%d-%m-%Y %I:%M %p"
                    )
                )

        return jsonify({
            "success": True,
            "notifications": notifications
        }), 200

    except Exception as e:

        print("STUDENT NOTIFICATIONS ERROR:", repr(e))

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db:
            db.close()

# =========================================================
# START SERVER
# =========================================================

if __name__ == "__main__":

    print()
    print("========================================")
    print("RGUKT PLACEMENT PORTAL")
    print("========================================")

    print(
        "Student Portal : "
        "http://127.0.0.1:5000/"
    )

    print(
        "Admin Panel    : "
        "http://127.0.0.1:5000/admin"
    )

    print("========================================")
    print()

    app.run(

        host="127.0.0.1",

        port=5000,

        debug=True

    )
