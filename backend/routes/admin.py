import csv
import io
from collections import Counter, defaultdict
from flask import Blueprint, Response, jsonify, request
from extensions import bcrypt, db
from models import (
    Category,
    Claim,
    Department,
    FoundItem,
    ItemMatch,
    LostItem,
    RecoveryRecord,
    USER_ROLES,
    User,
)
from routes.auth import get_current_user, roles_required
from services.ai_matcher import get_active_image_engine

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@admin_bp.route("/analytics", methods=["GET"])
@roles_required("main_admin")
def analytics():
    total_users = User.query.count()
    total_lost = LostItem.query.count()
    total_found = FoundItem.query.count()
    potential_matches = ItemMatch.query.count()
    pending_claims = Claim.query.filter(
        Claim.status.in_(("Pending", "Under Verification", "Evidence Requested"))
    ).count()
    recovered_lost = LostItem.query.filter(LostItem.status.in_(("Returned", "Closed"))).count()
    recovered_found = FoundItem.query.filter(FoundItem.status.in_(("Returned", "Closed"))).count()
    unclaimed_items = FoundItem.query.filter(
        ~FoundItem.status.in_(("Returned", "Closed"))
    ).count()

    # Category breakdown
    categories = Category.query.all()
    by_category = []
    for cat in categories:
        l_cnt = LostItem.query.filter_by(category_id=cat.id).count()
        f_cnt = FoundItem.query.filter_by(category_id=cat.id).count()
        by_category.append({"name": cat.name, "lost": l_cnt, "found": f_cnt, "total": l_cnt + f_cnt})
    by_category.sort(key=lambda x: x["total"], reverse=True)

    # Status distribution
    status_counter = Counter()
    for item in LostItem.query.with_entities(LostItem.status).all():
        status_counter[item.status] += 1
    for item in FoundItem.query.with_entities(FoundItem.status).all():
        status_counter[item.status] += 1
    by_status = [{"status": k, "count": v} for k, v in status_counter.items()]

    # Department breakdown
    depts = Department.query.all()
    by_department = []
    for d in depts:
        l_cnt = LostItem.query.filter_by(department_id=d.id).count()
        f_cnt = FoundItem.query.filter_by(department_id=d.id).count()
        r_cnt = (
            LostItem.query.filter(
                LostItem.department_id == d.id, LostItem.status.in_(("Returned", "Closed"))
            ).count()
            + FoundItem.query.filter(
                FoundItem.department_id == d.id, FoundItem.status.in_(("Returned", "Closed"))
            ).count()
        )
        by_department.append(
            {"code": d.code, "name": d.name, "lost": l_cnt, "found": f_cnt, "recovered": r_cnt}
        )

    # Monthly trend from real item dates
    monthly_map = defaultdict(lambda: {"lost": 0, "found": 0, "recovered": 0})
    for l_item in LostItem.query.all():
        key = l_item.date_lost.strftime("%Y-%m") if l_item.date_lost else "Unknown"
        monthly_map[key]["lost"] += 1
        if l_item.status in ("Returned", "Closed"):
            monthly_map[key]["recovered"] += 1
    for f_item in FoundItem.query.all():
        key = f_item.date_found.strftime("%Y-%m") if f_item.date_found else "Unknown"
        monthly_map[key]["found"] += 1
        if f_item.status in ("Returned", "Closed"):
            monthly_map[key]["recovered"] += 1
    monthly_trend = [{"month": k, **v} for k, v in sorted(monthly_map.items())]

    # Match score distribution
    match_buckets = {"High (70-100%)": 0, "Medium (45-69%)": 0, "Low (<45%)": 0}
    for m in ItemMatch.query.with_entities(ItemMatch.overall_score).all():
        if m.overall_score >= 70:
            match_buckets["High (70-100%)"] += 1
        elif m.overall_score >= 45:
            match_buckets["Medium (45-69%)"] += 1
        else:
            match_buckets["Low (<45%)"] += 1

    # Role counts
    role_counts = Counter(u.role for u in User.query.with_entities(User.role).all())

    recent_recoveries = (
        RecoveryRecord.query.order_by(RecoveryRecord.created_at.desc()).limit(15).all()
    )

    recovery_rate = (
        round((recovered_found / total_found) * 100, 1) if total_found > 0 else 0.0
    )

    return jsonify(
        {
            "kpis": {
                "total_users": total_users,
                "total_lost_items": total_lost,
                "total_found_items": total_found,
                "potential_matches": potential_matches,
                "pending_claims": pending_claims,
                "recovered_items": recovered_found + recovered_lost,
                "recovered_found_items": recovered_found,
                "unclaimed_items": unclaimed_items,
                "recovery_rate": recovery_rate,
            },
            "charts": {
                "by_category": by_category,
                "by_status": by_status,
                "by_department": by_department,
                "monthly_trend": monthly_trend,
                "match_buckets": [{"label": k, "count": v} for k, v in match_buckets.items()],
                "by_role": [{"role": k, "count": v} for k, v in role_counts.items()],
            },
            "recent_recoveries": [r.to_dict() for r in recent_recoveries],
            "image_engine": get_active_image_engine(),
        }
    )


# ---------------------------------------------------------------------------
# USER MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/users", methods=["GET"])
@roles_required("main_admin")
def list_users():
    role = request.args.get("role")
    q_str = (request.args.get("q") or "").strip()
    q = User.query
    if role:
        q = q.filter_by(role=role)
    if q_str:
        like = f"%{q_str}%"
        q = q.filter(db.or_(User.full_name.ilike(like), User.email.ilike(like)))
    users = q.order_by(User.created_at.desc()).all()
    return jsonify({"users": [u.to_dict(include_private=True) for u in users]})


@admin_bp.route("/users", methods=["POST"])
@roles_required("main_admin")
def create_user():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = (data.get("role") or "student").strip().lower()
    department_id = data.get("department_id")

    if len(full_name) < 2 or not email or len(password) < 6:
        return jsonify({"error": "Valid name, email, and password (min 6 chars) required."}), 400
    if role not in USER_ROLES:
        return jsonify({"error": "Invalid user role."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists."}), 409

    user = User(
        full_name=full_name,
        email=email,
        password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
        role=role,
        department_id=int(department_id) if department_id else None,
        roll_or_employee_id=(data.get("roll_or_employee_id") or "").strip() or None,
        phone=(data.get("phone") or "").strip() or None,
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    return jsonify({"message": "User created.", "user": user.to_dict(include_private=True)}), 201


@admin_bp.route("/users/<int:user_id>", methods=["PATCH"])
@roles_required("main_admin")
def update_user(user_id):
    current = get_current_user()
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    data = request.get_json(silent=True) or {}
    if "role" in data and data["role"] in USER_ROLES:
        user.role = data["role"]
    if "is_active" in data:
        if user.id == current.id and not data["is_active"]:
            return jsonify({"error": "You cannot deactivate your own admin account."}), 400
        user.is_active = bool(data["is_active"])
    if "department_id" in data:
        user.department_id = int(data["department_id"]) if data["department_id"] else None
    db.session.commit()
    return jsonify({"message": "User updated.", "user": user.to_dict(include_private=True)})


# ---------------------------------------------------------------------------
# DEPARTMENTS CRUD
# ---------------------------------------------------------------------------
@admin_bp.route("/departments", methods=["POST"])
@roles_required("main_admin")
def create_department():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().upper()
    if not name or not code:
        return jsonify({"error": "Department name and code are required."}), 400
    if Department.query.filter(db.or_(Department.name == name, Department.code == code)).first():
        return jsonify({"error": "Department name or code already exists."}), 409
    dept = Department(
        name=name,
        code=code,
        office_location=(data.get("office_location") or "").strip() or None,
        contact_email=(data.get("contact_email") or "").strip() or None,
    )
    db.session.add(dept)
    db.session.commit()
    return jsonify({"message": "Department created.", "department": dept.to_dict()}), 201


@admin_bp.route("/departments/<int:dept_id>", methods=["DELETE"])
@roles_required("main_admin")
def delete_department(dept_id):
    dept = db.session.get(Department, dept_id)
    if not dept:
        return jsonify({"error": "Department not found."}), 404
    db.session.delete(dept)
    db.session.commit()
    return jsonify({"message": "Department deleted."})


# ---------------------------------------------------------------------------
# CATEGORIES CRUD
# ---------------------------------------------------------------------------
@admin_bp.route("/categories", methods=["POST"])
@roles_required("main_admin")
def create_category():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Category name is required."}), 400
    if Category.query.filter_by(name=name).first():
        return jsonify({"error": "Category already exists."}), 409
    cat = Category(
        name=name,
        description=(data.get("description") or "").strip() or None,
        icon=(data.get("icon") or "package").strip(),
        is_active=True,
    )
    db.session.add(cat)
    db.session.commit()
    return jsonify({"message": "Category created.", "category": cat.to_dict()}), 201


@admin_bp.route("/categories/<int:cat_id>", methods=["DELETE"])
@roles_required("main_admin")
def delete_category(cat_id):
    cat = db.session.get(Category, cat_id)
    if not cat:
        return jsonify({"error": "Category not found."}), 404
    if LostItem.query.filter_by(category_id=cat.id).count() > 0 or FoundItem.query.filter_by(category_id=cat.id).count() > 0:
        return jsonify({"error": "Cannot delete category currently in use by reported items."}), 409
    db.session.delete(cat)
    db.session.commit()
    return jsonify({"message": "Category deleted."})


# ---------------------------------------------------------------------------
# REPORTS & RECOVERY AUDIT EXPORT
# ---------------------------------------------------------------------------
@admin_bp.route("/recovery-records", methods=["GET"])
@roles_required("main_admin", "dept_admin")
def list_recovery_records():
    records = RecoveryRecord.query.order_by(RecoveryRecord.created_at.desc()).limit(200).all()
    return jsonify({"records": [r.to_dict() for r in records]})


@admin_bp.route("/reports/export", methods=["GET"])
@roles_required("main_admin")
def export_report():
    report_type = (request.args.get("type") or "all").lower()
    output = io.StringIO()
    writer = csv.writer(output)

    if report_type == "claims":
        writer.writerow(["Claim ID", "Item", "Claimant", "Email", "Status", "Match Score", "Reviewed By", "Created At"])
        for c in Claim.query.order_by(Claim.created_at.desc()).all():
            writer.writerow([
                c.id,
                c.found_item.item_name if c.found_item else "",
                c.claimant.full_name if c.claimant else "",
                c.claimant.email if c.claimant else "",
                c.status,
                f"{c.match.overall_score:.1f}%" if c.match else "",
                c.reviewer.full_name if c.reviewer else "",
                c.created_at.isoformat() if c.created_at else "",
            ])
        filename = "campus_claims_report.csv"
    elif report_type == "matches":
        writer.writerow(["Match ID", "Lost Item", "Found Item", "Overall %", "Text %", "Image %", "Category %", "Location %", "Date %", "Engine", "Status"])
        for m in ItemMatch.query.order_by(ItemMatch.overall_score.desc()).all():
            writer.writerow([
                m.id,
                m.lost_item.item_name if m.lost_item else "",
                m.found_item.item_name if m.found_item else "",
                round(m.overall_score, 2),
                round(m.text_similarity, 2),
                round(m.image_similarity, 2),
                round(m.category_similarity, 2),
                round(m.location_similarity, 2),
                round(m.date_similarity, 2),
                m.image_engine,
                m.status,
            ])
        filename = "campus_ai_matches_report.csv"
    else:
        writer.writerow(["Type", "ID", "Item Name", "Category", "Department", "Color", "Brand", "Date", "Location", "Status", "Reporter"])
        if report_type in ("all", "lost"):
            for i in LostItem.query.order_by(LostItem.created_at.desc()).all():
                writer.writerow([
                    "LOST",
                    i.id,
                    i.item_name,
                    i.category.name if i.category else "",
                    i.department.code if i.department else "",
                    i.color or "",
                    i.brand or "",
                    i.date_lost.isoformat() if i.date_lost else "",
                    i.location_lost,
                    i.status,
                    i.reporter.full_name if i.reporter else "",
                ])
        if report_type in ("all", "found"):
            for i in FoundItem.query.order_by(FoundItem.created_at.desc()).all():
                writer.writerow([
                    "FOUND",
                    i.id,
                    i.item_name,
                    i.category.name if i.category else "",
                    i.department.code if i.department else "",
                    i.color or "",
                    i.brand or "",
                    i.date_found.isoformat() if i.date_found else "",
                    i.location_found,
                    i.status,
                    i.reporter.full_name if i.reporter else "",
                ])
        filename = f"campus_items_{report_type}_report.csv"

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
