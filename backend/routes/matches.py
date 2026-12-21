from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import or_
from extensions import db
from models import FoundItem, ItemMatch, LostItem
from routes.auth import get_current_user, roles_required
from services.ai_matcher import get_active_image_engine, run_matching_engine

matches_bp = Blueprint("matches", __name__, url_prefix="/api/matches")


@matches_bp.route("", methods=["GET"])
@jwt_required()
def list_matches():
    user = get_current_user()
    scope = (request.args.get("scope") or "auto").lower()
    min_score = request.args.get("min_score", type=float)
    lost_item_id = request.args.get("lost_item_id", type=int)
    found_item_id = request.args.get("found_item_id", type=int)

    q = ItemMatch.query.join(LostItem, ItemMatch.lost_item_id == LostItem.id).join(
        FoundItem, ItemMatch.found_item_id == FoundItem.id
    )

    if scope == "mine" or (scope == "auto" and user.role in ("student", "faculty")):
        q = q.filter(or_(LostItem.user_id == user.id, FoundItem.user_id == user.id))
    elif scope == "auto" and user.role == "dept_admin" and user.department_id:
        q = q.filter(
            or_(
                LostItem.department_id == user.department_id,
                FoundItem.department_id == user.department_id,
            )
        )

    if min_score is not None:
        q = q.filter(ItemMatch.overall_score >= min_score)
    if lost_item_id:
        q = q.filter(ItemMatch.lost_item_id == lost_item_id)
    if found_item_id:
        q = q.filter(ItemMatch.found_item_id == found_item_id)

    matches = q.order_by(ItemMatch.overall_score.desc()).all()
    include_private = user.role == "main_admin"
    return jsonify(
        {
            "matches": [m.to_dict(include_private=include_private) for m in matches],
            "total": len(matches),
            "weights": current_app.config.get("AI_MATCH_WEIGHTS"),
            "image_engine": get_active_image_engine(),
        }
    )


@matches_bp.route("/<int:match_id>", methods=["GET"])
@jwt_required()
def get_match(match_id):
    user = get_current_user()
    match = db.session.get(ItemMatch, match_id)
    if not match:
        return jsonify({"error": "Match record not found."}), 404
    include_private = user.role == "main_admin" or (
        user.role == "dept_admin"
        and user.department_id in (match.lost_item.department_id, match.found_item.department_id)
    )
    return jsonify({"match": match.to_dict(include_private=include_private)})


@matches_bp.route("/run", methods=["POST"])
@jwt_required()
def trigger_matching():
    user = get_current_user()
    data = request.get_json(silent=True) or {}
    lost_item_id = data.get("lost_item_id")
    found_item_id = data.get("found_item_id")
    threshold = data.get("threshold")
    if threshold is None:
        threshold = current_app.config.get("AI_MATCH_THRESHOLD", 28.0)

    # Regular users may only trigger a match scan scoped to their own item
    if user.role in ("student", "faculty") and not (lost_item_id or found_item_id):
        my_lost = LostItem.query.filter_by(user_id=user.id).all()
        collected = []
        for l_item in my_lost:
            collected.extend(
                run_matching_engine(
                    upload_folder=current_app.config["UPLOAD_FOLDER"],
                    lost_item_id=l_item.id,
                    threshold=float(threshold),
                    weights=current_app.config.get("AI_MATCH_WEIGHTS"),
                    notify=False,
                )
            )
        unique = list({m.id: m for m in collected}.values())
        unique.sort(key=lambda m: m.overall_score, reverse=True)
        return jsonify(
            {
                "message": f"AI matching completed. {len(unique)} potential match(es) analyzed.",
                "matches_count": len(unique),
                "image_engine": get_active_image_engine(),
                "matches": [m.to_dict(include_private=False) for m in unique],
            }
        )

    matches = run_matching_engine(
        upload_folder=current_app.config["UPLOAD_FOLDER"],
        lost_item_id=int(lost_item_id) if lost_item_id else None,
        found_item_id=int(found_item_id) if found_item_id else None,
        threshold=float(threshold),
        weights=current_app.config.get("AI_MATCH_WEIGHTS"),
        notify=bool(data.get("notify", True)),
    )
    return jsonify(
        {
            "message": f"AI matching completed. {len(matches)} potential match(es) ranked.",
            "matches_count": len(matches),
            "image_engine": get_active_image_engine(),
            "weights": current_app.config.get("AI_MATCH_WEIGHTS"),
            "matches": [m.to_dict(include_private=user.role == "main_admin") for m in matches],
        }
    )


@matches_bp.route("/<int:match_id>/status", methods=["PATCH"])
@roles_required("dept_admin", "main_admin")
def update_match_status(match_id):
    match = db.session.get(ItemMatch, match_id)
    if not match:
        return jsonify({"error": "Match not found."}), 404
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in ("Suggested", "Reviewed", "Claimed", "Dismissed"):
        return jsonify({"error": "Invalid match status."}), 400
    match.status = new_status
    db.session.commit()
    return jsonify({"message": "Match status updated.", "match": match.to_dict()})
