import re
from functools import wraps
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    get_jwt_identity,
    jwt_required,
    verify_jwt_in_request,
)
from extensions import bcrypt, db
from models import Department, User
from services.notifications import create_notification

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_college_email(email: str) -> bool:
    if not email or not EMAIL_REGEX.match(email):
        return False
    allowed = current_app.config.get("ALLOWED_EMAIL_DOMAINS", [])
    if not allowed or "*" in allowed:
        return True
    domain = email.rsplit("@", 1)[1].lower()
    return any(domain == d or domain.endswith("." + d) for d in allowed)


def get_current_user():
    try:
        user_id = get_jwt_identity()
        if user_id is None:
            return None
        return db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None


def roles_required(*allowed_roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            user = get_current_user()
            if not user or not user.is_active:
                return jsonify({"error": "Account not found or deactivated."}), 401
            if user.role not in allowed_roles:
                return (
                    jsonify({"error": "Forbidden: insufficient privileges for this action."}),
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = (data.get("role") or "student").strip().lower()
    department_id = data.get("department_id")
    roll_or_employee_id = (data.get("roll_or_employee_id") or "").strip() or None
    phone = (data.get("phone") or "").strip() or None

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    if not is_valid_college_email(email):
        allowed = ", ".join(current_app.config.get("ALLOWED_EMAIL_DOMAINS", []))
        return (
            jsonify(
                {
                    "error": f"Please use a valid college email address (allowed domains: {allowed})."
                }
            ),
            400,
        )
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    # Prevent privilege escalation: public registration only permits student or faculty
    if role not in ("student", "faculty"):
        return (
            jsonify({"error": "Public registration is restricted to student or faculty accounts."}),
            403,
        )

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists."}), 409

    if department_id is not None and department_id != "":
        try:
            department_id = int(department_id)
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid department selected."}), 400
        if not db.session.get(Department, department_id):
            return jsonify({"error": "Selected department does not exist."}), 400
    else:
        department_id = None

    pw_hash = bcrypt.generate_password_hash(password).decode("utf-8")
    user = User(
        full_name=full_name,
        email=email,
        password_hash=pw_hash,
        role=role,
        department_id=department_id,
        roll_or_employee_id=roll_or_employee_id,
        phone=phone,
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()

    create_notification(
        user_id=user.id,
        title="Welcome to Campus Lost & Found",
        message="Your account is ready. You can now report lost or found items and review AI-suggested matches.",
        notif_type="system",
        send_email=False,
    )
    db.session.commit()

    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role, "department_id": user.department_id},
    )
    return (
        jsonify(
            {
                "message": "Registration successful.",
                "access_token": token,
                "user": user.to_dict(include_private=True),
            }
        ),
        201,
    )


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not bcrypt.check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password."}), 401
    if not user.is_active:
        return jsonify({"error": "This account has been deactivated. Contact Main Admin."}), 403

    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role, "department_id": user.department_id},
    )
    return jsonify(
        {
            "message": "Login successful.",
            "access_token": token,
            "user": user.to_dict(include_private=True),
        }
    )


@auth_bp.route("/logout", methods=["POST"])
@jwt_required(optional=True)
def logout():
    # Stateless JWT logout; client clears token
    return jsonify({"message": "Logged out successfully."})


@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def me():
    user = get_current_user()
    if not user or not user.is_active:
        return jsonify({"error": "Account not found or inactive."}), 401
    return jsonify({"user": user.to_dict(include_private=True)})


@auth_bp.route("/profile", methods=["PUT"])
@jwt_required()
def update_profile():
    user = get_current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404
    data = request.get_json(silent=True) or {}
    if "full_name" in data and len((data["full_name"] or "").strip()) >= 2:
        user.full_name = data["full_name"].strip()
    if "phone" in data:
        user.phone = (data["phone"] or "").strip() or None
    if "roll_or_employee_id" in data:
        user.roll_or_employee_id = (data["roll_or_employee_id"] or "").strip() or None
    db.session.commit()
    return jsonify({"message": "Profile updated.", "user": user.to_dict(include_private=True)})
