import json
from extensions import db
from models.user import utcnow

MATCH_STATUSES = ("Suggested", "Reviewed", "Claimed", "Dismissed")
CLAIM_STATUSES = (
    "Pending",
    "Under Verification",
    "Evidence Requested",
    "Approved",
    "Rejected",
    "Returned",
    "Closed",
)
NOTIFICATION_TYPES = ("match", "claim", "status", "system", "evidence")


class ItemMatch(db.Model):
    __tablename__ = "item_matches"
    __table_args__ = (
        db.UniqueConstraint("lost_item_id", "found_item_id", name="uq_lost_found_match"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    lost_item_id = db.Column(
        db.Integer,
        db.ForeignKey("lost_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    found_item_id = db.Column(
        db.Integer,
        db.ForeignKey("found_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    text_similarity = db.Column(db.Float, nullable=False, default=0.0)
    tfidf_cosine_score = db.Column(db.Float, nullable=False, default=0.0)
    rapidfuzz_score = db.Column(db.Float, nullable=False, default=0.0)
    image_similarity = db.Column(db.Float, nullable=False, default=0.0)
    category_similarity = db.Column(db.Float, nullable=False, default=0.0)
    location_similarity = db.Column(db.Float, nullable=False, default=0.0)
    date_similarity = db.Column(db.Float, nullable=False, default=0.0)
    overall_score = db.Column(db.Float, nullable=False, default=0.0, index=True)
    image_engine = db.Column(db.String(60), nullable=False, default="none")
    matching_reasons = db.Column(db.Text, nullable=False, default="[]")
    status = db.Column(
        db.Enum(*MATCH_STATUSES, name="match_status_enum", native_enum=False),
        nullable=False,
        default="Suggested",
    )
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    lost_item = db.relationship("LostItem", back_populates="matches")
    found_item = db.relationship("FoundItem", back_populates="matches")

    def to_dict(self, include_private=False):
        try:
            reasons = json.loads(self.matching_reasons) if self.matching_reasons else []
        except (ValueError, TypeError):
            reasons = [self.matching_reasons] if self.matching_reasons else []

        return {
            "id": self.id,
            "lost_item_id": self.lost_item_id,
            "found_item_id": self.found_item_id,
            "lost_item": self.lost_item.to_dict(include_private=include_private)
            if self.lost_item
            else None,
            "found_item": self.found_item.to_dict(include_private=include_private)
            if self.found_item
            else None,
            "text_similarity": round(float(self.text_similarity), 2),
            "tfidf_cosine_score": round(float(self.tfidf_cosine_score), 2),
            "rapidfuzz_score": round(float(self.rapidfuzz_score), 2),
            "image_similarity": round(float(self.image_similarity), 2),
            "category_similarity": round(float(self.category_similarity), 2),
            "location_similarity": round(float(self.location_similarity), 2),
            "date_similarity": round(float(self.date_similarity), 2),
            "overall_score": round(float(self.overall_score), 2),
            "image_engine": self.image_engine,
            "matching_reasons": reasons,
            "status": self.status,
            "disclaimer": "AI match scores are advisory only and do not establish ownership. Admin verification is required.",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Claim(db.Model):
    __tablename__ = "claims"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    claimant_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    found_item_id = db.Column(
        db.Integer,
        db.ForeignKey("found_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lost_item_id = db.Column(
        db.Integer,
        db.ForeignKey("lost_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    match_id = db.Column(
        db.Integer,
        db.ForeignKey("item_matches.id", ondelete="SET NULL"),
        nullable=True,
    )
    proof_description = db.Column(db.Text, nullable=False)
    identifying_answers = db.Column(db.Text, nullable=True)
    additional_evidence_request = db.Column(db.Text, nullable=True)
    additional_evidence_response = db.Column(db.Text, nullable=True)
    evidence_image_filename = db.Column(db.String(255), nullable=True)
    status = db.Column(
        db.Enum(*CLAIM_STATUSES, name="claim_status_enum", native_enum=False),
        nullable=False,
        default="Pending",
        index=True,
    )
    reviewed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    admin_notes = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    claimant = db.relationship("User", foreign_keys=[claimant_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])
    found_item = db.relationship("FoundItem", back_populates="claims")
    lost_item = db.relationship("LostItem")
    match = db.relationship("ItemMatch")

    def to_dict(self, include_admin_fields=False):
        data = {
            "id": self.id,
            "claimant_id": self.claimant_id,
            "claimant": self.claimant.to_dict(include_private=include_admin_fields)
            if self.claimant
            else None,
            "found_item_id": self.found_item_id,
            "found_item": self.found_item.to_dict(include_private=include_admin_fields)
            if self.found_item
            else None,
            "lost_item_id": self.lost_item_id,
            "lost_item": self.lost_item.to_dict(include_private=include_admin_fields)
            if self.lost_item
            else None,
            "match_id": self.match_id,
            "match_score": round(float(self.match.overall_score), 2) if self.match else None,
            "proof_description": self.proof_description,
            "identifying_answers": self.identifying_answers,
            "additional_evidence_request": self.additional_evidence_request,
            "additional_evidence_response": self.additional_evidence_response,
            "evidence_image_filename": self.evidence_image_filename,
            "evidence_image_url": f"/api/uploads/{self.evidence_image_filename}"
            if self.evidence_image_filename
            else None,
            "status": self.status,
            "reviewed_by": self.reviewed_by,
            "reviewer_name": self.reviewer.full_name if self.reviewer else None,
            "admin_notes": self.admin_notes,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        return data


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(
        db.Enum(*NOTIFICATION_TYPES, name="notif_type_enum", native_enum=False),
        nullable=False,
        default="system",
    )
    related_entity_type = db.Column(db.String(40), nullable=True)
    related_entity_id = db.Column(db.Integer, nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    user = db.relationship("User", back_populates="notifications")

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "message": self.message,
            "type": self.type,
            "related_entity_type": self.related_entity_type,
            "related_entity_id": self.related_entity_id,
            "is_read": self.is_read,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RecoveryRecord(db.Model):
    __tablename__ = "recovery_records"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    item_type = db.Column(
        db.Enum("lost", "found", name="rec_item_type_enum", native_enum=False),
        nullable=False,
    )
    lost_item_id = db.Column(
        db.Integer,
        db.ForeignKey("lost_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    found_item_id = db.Column(
        db.Integer,
        db.ForeignKey("found_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    claim_id = db.Column(
        db.Integer,
        db.ForeignKey("claims.id", ondelete="SET NULL"),
        nullable=True,
    )
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=False)
    handled_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    handover_location = db.Column(db.String(200), nullable=True)
    recipient_name = db.Column(db.String(120), nullable=True)
    verification_code = db.Column(db.String(40), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    handler = db.relationship("User", foreign_keys=[handled_by])
    lost_item = db.relationship("LostItem")
    found_item = db.relationship("FoundItem")

    def to_dict(self):
        item_name = None
        if self.item_type == "lost" and self.lost_item:
            item_name = self.lost_item.item_name
        elif self.item_type == "found" and self.found_item:
            item_name = self.found_item.item_name
        return {
            "id": self.id,
            "item_type": self.item_type,
            "item_name": item_name,
            "lost_item_id": self.lost_item_id,
            "found_item_id": self.found_item_id,
            "claim_id": self.claim_id,
            "previous_status": self.previous_status,
            "new_status": self.new_status,
            "handled_by": self.handled_by,
            "handler_name": self.handler.full_name if self.handler else "System",
            "handover_location": self.handover_location,
            "recipient_name": self.recipient_name,
            "verification_code": self.verification_code,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
