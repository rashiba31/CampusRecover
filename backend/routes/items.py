from datetime import date
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import or_
from extensions import db
from models import (
    Category,
    Department,
    FoundItem,
    ITEM_STATUSES,
    ItemMatch,
    LostItem,
    RecoveryRecord,
)
from routes.auth import get_current_user
from services.ai_matcher import run_matching_engine
from services.image_utils import remove_uploaded_file, save_validated_image
from services.status_tracker import record_status_change

items_bp = Blueprint("items", __name__, url_prefix="/api")


def _parse_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}. Expected format YYYY-MM-DD.") from exc


def _extract_payload():
    if request.content_type and "multipart/form-data" in request.content_type:
        return request.form, request.files.get("image")
    return (request.get_json(silent=True) or {}), None


def _can_view_private(user, item) -> bool:
    if not user:
        return False
    if user.role == "main_admin":
        return True
    if user.role == "dept_admin" and user.department_id == item.department_id:
        return True
    return user.id == item.user_id


@items_bp.route("/items/browse", methods=["GET"])
def browse_items():
    item_type = (request.args.get("type") or "all").lower()
    query_str = (request.args.get("q") or "").strip()
    category_id = request.args.get("category_id")
    department_id = request.args.get("department_id")
    status = request.args.get("status")
    color = (request.args.get("color") or "").strip()

    results = []

    if item_type in ("all", "lost"):
        q = LostItem.query
        if query_str:
            like = f"%{query_str}%"
            q = q.filter(
                or_(
                    LostItem.item_name.ilike(like),
                    LostItem.description.ilike(like),
                    LostItem.brand.ilike(like),
                    LostItem.location_lost.ilike(like),
                    LostItem.color.ilike(like),
                )
            )
        if category_id:
            q = q.filter(LostItem.category_id == int(category_id))
        if department_id:
            q = q.filter(LostItem.department_id == int(department_id))
        if status:
            q = q.filter(LostItem.status == status)
        if color:
            q = q.filter(LostItem.color.ilike(f"%{color}%"))
        results.extend([item.to_dict(include_private=False) for item in q.all()])

    if item_type in ("all", "found"):
        q = FoundItem.query
        if query_str:
            like = f"%{query_str}%"
            q = q.filter(
                or_(
                    FoundItem.item_name.ilike(like),
                    FoundItem.description.ilike(like),
                    FoundItem.brand.ilike(like),
                    FoundItem.location_found.ilike(like),
                    FoundItem.color.ilike(like),
                )
            )
        if category_id:
            q = q.filter(FoundItem.category_id == int(category_id))
        if department_id:
            q = q.filter(FoundItem.department_id == int(department_id))
        if status:
            q = q.filter(FoundItem.status == status)
        if color:
            q = q.filter(FoundItem.color.ilike(f"%{color}%"))
        results.extend([item.to_dict(include_private=False) for item in q.all()])

    results.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return jsonify({"items": results, "total": len(results)})


@items_bp.route("/items/my-reports", methods=["GET"])
@jwt_required()
def my_reports():
    user = get_current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404
    lost = (
        LostItem.query.filter_by(user_id=user.id)
        .order_by(LostItem.created_at.desc())
        .all()
    )
    found = (
        FoundItem.query.filter_by(user_id=user.id)
        .order_by(FoundItem.created_at.desc())
        .all()
    )
    return jsonify(
        {
            "lost_items": [i.to_dict(include_private=True) for i in lost],
            "found_items": [i.to_dict(include_private=True) for i in found],
        }
    )


# ---------------------------------------------------------------------------
# LOST ITEMS
# ---------------------------------------------------------------------------
@items_bp.route("/lost-items", methods=["GET"])
def list_lost_items():
    q = LostItem.query.order_by(LostItem.created_at.desc()).all()
    return jsonify({"items": [i.to_dict(include_private=False) for i in q]})


@items_bp.route("/lost-items", methods=["POST"])
@jwt_required()
def create_lost_item():
    user = get_current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    data, image_file = _extract_payload()
    item_name = (data.get("item_name") or "").strip()
    description = (data.get("description") or "").strip()
    location_lost = (data.get("location_lost") or "").strip()
    category_id = data.get("category_id")
    department_id = data.get("department_id") or user.department_id
    color = (data.get("color") or "").strip() or None
    brand = (data.get("brand") or "").strip() or None
    private_details = (data.get("private_identifying_details") or "").strip() or None

    if len(item_name) < 2:
        return jsonify({"error": "Item name is required (min 2 characters)."}), 400
    if len(description) < 8:
        return jsonify({"error": "Please provide a clear description (min 8 characters)."}), 400
    if len(location_lost) < 2:
        return jsonify({"error": "Location lost is required."}), 400
    try:
        cat_id = int(category_id)
    except (ValueError, TypeError):
        return jsonify({"error": "Please select a valid category."}), 400
    if not db.session.get(Category, cat_id):
        return jsonify({"error": "Selected category does not exist."}), 400
    try:
        dt_lost = _parse_date(data.get("date_lost"), "date lost")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if dt_lost > date.today():
        return jsonify({"error": "Date lost cannot be in the future."}), 400

    dept_id = None
    if department_id not in (None, ""):
        try:
            dept_id = int(department_id)
            if not db.session.get(Department, dept_id):
                dept_id = None
        except (ValueError, TypeError):
            dept_id = None

    image_filename = None
    if image_file and image_file.filename:
        try:
            image_filename = save_validated_image(
                image_file, current_app.config["UPLOAD_FOLDER"], prefix="lost"
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    item = LostItem(
        user_id=user.id,
        category_id=cat_id,
        department_id=dept_id,
        item_name=item_name,
        description=description,
        color=color,
        brand=brand,
        date_lost=dt_lost,
        location_lost=location_lost,
        image_filename=image_filename,
        private_identifying_details=private_details,
        status="Reported",
    )
    db.session.add(item)
    db.session.flush()

    record_status_change(
        item_type="lost",
        lost_item_id=item.id,
        previous_status=None,
        new_status="Reported",
        handled_by=user.id,
        notes="Lost item reported by user.",
    )
    db.session.commit()

    # Run real AI matching against existing found items
    matches = run_matching_engine(
        upload_folder=current_app.config["UPLOAD_FOLDER"],
        lost_item_id=item.id,
        threshold=current_app.config.get("AI_MATCH_THRESHOLD", 28.0),
        weights=current_app.config.get("AI_MATCH_WEIGHTS"),
        notify=True,
    )

    return (
        jsonify(
            {
                "message": "Lost item reported successfully.",
                "item": item.to_dict(include_private=True),
                "matches_found": len(matches),
                "top_matches": [m.to_dict(include_private=False) for m in matches[:5]],
            }
        ),
        201,
    )


@items_bp.route("/lost-items/<int:item_id>", methods=["GET"])
@jwt_required(optional=True)
def get_lost_item(item_id):
    item = db.session.get(LostItem, item_id)
    if not item:
        return jsonify({"error": "Lost item not found."}), 404
    user = get_current_user()
    include_private = _can_view_private(user, item)

    matches = (
        ItemMatch.query.filter_by(lost_item_id=item.id)
        .order_by(ItemMatch.overall_score.desc())
        .all()
    )
    timeline = (
        RecoveryRecord.query.filter_by(lost_item_id=item.id)
        .order_by(RecoveryRecord.created_at.asc())
        .all()
    )
    return jsonify(
        {
            "item": item.to_dict(include_private=include_private),
            "matches": [m.to_dict(include_private=False) for m in matches],
            "timeline": [t.to_dict() for t in timeline],
        }
    )


@items_bp.route("/lost-items/<int:item_id>", methods=["PUT"])
@jwt_required()
def update_lost_item(item_id):
    user = get_current_user()
    item = db.session.get(LostItem, item_id)
    if not item:
        return jsonify({"error": "Lost item not found."}), 404
    if not _can_view_private(user, item):
        return jsonify({"error": "Forbidden."}), 403

    data, image_file = _extract_payload()
    if data.get("item_name"):
        item.item_name = data["item_name"].strip()
    if data.get("description"):
        item.description = data["description"].strip()
    if "color" in data:
        item.color = (data.get("color") or "").strip() or None
    if "brand" in data:
        item.brand = (data.get("brand") or "").strip() or None
    if data.get("location_lost"):
        item.location_lost = data["location_lost"].strip()
    if "private_identifying_details" in data:
        item.private_identifying_details = (
            data.get("private_identifying_details") or ""
        ).strip() or None
    if data.get("status") and user.role in ("main_admin", "dept_admin"):
        new_status = data["status"]
        if new_status in ITEM_STATUSES and new_status != item.status:
            prev = item.status
            item.status = new_status
            record_status_change(
                item_type="lost",
                lost_item_id=item.id,
                previous_status=prev,
                new_status=new_status,
                handled_by=user.id,
                notes=data.get("notes") or "Status updated by administrator.",
            )

    if image_file and image_file.filename:
        try:
            new_filename = save_validated_image(
                image_file, current_app.config["UPLOAD_FOLDER"], prefix="lost"
            )
            remove_uploaded_file(item.image_filename, current_app.config["UPLOAD_FOLDER"])
            item.image_filename = new_filename
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    db.session.commit()
    return jsonify({"message": "Lost item updated.", "item": item.to_dict(include_private=True)})


@items_bp.route("/lost-items/<int:item_id>", methods=["DELETE"])
@jwt_required()
def delete_lost_item(item_id):
    user = get_current_user()
    item = db.session.get(LostItem, item_id)
    if not item:
        return jsonify({"error": "Lost item not found."}), 404
    if user.id != item.user_id and user.role != "main_admin":
        return jsonify({"error": "Forbidden."}), 403
    remove_uploaded_file(item.image_filename, current_app.config["UPLOAD_FOLDER"])
    db.session.delete(item)
    db.session.commit()
    return jsonify({"message": "Lost item deleted."})


# ---------------------------------------------------------------------------
# FOUND ITEMS
# ---------------------------------------------------------------------------
@items_bp.route("/found-items", methods=["GET"])
def list_found_items():
    q = FoundItem.query.order_by(FoundItem.created_at.desc()).all()
    return jsonify({"items": [i.to_dict(include_private=False) for i in q]})


@items_bp.route("/found-items", methods=["POST"])
@jwt_required()
def create_found_item():
    user = get_current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    data, image_file = _extract_payload()
    item_name = (data.get("item_name") or "").strip()
    description = (data.get("description") or "").strip()
    location_found = (data.get("location_found") or "").strip()
    custody = (data.get("current_custody_location") or "Central Lost & Found Desk").strip()
    category_id = data.get("category_id")
    department_id = data.get("department_id") or user.department_id
    color = (data.get("color") or "").strip() or None
    brand = (data.get("brand") or "").strip() or None
    private_details = (data.get("private_identifying_details") or "").strip() or None

    if len(item_name) < 2:
        return jsonify({"error": "Item name is required (min 2 characters)."}), 400
    if len(description) < 8:
        return jsonify({"error": "Please provide a clear description (min 8 characters)."}), 400
    if len(location_found) < 2:
        return jsonify({"error": "Location found is required."}), 400
    try:
        cat_id = int(category_id)
    except (ValueError, TypeError):
        return jsonify({"error": "Please select a valid category."}), 400
    if not db.session.get(Category, cat_id):
        return jsonify({"error": "Selected category does not exist."}), 400
    try:
        dt_found = _parse_date(data.get("date_found"), "date found")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if dt_found > date.today():
        return jsonify({"error": "Date found cannot be in the future."}), 400

    dept_id = None
    if department_id not in (None, ""):
        try:
            dept_id = int(department_id)
            if not db.session.get(Department, dept_id):
                dept_id = None
        except (ValueError, TypeError):
            dept_id = None

    image_filename = None
    if image_file and image_file.filename:
        try:
            image_filename = save_validated_image(
                image_file, current_app.config["UPLOAD_FOLDER"], prefix="found"
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    item = FoundItem(
        user_id=user.id,
        category_id=cat_id,
        department_id=dept_id,
        item_name=item_name,
        description=description,
        color=color,
        brand=brand,
        date_found=dt_found,
        location_found=location_found,
        current_custody_location=custody,
        image_filename=image_filename,
        private_identifying_details=private_details,
        status="Reported",
    )
    db.session.add(item)
    db.session.flush()

    record_status_change(
        item_type="found",
        found_item_id=item.id,
        previous_status=None,
        new_status="Reported",
        handled_by=user.id,
        handover_location=custody,
        notes="Found item registered.",
    )
    db.session.commit()

    matches = run_matching_engine(
        upload_folder=current_app.config["UPLOAD_FOLDER"],
        found_item_id=item.id,
        threshold=current_app.config.get("AI_MATCH_THRESHOLD", 28.0),
        weights=current_app.config.get("AI_MATCH_WEIGHTS"),
        notify=True,
    )

    return (
        jsonify(
            {
                "message": "Found item reported successfully.",
                "item": item.to_dict(include_private=True),
                "matches_found": len(matches),
                "top_matches": [m.to_dict(include_private=False) for m in matches[:5]],
            }
        ),
        201,
    )


@items_bp.route("/found-items/<int:item_id>", methods=["GET"])
@jwt_required(optional=True)
def get_found_item(item_id):
    item = db.session.get(FoundItem, item_id)
    if not item:
        return jsonify({"error": "Found item not found."}), 404
    user = get_current_user()
    include_private = _can_view_private(user, item)

    matches = (
        ItemMatch.query.filter_by(found_item_id=item.id)
        .order_by(ItemMatch.overall_score.desc())
        .all()
    )
    timeline = (
        RecoveryRecord.query.filter_by(found_item_id=item.id)
        .order_by(RecoveryRecord.created_at.asc())
        .all()
    )
    return jsonify(
        {
            "item": item.to_dict(include_private=include_private),
            "matches": [m.to_dict(include_private=False) for m in matches],
            "timeline": [t.to_dict() for t in timeline],
        }
    )


@items_bp.route("/found-items/<int:item_id>", methods=["PUT"])
@jwt_required()
def update_found_item(item_id):
    user = get_current_user()
    item = db.session.get(FoundItem, item_id)
    if not item:
        return jsonify({"error": "Found item not found."}), 404
    if not _can_view_private(user, item):
        return jsonify({"error": "Forbidden."}), 403

    data, image_file = _extract_payload()
    if data.get("item_name"):
        item.item_name = data["item_name"].strip()
    if data.get("description"):
        item.description = data["description"].strip()
    if "color" in data:
        item.color = (data.get("color") or "").strip() or None
    if "brand" in data:
        item.brand = (data.get("brand") or "").strip() or None
    if data.get("location_found"):
        item.location_found = data["location_found"].strip()
    if data.get("current_custody_location"):
        item.current_custody_location = data["current_custody_location"].strip()
    if "private_identifying_details" in data:
        item.private_identifying_details = (
            data.get("private_identifying_details") or ""
        ).strip() or None
    if data.get("status") and user.role in ("main_admin", "dept_admin"):
        new_status = data["status"]
        if new_status in ITEM_STATUSES and new_status != item.status:
            prev = item.status
            item.status = new_status
            record_status_change(
                item_type="found",
                found_item_id=item.id,
                previous_status=prev,
                new_status=new_status,
                handled_by=user.id,
                handover_location=item.current_custody_location,
                notes=data.get("notes") or "Status updated by administrator.",
            )

    if image_file and image_file.filename:
        try:
            new_filename = save_validated_image(
                image_file, current_app.config["UPLOAD_FOLDER"], prefix="found"
            )
            remove_uploaded_file(item.image_filename, current_app.config["UPLOAD_FOLDER"])
            item.image_filename = new_filename
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    db.session.commit()
    return jsonify({"message": "Found item updated.", "item": item.to_dict(include_private=True)})


@items_bp.route("/found-items/<int:item_id>", methods=["DELETE"])
@jwt_required()
def delete_found_item(item_id):
    user = get_current_user()
    item = db.session.get(FoundItem, item_id)
    if not item:
        return jsonify({"error": "Found item not found."}), 404
    if user.id != item.user_id and user.role != "main_admin":
        return jsonify({"error": "Forbidden."}), 403
    remove_uploaded_file(item.image_filename, current_app.config["UPLOAD_FOLDER"])
    db.session.delete(item)
    db.session.commit()
    return jsonify({"message": "Found item deleted."})
