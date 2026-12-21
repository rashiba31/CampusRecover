from flask import Blueprint, jsonify
from models import Claim, FoundItem, ItemMatch, LostItem
from routes.auth import get_current_user, roles_required

dept_admin_bp = Blueprint("dept_admin", __name__, url_prefix="/api/dept-admin")


@dept_admin_bp.route("/dashboard", methods=["GET"])
@roles_required("dept_admin", "main_admin")
def dashboard():
    user = get_current_user()
    dept_id = user.department_id

    lost_q = LostItem.query
    found_q = FoundItem.query
    claims_q = Claim.query.join(FoundItem, Claim.found_item_id == FoundItem.id)
    matches_q = ItemMatch.query.join(FoundItem, ItemMatch.found_item_id == FoundItem.id)

    if user.role == "dept_admin" and dept_id:
        lost_q = lost_q.filter(LostItem.department_id == dept_id)
        found_q = found_q.filter(FoundItem.department_id == dept_id)
        claims_q = claims_q.filter(FoundItem.department_id == dept_id)
        matches_q = matches_q.filter(FoundItem.department_id == dept_id)

    lost_items = lost_q.order_by(LostItem.created_at.desc()).all()
    found_items = found_q.order_by(FoundItem.created_at.desc()).all()
    claims = claims_q.order_by(Claim.created_at.desc()).all()
    matches = matches_q.order_by(ItemMatch.overall_score.desc()).limit(25).all()

    pending_claims = [
        c for c in claims if c.status in ("Pending", "Under Verification", "Evidence Requested")
    ]
    recovered_count = sum(1 for i in found_items if i.status in ("Returned", "Closed"))

    return jsonify(
        {
            "department": user.department.to_dict() if user.department else None,
            "stats": {
                "lost_items": len(lost_items),
                "found_items": len(found_items),
                "pending_claims": len(pending_claims),
                "potential_matches": len(matches),
                "recovered_items": recovered_count,
            },
            "lost_items": [i.to_dict(include_private=True) for i in lost_items],
            "found_items": [i.to_dict(include_private=True) for i in found_items],
            "claims": [c.to_dict(include_admin_fields=True) for c in claims],
            "matches": [m.to_dict(include_private=True) for m in matches],
        }
    )
