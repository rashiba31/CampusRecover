from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import or_
from extensions import db
from models import Claim, FoundItem, ItemMatch, LostItem
from routes.auth import get_current_user, roles_required
from services.image_utils import save_validated_image
from services.notifications import create_notification
from services.status_tracker import record_status_change

claims_bp = Blueprint("claims", __name__, url_prefix="/api/claims")


def _extract_payload():
    if request.content_type and "multipart/form-data" in request.content_type:
        return request.form, request.files.get("evidence_image")
    return (request.get_json(silent=True) or {}), None


@claims_bp.route("", methods=["GET"])
@jwt_required()
def list_claims():
    user = get_current_user()
    status = request.args.get("status")
    q = Claim.query

    if user.role in ("student", "faculty"):
        q = q.filter(Claim.claimant_id == user.id)
    elif user.role == "dept_admin" and user.department_id:
        q = q.join(FoundItem, Claim.found_item_id == FoundItem.id).filter(
            or_(
                FoundItem.department_id == user.department_id,
                Claim.claimant_id == user.id,
            )
        )

    if status:
        q = q.filter(Claim.status == status)

    claims = q.order_by(Claim.created_at.desc()).all()
    include_admin = user.role in ("main_admin", "dept_admin")
    return jsonify({"claims": [c.to_dict(include_admin_fields=include_admin) for c in claims]})


@claims_bp.route("/<int:claim_id>", methods=["GET"])
@jwt_required()
def get_claim(claim_id):
    user = get_current_user()
    claim = db.session.get(Claim, claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404
    if (
        user.role not in ("main_admin", "dept_admin")
        and claim.claimant_id != user.id
    ):
        return jsonify({"error": "Forbidden."}), 403
    if (
        user.role == "dept_admin"
        and user.department_id
        and claim.found_item
        and claim.found_item.department_id != user.department_id
        and claim.claimant_id != user.id
    ):
        return jsonify({"error": "Forbidden: outside your department scope."}), 403
    return jsonify(
        {"claim": claim.to_dict(include_admin_fields=user.role in ("main_admin", "dept_admin"))}
    )


@claims_bp.route("", methods=["POST"])
@jwt_required()
def submit_claim():
    user = get_current_user()
    data, evidence_file = _extract_payload()

    found_item_id = data.get("found_item_id")
    lost_item_id = data.get("lost_item_id") or None
    match_id = data.get("match_id") or None
    proof_description = (data.get("proof_description") or "").strip()
    identifying_answers = (data.get("identifying_answers") or "").strip() or None

    if not found_item_id:
        return jsonify({"error": "Found item ID is required."}), 400
    found_item = db.session.get(FoundItem, int(found_item_id))
    if not found_item:
        return jsonify({"error": "Found item not found."}), 404
    if found_item.status in ("Returned", "Closed"):
        return jsonify({"error": "This item has already been returned or closed."}), 400
    if len(proof_description) < 10:
        return (
            jsonify({"error": "Please describe your proof of ownership (min 10 characters)."}),
            400,
        )

    existing = Claim.query.filter(
        Claim.claimant_id == user.id,
        Claim.found_item_id == found_item.id,
        Claim.status.in_(("Pending", "Under Verification", "Evidence Requested", "Approved")),
    ).first()
    if existing:
        return jsonify({"error": "You already have an active claim for this item."}), 409

    lost_item = db.session.get(LostItem, int(lost_item_id)) if lost_item_id else None
    match = db.session.get(ItemMatch, int(match_id)) if match_id else None

    evidence_filename = None
    if evidence_file and evidence_file.filename:
        try:
            evidence_filename = save_validated_image(
                evidence_file, current_app.config["UPLOAD_FOLDER"], prefix="evidence"
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    claim = Claim(
        claimant_id=user.id,
        found_item_id=found_item.id,
        lost_item_id=lost_item.id if lost_item else None,
        match_id=match.id if match else None,
        proof_description=proof_description,
        identifying_answers=identifying_answers,
        evidence_image_filename=evidence_filename,
        status="Pending",
    )
    db.session.add(claim)
    db.session.flush()

    prev_found = found_item.status
    if found_item.status in ("Reported", "Potential Match"):
        found_item.status = "Claim Submitted"
        record_status_change(
            item_type="found",
            found_item_id=found_item.id,
            claim_id=claim.id,
            previous_status=prev_found,
            new_status="Claim Submitted",
            handled_by=user.id,
            notes=f"Ownership claim #{claim.id} submitted by {user.full_name}.",
        )

    if lost_item and lost_item.status in ("Reported", "Potential Match"):
        prev_lost = lost_item.status
        lost_item.status = "Claim Submitted"
        record_status_change(
            item_type="lost",
            lost_item_id=lost_item.id,
            claim_id=claim.id,
            previous_status=prev_lost,
            new_status="Claim Submitted",
            handled_by=user.id,
            notes=f"Linked to ownership claim #{claim.id}.",
        )

    if match:
        match.status = "Claimed"

    create_notification(
        user_id=user.id,
        title=f"Claim #{claim.id} submitted",
        message=(
            f"Your ownership claim for '{found_item.item_name}' has been submitted for admin verification. "
            f"Private verification details are kept confidential."
        ),
        notif_type="claim",
        related_entity_type="claim",
        related_entity_id=claim.id,
    )

    if found_item.user_id != user.id:
        create_notification(
            user_id=found_item.user_id,
            title="Claim submitted on your found item report",
            message=(
                f"Someone has submitted an ownership claim for '{found_item.item_name}'. "
                f"The administration will verify ownership before any handover."
            ),
            notif_type="claim",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    db.session.commit()
    return (
        jsonify(
            {
                "message": "Ownership claim submitted successfully.",
                "claim": claim.to_dict(include_admin_fields=False),
            }
        ),
        201,
    )


@claims_bp.route("/<int:claim_id>/submit-evidence", methods=["POST"])
@jwt_required()
def submit_additional_evidence(claim_id):
    user = get_current_user()
    claim = db.session.get(Claim, claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404
    if claim.claimant_id != user.id:
        return jsonify({"error": "Forbidden: only the claimant can submit evidence."}), 403

    data, evidence_file = _extract_payload()
    response_text = (data.get("response") or data.get("additional_evidence_response") or "").strip()
    if len(response_text) < 5 and not (evidence_file and evidence_file.filename):
        return jsonify({"error": "Please provide additional explanation or an evidence photo."}), 400

    if response_text:
        claim.additional_evidence_response = response_text
    if evidence_file and evidence_file.filename:
        try:
            claim.evidence_image_filename = save_validated_image(
                evidence_file, current_app.config["UPLOAD_FOLDER"], prefix="evidence"
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    claim.status = "Under Verification"
    if claim.found_item:
        prev = claim.found_item.status
        claim.found_item.status = "Under Verification"
        record_status_change(
            item_type="found",
            found_item_id=claim.found_item.id,
            claim_id=claim.id,
            previous_status=prev,
            new_status="Under Verification",
            handled_by=user.id,
            notes="Claimant submitted requested additional evidence.",
        )

    db.session.commit()
    return jsonify(
        {"message": "Additional evidence submitted.", "claim": claim.to_dict()}
    )


@claims_bp.route("/<int:claim_id>/review", methods=["POST"])
@roles_required("dept_admin", "main_admin")
def review_claim(claim_id):
    admin = get_current_user()
    claim = db.session.get(Claim, claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404

    if (
        admin.role == "dept_admin"
        and admin.department_id
        and claim.found_item
        and claim.found_item.department_id != admin.department_id
    ):
        return jsonify({"error": "Forbidden: claim belongs to another department."}), 403

    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").strip().lower()
    notes = (data.get("admin_notes") or "").strip() or None
    evidence_request = (data.get("additional_evidence_request") or "").strip() or None
    handover_location = (data.get("handover_location") or "").strip() or None

    now = datetime.now(timezone.utc)
    found_item = claim.found_item
    lost_item = claim.lost_item

    if action == "under_verification":
        claim.status = "Under Verification"
        claim.admin_notes = notes or claim.admin_notes
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        if found_item:
            prev = found_item.status
            found_item.status = "Under Verification"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status="Under Verification",
                handled_by=admin.id,
                notes=notes or "Claim placed under verification.",
            )
        if lost_item:
            lost_item.status = "Under Verification"
        create_notification(
            user_id=claim.claimant_id,
            title=f"Claim #{claim.id} is under verification",
            message=f"An administrator is reviewing your claim for '{found_item.item_name}'.",
            notif_type="status",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    elif action == "request_evidence":
        if not evidence_request:
            return jsonify({"error": "Please specify what additional evidence is needed."}), 400
        claim.status = "Evidence Requested"
        claim.additional_evidence_request = evidence_request
        claim.admin_notes = notes or claim.admin_notes
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        if found_item:
            prev = found_item.status
            found_item.status = "Under Verification"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status="Under Verification",
                handled_by=admin.id,
                notes=f"Additional evidence requested: {evidence_request}",
            )
        create_notification(
            user_id=claim.claimant_id,
            title=f"Additional evidence requested (Claim #{claim.id})",
            message=f"Admin message for '{found_item.item_name}': {evidence_request}",
            notif_type="evidence",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    elif action == "approve":
        claim.status = "Approved"
        claim.admin_notes = notes or claim.admin_notes
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        if found_item:
            prev = found_item.status
            found_item.status = "Approved"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status="Approved",
                handled_by=admin.id,
                handover_location=handover_location or found_item.current_custody_location,
                recipient_name=claim.claimant.full_name if claim.claimant else None,
                notes=notes or "Claim approved. Ready for verified handover.",
                generate_code=True,
            )
        if lost_item:
            prev_l = lost_item.status
            lost_item.status = "Approved"
            record_status_change(
                item_type="lost",
                lost_item_id=lost_item.id,
                claim_id=claim.id,
                previous_status=prev_l,
                new_status="Approved",
                handled_by=admin.id,
                notes=notes or "Ownership claim approved.",
            )
        # Auto-reject other pending competing claims on the same found item
        others = Claim.query.filter(
            Claim.found_item_id == claim.found_item_id,
            Claim.id != claim.id,
            Claim.status.in_(("Pending", "Under Verification", "Evidence Requested")),
        ).all()
        for other in others:
            other.status = "Rejected"
            other.admin_notes = "Another claimant's ownership evidence was verified."
            other.reviewed_by = admin.id
            other.reviewed_at = now
            create_notification(
                user_id=other.claimant_id,
                title=f"Claim #{other.id} not approved",
                message=f"After verification, your claim for '{found_item.item_name}' could not be approved.",
                notif_type="claim",
                related_entity_type="claim",
                related_entity_id=other.id,
            )

        pickup_loc = handover_location or found_item.current_custody_location
        create_notification(
            user_id=claim.claimant_id,
            title=f"Claim #{claim.id} approved!",
            message=(
                f"Your claim for '{found_item.item_name}' has been approved. "
                f"Please bring your college ID to {pickup_loc} to collect your item."
            ),
            notif_type="claim",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    elif action == "reject":
        claim.status = "Rejected"
        claim.admin_notes = notes or "Insufficient ownership verification."
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        # Revert item status if no other active claims exist
        other_active = Claim.query.filter(
            Claim.found_item_id == claim.found_item_id,
            Claim.id != claim.id,
            Claim.status.in_(("Pending", "Under Verification", "Evidence Requested", "Approved")),
        ).count()
        if found_item and other_active == 0:
            prev = found_item.status
            found_item.status = "Potential Match" if found_item.matches.count() > 0 else "Reported"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status=found_item.status,
                handled_by=admin.id,
                notes=f"Claim #{claim.id} rejected: {claim.admin_notes}",
            )
        create_notification(
            user_id=claim.claimant_id,
            title=f"Claim #{claim.id} rejected",
            message=f"Your claim for '{found_item.item_name}' was rejected. Reason: {claim.admin_notes}",
            notif_type="claim",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    elif action == "return":
        claim.status = "Returned"
        claim.admin_notes = notes or claim.admin_notes
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        if found_item:
            prev = found_item.status
            found_item.status = "Returned"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status="Returned",
                handled_by=admin.id,
                handover_location=handover_location or found_item.current_custody_location,
                recipient_name=claim.claimant.full_name if claim.claimant else None,
                notes=notes or "Item successfully handed over to verified owner.",
                generate_code=True,
            )
        if lost_item:
            prev_l = lost_item.status
            lost_item.status = "Returned"
            record_status_change(
                item_type="lost",
                lost_item_id=lost_item.id,
                claim_id=claim.id,
                previous_status=prev_l,
                new_status="Returned",
                handled_by=admin.id,
                recipient_name=claim.claimant.full_name if claim.claimant else None,
                notes=notes or "Item recovered and returned to owner.",
            )
        create_notification(
            user_id=claim.claimant_id,
            title=f"Item returned — Claim #{claim.id}",
            message=f"'{found_item.item_name}' has been marked as returned. Thank you for using Campus Lost & Found!",
            notif_type="status",
            related_entity_type="claim",
            related_entity_id=claim.id,
        )

    elif action == "close":
        claim.status = "Closed"
        claim.admin_notes = notes or claim.admin_notes
        claim.reviewed_by = admin.id
        claim.reviewed_at = now
        if found_item:
            prev = found_item.status
            found_item.status = "Closed"
            record_status_change(
                item_type="found",
                found_item_id=found_item.id,
                claim_id=claim.id,
                previous_status=prev,
                new_status="Closed",
                handled_by=admin.id,
                notes=notes or "Recovery record closed.",
            )
        if lost_item:
            lost_item.status = "Closed"
    else:
        return jsonify({"error": "Invalid review action."}), 400

    db.session.commit()
    return jsonify(
        {
            "message": f"Claim #{claim.id} updated to {claim.status}.",
            "claim": claim.to_dict(include_admin_fields=True),
        }
    )
